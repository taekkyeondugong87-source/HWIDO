"""hwido_local_embeddings.py — v32.10 로컬 임베딩 3단 폴백 체인.

체인 우선순위:
  1) sentence-transformers (PyTorch) — 품질 최상
  2) ONNX Runtime           — torch 실패 시 자동 전환
  3) HashingVectorizer      — 모든 ML 실패 시 최후 보루(품질 저하)

v32.10: BGE-M3 등 큰 모델의 **첫 다운로드**를 자식 프로세스로 격리(opt-in,
`HWIDO_BGE_M3_USE_SUBPROCESS=1`). 부모는 timeout 초과 시 자식을 강제 종료할 수
있어 sentence-transformers의 "강제 중단 불가" 한계를 우회한다. 캐시가 이미
있으면 in-process 로 즉시 로드(빠름).

`embed_text()` 시그니처는 기존과 동일(`Optional[List[float]]`).
저장 차원 일관성: 호출자가 한 세션 안에서 같은 backend를 사용함을 보장.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("HwidoLocalEmbed")

_HASH_DIM = 384

_STATE: Dict[str, Any] = {
    "backend": "",
    "model": None,
    "tokenizer": None,
    "name": "",
    "ready": False,
    "init_error": "",
    "lock": threading.Lock(),
    "last_quality_warn_ts": 0.0,
    "last_hashing_info_ts": 0.0,
    "dl_progress": 0.0,
    "dl_progress_estimated": False,
}


def is_quality_backend() -> bool:
    """sentence-transformers 또는 onnxruntime만 RAG 품질 보장."""
    return _STATE.get("backend") in ("sentence-transformers", "onnxruntime")


def force_reload_backend() -> bool:
    """백엔드 강제 재시도. 부팅 시 hashing 떨어진 경우 수동·부팅 재호출용."""
    with _STATE["lock"]:
        _STATE["ready"] = False
        _STATE["backend"] = ""
        _STATE["model"] = None
        _STATE["tokenizer"] = None
        _STATE["init_error"] = ""
    return probe_local_embed()


def is_local_embed_enabled() -> bool:
    """v33: 미설정 시 기본 ON (BGE-M3/ST 우선)."""
    v = (os.getenv("HWIDO_LOCAL_EMBEDDINGS", "1") or "1").strip().lower()
    return v in ("1", "true", "yes", "on")


def persist_embedding_status(memory_mgr: Any = None) -> None:
    """system_kv·런타임 JSON용 백엔드 기록."""
    if memory_mgr is None:
        return
    try:
        be = (_STATE.get("backend") or "none").strip()
        memory_mgr.set_system_kv("hwido_embedding_backend", be)
        memory_mgr.set_system_kv("hwido_embedding_model", _STATE.get("name") or "")
        if be == "hashing":
            memory_mgr.set_system_kv("hwido_embedding_fallback_warn", "1")
            quiet = os.getenv("HWIDO_EMBED_QUIET_HASHING", "0").strip().lower() in (
                "1",
                "true",
                "yes",
                "on",
            )
            if not quiet:
                logger.warning(
                    "[LocalEmbed] v33 — hashing 폴백 영구 경고. HWIDO_LOCAL_EMBEDDINGS=1, "
                    "캐시 확인 후 tools/v326_warm_embeddings.py 실행 권장."
                )
            else:
                now = time.time()
                if now - float(_STATE.get("last_hashing_info_ts") or 0) >= 300.0:
                    _STATE["last_hashing_info_ts"] = now
                    logger.info(
                        "[LocalEmbed] py314 안정 모드 — hashing(384) RAG 활성 "
                        "(Python 3.12 venv 시 ST 복구 가능)"
                    )
        elif is_quality_backend():
            memory_mgr.set_system_kv("hwido_embedding_fallback_warn", "0")
            logger.info(
                "[LocalEmbed] v33 — embedding_backend=%s (품질 백엔드 활성)", be
            )
    except Exception as e:
        logger.debug("[LocalEmbed] persist status: %s", e)


def _resolve_model_name() -> str:
    raw = (os.getenv("HWIDO_LOCAL_EMBED_MODEL") or "").strip()
    if raw:
        return raw
    return "BAAI/bge-m3"


def _spawn_dl_watcher(name: str) -> threading.Event:
    """v32.9 — BGE-M3 등 큰 모델 첫 로드 시 진행 안내 워처. 실제 다운로드는 sentence-transformers가
    내부에서 수행하므로 강제 중단은 불가하지만, 60s/180s/timeout 지점에서 명시적 로그 출력.
    """
    stop = threading.Event()
    try:
        timeout = float(os.getenv("HWIDO_BGE_M3_DL_TIMEOUT_SEC", "300") or 300)
    except (TypeError, ValueError):
        timeout = 300.0

    def _watch() -> None:
        marks = [
            (10.0, f"[LocalEmbed] {name} 캐시 로드 중... (10초 경과)"),
            (60.0, f"[LocalEmbed] {name} 첫 다운로드 진행 중... 첫 1회만, 약 2.3GB"),
            (180.0, f"[LocalEmbed] {name} 다운로드 지연 — 네트워크 상태 확인 권장"),
            (timeout, f"[LocalEmbed] {name} 로드 타임아웃({timeout:.0f}s) — 다음 백엔드로 폴백 예정"),
        ]
        elapsed = 0.0
        for at, msg in marks:
            wait = max(0.0, at - elapsed)
            if stop.wait(wait):
                return
            elapsed = at
            logger.warning(msg)

    threading.Thread(target=_watch, daemon=True, name="LocalEmbedDLWatcher").start()
    return stop


def _use_subprocess_dl() -> bool:
    v = (os.getenv("HWIDO_BGE_M3_USE_SUBPROCESS", "0") or "0").strip().lower()
    return v in ("1", "true", "yes", "on")


_KNOWN_MODEL_BYTES: Dict[str, int] = {
    "BAAI/bge-m3": int(2.3 * 1024 * 1024 * 1024),
    "sentence-transformers/all-MiniLM-L6-v2": int(0.1 * 1024 * 1024 * 1024),
}


def _hf_cache_root() -> Path:
    try:
        from huggingface_hub import constants as _hf_const
        root = getattr(_hf_const, "HF_HUB_CACHE", "")
        if root:
            return Path(root)
    except Exception:
        pass
    return Path(os.path.expanduser("~/.cache/huggingface/hub"))


def _hf_cache_has_model(name: str) -> bool:
    """HF 캐시(snapshots)에 모델이 이미 받아져 있으면 True. 캐시 미스 시 첫 다운로드."""
    folder = "models--" + name.replace("/", "--")
    candidate = _hf_cache_root() / folder / "snapshots"
    try:
        return candidate.exists() and any(candidate.iterdir())
    except Exception:
        return False


def _hf_cache_bytes(name: str) -> int:
    """v32.11-R2 — 모델 캐시 폴더의 누적 바이트(스냅샷·blobs 포함). tqdm 부재 폴백용."""
    folder = "models--" + name.replace("/", "--")
    root = _hf_cache_root() / folder
    if not root.exists():
        return 0
    total = 0
    try:
        for p in root.rglob("*"):
            try:
                if p.is_file():
                    total += p.stat().st_size
            except (OSError, PermissionError):
                continue
    except Exception:
        return 0
    return total


def _subprocess_prefetch(
    name: str,
    timeout: float,
    progress_cb: Optional[Any] = None,
) -> Optional[str]:
    """자식 프로세스로 모델 다운로드만 트리거. 성공 시 None, 실패 시 사유 문자열.

    `SentenceTransformer(name)` 한 줄을 self-contained 로 호출. 부모가
    timeout 초과 시 `Popen.kill()` 로 즉시 종료해 BGE-M3 다운로드 hang 을 잘라낼
    수 있다(메인 응답 루프 차단 방지).

    v32.11: ``progress_cb`` 가 주어지면 자식의 stdout 라인 단위 진행률 IPC
    (``PROGRESS:<0.0-1.0>``) 를 파싱해 콜백 호출. timeout 강제 종료 경로는
    그대로 유지(안전).
    """
    code = (
        "import sys\n"
        "try:\n"
        "    from huggingface_hub import snapshot_download\n"
        "    try:\n"
        "        from huggingface_hub.utils import tqdm as _hf_tqdm  # noqa: F401\n"
        "    except Exception:\n"
        "        pass\n"
        "    try:\n"
        "        import tqdm as _tqdm_mod\n"
        "        _orig_init = _tqdm_mod.tqdm.__init__\n"
        "        def _patched_init(self, *a, **kw):\n"
        "            _orig_init(self, *a, **kw)\n"
        "            self._hwido_emit = True\n"
        "        _tqdm_mod.tqdm.__init__ = _patched_init\n"
        "        _orig_update = _tqdm_mod.tqdm.update\n"
        "        def _patched_update(self, n=1):\n"
        "            r = _orig_update(self, n)\n"
        "            try:\n"
        "                if getattr(self, 'total', None):\n"
        "                    pct = max(0.0, min(1.0, float(self.n) / float(self.total)))\n"
        "                    print(f'PROGRESS:{pct:.4f}', flush=True)\n"
        "            except Exception:\n"
        "                pass\n"
        "            return r\n"
        "        _tqdm_mod.tqdm.update = _patched_update\n"
        "    except Exception:\n"
        "        pass\n"
        f"    snapshot_download(repo_id={name!r}, local_files_only=False)\n"
        "    from sentence_transformers import SentenceTransformer\n"
        f"    SentenceTransformer({name!r}, device='cpu')\n"
        "    print('OK', flush=True)\n"
        "except SystemExit:\n"
        "    raise\n"
        "except Exception as e:\n"
        "    print('ERR:' + type(e).__name__ + ':' + str(e)[:200], file=sys.stderr, flush=True)\n"
        "    sys.exit(2)\n"
    )
    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.Popen(
            [sys.executable, "-u", "-c", code],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=creationflags,
            bufsize=1,
            universal_newlines=True,
            encoding="utf-8",
            errors="ignore",
        )
    except Exception as e:
        return f"spawn_failed:{e}"

    import time as _time

    deadline = _time.time() + max(60.0, timeout)
    seen_ok = False
    err_buf: List[str] = []
    saw_progress_ipc = {"value": False}
    poll_stop = threading.Event()

    def _drain_stderr() -> None:
        try:
            if proc.stderr is None:
                return
            for line in iter(proc.stderr.readline, ""):
                if not line:
                    break
                err_buf.append(line)
        except Exception:
            pass

    err_thread = threading.Thread(target=_drain_stderr, daemon=True, name="LocalEmbedDLStderr")
    err_thread.start()

    # v32.11-R2: tqdm 부재 환경 폴백 — 60초 후에도 PROGRESS IPC 가 없으면
    # HF 캐시 디렉터리 크기 폴링으로 진행률 추정 (estimated=True).
    def _cache_size_poller() -> None:
        try:
            expected = int(_KNOWN_MODEL_BYTES.get(name, 0) or 0)
            warned = False
            while not poll_stop.is_set():
                if poll_stop.wait(60.0):
                    return
                if saw_progress_ipc["value"]:
                    return
                if not warned:
                    logger.warning(
                        "[LocalEmbed] %s tqdm 진행률 IPC 60s 동안 무신호 — "
                        "HF 캐시 크기 폴링 폴백 활성",
                        name,
                    )
                    warned = True
                cur = _hf_cache_bytes(name)
                if expected > 0:
                    pct = max(0.0, min(1.0, float(cur) / float(expected)))
                else:
                    pct = 0.0
                _STATE["dl_progress"] = pct
                _STATE["dl_progress_estimated"] = True
                if progress_cb is not None and expected > 0:
                    try:
                        progress_cb(name, pct)
                    except Exception:
                        pass
        except Exception as exc:
            logger.debug("[LocalEmbed] cache size poller: %s", exc)

    poll_thread = threading.Thread(
        target=_cache_size_poller, daemon=True, name="LocalEmbedDLPoll"
    )
    poll_thread.start()
    try:
        if proc.stdout is None:
            try:
                proc.wait(timeout=max(60.0, timeout))
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5.0)
                return "subprocess_timeout"
            return None if proc.returncode == 0 else f"subprocess_rc{proc.returncode}"
        while True:
            if _time.time() >= deadline:
                logger.warning(
                    "[LocalEmbed] %s 자식 프로세스 다운로드 %.0fs 초과 — 강제 종료",
                    name,
                    timeout,
                )
                try:
                    proc.kill()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=5.0)
                except Exception:
                    pass
                return "subprocess_timeout"
            line = proc.stdout.readline()
            if not line:
                rc = proc.poll()
                if rc is not None:
                    break
                _time.sleep(0.05)
                continue
            line = line.strip()
            if line == "OK":
                seen_ok = True
                continue
            if line.startswith("PROGRESS:"):
                saw_progress_ipc["value"] = True
                _STATE["dl_progress_estimated"] = False
                if progress_cb is not None:
                    try:
                        pct = float(line.split(":", 1)[1])
                        _STATE["dl_progress"] = pct
                        progress_cb(name, pct)
                    except Exception:
                        pass
                continue
    finally:
        poll_stop.set()
        try:
            err_thread.join(timeout=2.0)
        except Exception:
            pass
        try:
            poll_thread.join(timeout=2.0)
        except Exception:
            pass
    try:
        rc = proc.wait(timeout=5.0)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except Exception:
            pass
        return "subprocess_kill_after_eof"
    if rc == 0 and seen_ok:
        return None
    err_tail = "".join(err_buf)[-300:].strip()
    return f"subprocess_rc{rc}:{err_tail}"


def _try_sentence_transformers() -> bool:
    try:
        from sentence_transformers import SentenceTransformer
    except Exception as e:
        _STATE["init_error"] = f"sentence-transformers import: {e}"
        return False
    name = _resolve_model_name()
    dev = (os.getenv("HWIDO_LOCAL_EMBED_DEVICE") or "cpu").strip() or "cpu"
    logger.info(
        "[LocalEmbed] sentence-transformers 시도: %s (device=%s)", name, dev
    )
    try:
        timeout = float(os.getenv("HWIDO_BGE_M3_DL_TIMEOUT_SEC", "300") or 300)
    except (TypeError, ValueError):
        timeout = 300.0
    if _use_subprocess_dl() and not _hf_cache_has_model(name):
        logger.info(
            "[LocalEmbed] %s 캐시 미존재 — 자식 프로세스로 격리 다운로드 시도 "
            "(timeout=%.0fs, kill 가능)",
            name,
            timeout,
        )

        def _progress_log(model_name: str, pct: float) -> None:
            _STATE["dl_progress"] = pct
            try:
                logger.info(
                    "[LocalEmbed] %s 다운로드 진행 %.1f%%", model_name, pct * 100.0
                )
            except Exception:
                pass

        sub_err = _subprocess_prefetch(name, timeout, progress_cb=_progress_log)
        if sub_err is not None:
            _STATE["init_error"] = f"subprocess prefetch: {sub_err}"
            logger.warning(
                "[LocalEmbed] 자식 프로세스 격리 다운로드 실패(%s) — 다음 백엔드로 폴백",
                sub_err,
            )
            return False
        logger.info("[LocalEmbed] %s 자식 프로세스 다운로드 OK — in-process 로드", name)
    stop = _spawn_dl_watcher(name)
    t0 = __import__("time").time()
    try:
        model = SentenceTransformer(name, device=dev)
        _STATE["model"] = model
        _STATE["name"] = name
        _STATE["backend"] = "sentence-transformers"
        elapsed = __import__("time").time() - t0
        logger.info(
            "[LocalEmbed] 백엔드 활성: sentence-transformers (%.1fs)", elapsed
        )
        _STATE["load_seconds"] = elapsed
        return True
    except Exception as e:
        _STATE["init_error"] = f"sentence-transformers load: {e}"
        return False
    finally:
        stop.set()


def _try_onnxruntime() -> bool:
    try:
        import numpy as np  # noqa: F401
        import onnxruntime as ort
    except Exception as e:
        _STATE["init_error"] = f"onnxruntime import: {e}"
        return False
    onnx_path_env = (os.getenv("HWIDO_LOCAL_EMBED_ONNX") or "").strip()
    if onnx_path_env:
        path = Path(onnx_path_env)
    else:
        path = Path(__file__).resolve().parent / "models" / "minilm_l6.onnx"
    if not path.exists():
        _STATE["init_error"] = f"onnx model not found: {path}"
        return False
    try:
        try:
            from transformers import AutoTokenizer

            tok = AutoTokenizer.from_pretrained(
                os.getenv("HWIDO_LOCAL_EMBED_ONNX_TOKENIZER")
                or "sentence-transformers/all-MiniLM-L6-v2"
            )
        except Exception:
            tok = None
        sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        _STATE["model"] = sess
        _STATE["tokenizer"] = tok
        _STATE["name"] = path.name
        _STATE["backend"] = "onnxruntime"
        logger.info("[LocalEmbed] 백엔드 활성: onnxruntime (%s)", path.name)
        return True
    except Exception as e:
        _STATE["init_error"] = f"onnxruntime load: {e}"
        return False


def _try_hashing() -> bool:
    try:
        from sklearn.feature_extraction.text import HashingVectorizer
    except Exception as e:
        _STATE["init_error"] = f"sklearn HashingVectorizer import: {e}"
        return False
    try:
        vec = HashingVectorizer(
            n_features=_HASH_DIM, norm="l2", alternate_sign=False
        )
        _STATE["model"] = vec
        _STATE["name"] = f"hashing-{_HASH_DIM}"
        _STATE["backend"] = "hashing"
        if os.getenv("HWIDO_EMBED_QUIET_HASHING", "0").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        ):
            logger.info("[LocalEmbed] 백엔드 활성: hashing(%d) — py314 안정 RAG", _HASH_DIM)
        else:
            logger.warning(
                "[LocalEmbed] 백엔드 활성: hashing(%d) — RAG 품질 저하. "
                "tools/v328_runtime_doctor.py 처방을 따라 PyTorch/ONNX 복구 권장.",
                _HASH_DIM,
            )
        return True
    except Exception as e:
        _STATE["init_error"] = f"hashing init: {e}"
        return False


def _log_backend_active() -> None:
    be = _STATE.get("backend") or ""
    if be == "sentence-transformers":
        logger.info(
            "[LocalEmbed] v33 워밍업 완료 — embedding_backend=sentence-transformers model=%s",
            _STATE.get("name", ""),
        )


def probe_local_embed(memory_mgr: Any = None) -> bool:
    """3단 폴백 체인으로 임베더 초기화 시도. 성공 시 True (어떤 백엔드든 OK)."""
    if not is_local_embed_enabled():
        return False
    if _STATE["ready"]:
        if memory_mgr is not None:
            persist_embedding_status(memory_mgr)
        return True
    with _STATE["lock"]:
        if _STATE["ready"]:
            if memory_mgr is not None:
                persist_embedding_status(memory_mgr)
            return True
        order = (os.getenv("HWIDO_EMBED_ORDER") or "st,onnx,hash").strip().lower()
        for step in [s.strip() for s in order.split(",") if s.strip()]:
            if step in ("st", "sentence", "sentence-transformers"):
                if _try_sentence_transformers():
                    _STATE["ready"] = True
                    _log_backend_active()
                    if memory_mgr is not None:
                        persist_embedding_status(memory_mgr)
                    return True
            elif step in ("onnx", "onnxruntime"):
                if _try_onnxruntime():
                    _STATE["ready"] = True
                    _log_backend_active()
                    if memory_mgr is not None:
                        persist_embedding_status(memory_mgr)
                    return True
            elif step in ("hash", "hashing"):
                if _try_hashing():
                    _STATE["ready"] = True
                    _log_backend_active()
                    if memory_mgr is not None:
                        persist_embedding_status(memory_mgr)
                    return True
        logger.error(
            "[LocalEmbed] 모든 백엔드 실패. 최종 init_error=%s",
            _STATE.get("init_error", ""),
        )
        return False


def embed_text(content: str) -> Optional[List[float]]:
    """단일 텍스트 임베딩. 모든 백엔드 실패 시 None.

    백엔드별 차원:
      sentence-transformers: 모델 따라 (BGE-M3 1024 / MiniLM 384 ...)
      onnxruntime:           모델 따라 (MiniLM 384 권장)
      hashing:               384 (RAG 품질 미보장 — HWIDO_EMBED_REJECT_HASHING 시 None)
    """
    if not probe_local_embed():
        return None
    if _STATE["backend"] == "hashing" and os.getenv(
        "HWIDO_EMBED_REJECT_HASHING", "1"
    ).strip().lower() in ("1", "true", "yes", "on"):
        now = time.time()
        if now - float(_STATE.get("last_quality_warn_ts") or 0) > 300:
            logger.warning(
                "[LocalEmbed] hashing 백엔드는 RAG 품질 보장 안 됨 — None 반환. "
                "HWIDO_EMBED_REJECT_HASHING=0 으로 비활성 가능"
            )
            _STATE["last_quality_warn_ts"] = now
        return None
    backend = _STATE["backend"]
    model = _STATE["model"]
    if model is None:
        return None
    text = (content or "")[:8000]
    try:
        if backend == "sentence-transformers":
            vec = model.encode(text, normalize_embeddings=True)
            return [float(x) for x in vec.tolist()]
        if backend == "onnxruntime":
            return _embed_onnx(text)
        if backend == "hashing":
            arr = model.transform([text]).toarray()[0]
            return [float(x) for x in arr.tolist()]
    except Exception as e:
        logger.debug("[LocalEmbed] %s 인코딩 실패: %s", backend, e)
        return None
    return None


def _embed_onnx(text: str) -> Optional[List[float]]:
    sess = _STATE["model"]
    tok = _STATE.get("tokenizer")
    if sess is None or tok is None:
        return None
    try:
        import numpy as np

        enc = tok(text, return_tensors="np", truncation=True, max_length=256)
        feed = {k: v for k, v in enc.items() if k in {i.name for i in sess.get_inputs()}}
        outs = sess.run(None, feed)
        vec = outs[0]
        if hasattr(vec, "ndim") and vec.ndim == 3:
            vec = vec.mean(axis=1)
        vec = vec.reshape(-1)
        n = float(np.linalg.norm(vec)) or 1.0
        return [float(x) / n for x in vec.tolist()]
    except Exception as e:
        logger.debug("[LocalEmbed] onnx 인코딩 실패: %s", e)
        return None


def _ensure_bge_m3_first_boot(memory_mgr: Any = None) -> bool:
    """
    v34 — 부팅 시 메인 프로세스에서 BGE-M3 우선 로드.
    캐시 없으면 자식 프로세스 prefetch 후 in-process 로드.
    """
    if not is_local_embed_enabled():
        os.environ["HWIDO_LOCAL_EMBEDDINGS"] = "1"
    name = _resolve_model_name()
    cache_root = _hf_cache_root()
    bge_dir = cache_root / ("models--" + name.replace("/", "--")) / "snapshots"
    try:
        cache_ok = bge_dir.exists() and any(bge_dir.iterdir())
    except Exception:
        cache_ok = _hf_cache_has_model(name)

    if not cache_ok:
        use_sub = _use_subprocess_dl() or os.getenv(
            "HWIDO_BGE_M3_BOOT_PREFETCH", "1"
        ).strip().lower() in ("1", "true", "yes", "on")
        if use_sub:
            logger.warning("[LocalEmbed] BGE-M3 캐시 없음 — 자식 프로세스 다운로드")
            try:
                timeout = float(os.getenv("HWIDO_BGE_M3_DL_TIMEOUT_SEC", "300") or 300)
            except (TypeError, ValueError):
                timeout = 300.0
            err = _subprocess_prefetch(name, timeout)
            if err:
                logger.warning("[LocalEmbed] prefetch 실패: %s", err)

    t0 = time.time()
    boot_cap = float(os.getenv("HWIDO_BGE_M3_MAIN_BOOT_TIMEOUT_SEC", "120") or 120)
    if _STATE["ready"] and is_quality_backend():
        if memory_mgr is not None:
            persist_embedding_status(memory_mgr)
            memory_mgr.set_system_kv("bge_m3_loaded_main_proc", "1")
        return True

    with _STATE["lock"]:
        if _try_sentence_transformers():
            _STATE["ready"] = True
            elapsed = time.time() - t0
            logger.info(
                "[LocalEmbed] v34 BGE-M3 메인 프로세스 로드 (%.1fs, cap=%.0fs)",
                elapsed,
                boot_cap,
            )
            if memory_mgr is not None:
                memory_mgr.set_system_kv("bge_m3_loaded_main_proc", "1")
                memory_mgr.set_system_kv("hwido_bge_m3_loaded_ts", str(time.time()))
                persist_embedding_status(memory_mgr)
            return True

    if probe_local_embed(memory_mgr):
        if memory_mgr is not None and is_quality_backend():
            memory_mgr.set_system_kv("bge_m3_loaded_main_proc", "1")
        return True
    logger.warning(
        "[LocalEmbed] v34 메인 로드 실패 (%.1fs) — %s",
        time.time() - t0,
        _STATE.get("init_error", ""),
    )
    return False


def get_status() -> dict:
    return {
        "enabled": is_local_embed_enabled(),
        "ready": bool(_STATE["ready"]),
        "backend": _STATE["backend"] or "(none)",
        "model": _STATE["name"] or _resolve_model_name(),
        "init_error": _STATE.get("init_error", ""),
    }
