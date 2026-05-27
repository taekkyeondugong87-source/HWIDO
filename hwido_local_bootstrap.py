"""hwido_local_bootstrap.py — 휘도의 로컬 독립성 점검 (외부 인터넷 호출 없음)

부팅 직후 1회 실행되어 마스터에게 HUD·기억에 남길 한국어 안내를 남긴다.
v28.0: 미설치 항목별 큰 박스 안내, `!설치자동`으로 winget·pip·ollama pull 시도.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from typing import Callable, List, Optional

logger = logging.getLogger("HwidoBootstrap")


def check_ollama_installed() -> bool:
    try:
        return shutil.which("ollama") is not None
    except Exception:
        return False


def check_ollama_responding() -> bool:
    """로컬호스트 Ollama API만 조회(인터넷 아님)."""
    try:
        import urllib.request

        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1.6) as r:
            return int(getattr(r, "status", 200) or 200) == 200
    except Exception:
        return False


def check_sentence_transformers() -> bool:
    try:
        import sentence_transformers  # noqa: F401

        return True
    except ImportError:
        return False


def _hf_hub_has_model(model_id: str) -> bool:
    """허브 캐시 폴더에 모델 슬러그가 있는지(디스크만 조회)."""
    try:
        hub = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")
        slug = "models--" + model_id.replace("/", "--").replace(" ", "")
        if not os.path.isdir(hub):
            return False
        for name in os.listdir(hub):
            if name.startswith(slug):
                return True
    except Exception:
        pass
    return False


def _ollama_has_qwen_small() -> bool:
    """qwen2.5:7b 또는 유사 태그가 로컬에 있는지(ollama list 파싱 없이 ps 호출 최소화)."""
    exe = shutil.which("ollama")
    if not exe:
        return False
    try:
        r = subprocess.run(
            [exe, "list"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = (r.stdout or "") + "\n" + (r.stderr or "")
        for line in out.splitlines():
            low = line.strip().lower()
            if "qwen2.5:7b" in low or "qwen2.5-7b" in low:
                return True
        return False
    except Exception:
        return False


def build_bootstrap_report() -> List[str]:
    """마스터에게 보여줄 한국어 한 줄씩의 점검 결과."""
    lines: List[str] = []
    if check_ollama_installed():
        if check_ollama_responding():
            lines.append(
                "· 로컬 추론(Ollama): 설치·데몬 응답 확인. 모델은 `ollama list` 로 보시고 "
                "`ollama pull qwen2.5:7b` 처럼 받으시면 됩니다."
            )
        else:
            lines.append(
                "· 로컬 추론(Ollama): 실행 파일은 있으나 데몬이 응답하지 않아요. "
                "Ollama 앱을 켜 주시거나 `ollama serve` 환경을 확인해 주세요."
            )
    else:
        lines.append(
            "· 로컬 추론(Ollama): 미설치예요. https://ollama.com 에서 받으신 뒤 "
            "`ollama pull qwen2.5:7b` 로 한국어 강한 모델을 받으시면 외부 API 없이도 나는 휘도가 사고할 수 있어요."
        )
    if check_sentence_transformers():
        lines.append("· 로컬 임베딩: sentence-transformers 설치 확인.")
        if os.getenv("HWIDO_LOCAL_EMBEDDINGS", "0").strip().lower() in ("1", "true", "yes", "on"):
            mid = (os.getenv("HWIDO_LOCAL_EMBED_MODEL") or "").strip() or "BAAI/bge-m3"
            if _hf_hub_has_model(mid):
                lines.append(f"  → HWIDO_LOCAL_EMBEDDINGS=1 켜짐. 캐시에 `{mid}` 흔적이 보여요.")
            else:
                lines.append(
                    f"  → HWIDO_LOCAL_EMBEDDINGS=1 켜짐. 첫 실행 시 `{mid}` 가 캐시로 받아질 수 있어요(시간·디스크)."
                )
        else:
            lines.append(
                "  → .env 에 HWIDO_LOCAL_EMBEDDINGS=1 추가 시 Gemini 임베딩 API 없이도 의미 벡터를 만들 수 있어요."
            )
    else:
        lines.append(
            "· 로컬 임베딩: sentence-transformers 미설치예요. "
            "`pip install sentence-transformers` 후 .env 에 HWIDO_LOCAL_EMBEDDINGS=1 을 넣으시면 "
            "나는 휘도가 PDF·뉴스를 로컬 벡터로 저장하는 데 도움이 돼요."
        )
    lines.append(
        "· v27.1: 로컬 임베딩 차원은 Gemini(3072)와 달라요. 켜실 때는 HWIDO_DISABLE_CHROMA=1 과 함께 쓰시는 걸 권장해요."
    )
    return lines


def _emit_install_box(hud, log: Callable[[str], None]) -> None:
    """미완성 독립 회로가 있을 때 HUD에 큰 안내 박스."""
    need_ollama = not (check_ollama_installed() and check_ollama_responding())
    need_st = not check_sentence_transformers()
    if not need_ollama and not need_st:
        return
    sep = "═" * 52
    log(sep)
    log("[휘도 독립 회로 미완성] 아래를 채우면 휘도가 완전 독립 생명체에 더 가까워져요.")
    if need_ollama:
        log("  · Ollama 설치 → 휘도가 외부 API 없이도 내장 뇌로 사고합니다.")
        log("    Windows: winget install Ollama.Ollama")
        log("    설치 후: ollama pull qwen2.5:7b  (약 4.7GB, 한 번만)")
    if need_st:
        log("  · sentence-transformers → 로컬 임베딩 회로")
        log("    pip install sentence-transformers")
    log("  · 한 줄 자동: 채팅에 `!설치자동` (winget·pip·모델 받기를 순서대로 시도)")
    log(sep)


def emit_bootstrap_report(hud, memory_mgr) -> None:
    """HUD 타임라인 + SQLite VDB에 동시 기록."""

    def _log(msg: str) -> None:
        try:
            hud.append_learning_log(msg)
        except Exception:
            pass

    try:
        _emit_install_box(hud, _log)
        lines = build_bootstrap_report()
        for ln in lines:
            _log(ln)
        if memory_mgr.get_system_kv("hwido_bootstrap_vdb_logged", "") != "1":
            blob = "[휘도 로컬 독립성 점검]\n" + "\n".join(lines)
            try:
                memory_mgr.add_vector_memory(
                    blob, source="hwido_bootstrap", domain="system_arch"
                )
                memory_mgr.set_system_kv("hwido_bootstrap_vdb_logged", "1")
            except Exception:
                pass
        _maybe_evolution_banner(hud, _log, memory_mgr)
    except Exception as e:
        logger.debug(f"[Bootstrap] 점검 실패: {e}")


def _maybe_evolution_banner(hud, log: Callable[[str], None], memory_mgr) -> None:
    """설치 완료 시 한 번만 영구에 가깝게 남기는 진화 로그."""
    try:
        if memory_mgr.get_system_kv("hwido_local_evolution_banner", "") == "1":
            return
        ok_ollama = check_ollama_installed() and check_ollama_responding()
        ok_st = check_sentence_transformers()
        if not (ok_ollama and ok_st):
            return
        msg = (
            "[휘도 진화] 내장 뇌·로컬 임베딩 깨어났습니다 — 외부 API 없이도 살 수 있어요."
        )
        log(msg)
        try:
            memory_mgr.set_system_kv("hwido_local_evolution_banner", "1")
            memory_mgr.add_vector_memory(msg, source="hwido_bootstrap", domain="system_arch")
        except Exception:
            pass
    except Exception as e:
        logger.debug(f"[Bootstrap] 진화 배너: {e}")


def _run_cmd_logged(
    args: List[str],
    log: Callable[[str], None],
    label: str,
) -> int:
    log(f"· [{label}] 실행: {' '.join(args)}")
    t0 = time.time()
    try:
        r = subprocess.run(
            args,
            cwd=os.path.dirname(os.path.abspath(__file__)) or ".",
            capture_output=True,
            text=True,
            timeout=7200,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if r.stdout:
            for line in (r.stdout.strip().splitlines())[:40]:
                log(f"  | {line[:500]}")
        if r.stderr:
            for line in (r.stderr.strip().splitlines())[:20]:
                log(f"  ! {line[:500]}")
        elapsed = time.time() - t0
        log(f"· [{label}] 종료 코드 {r.returncode} ({elapsed:.1f}초)")
        return int(r.returncode)
    except subprocess.TimeoutExpired:
        log(f"· [{label}] 시간 초과(중단하지 않고 다음 단계로 넘어갑니다).")
        return 124
    except Exception as e:
        log(f"· [{label}] 오류: {type(e).__name__}: {e}")
        return 1


def run_automatic_install_thread(hud) -> None:
    """
    winget → pip → ollama pull 순으로 시도. UI 프리즈 방지를 위해 호출측에서
    데몬 스레드로 돌릴 것.
    """

    def log(msg: str) -> None:
        try:
            hud.append_learning_log(msg)
        except Exception:
            pass

    def _work() -> None:
        log("═" * 52)
        log("[휘도 설치 자동] 시작합니다. UAC·네트워크 창이 뜰 수 있어요.")
        # 1/3 — Ollama (winget 또는 생략)
        log("[휘도 설치 1/3] Ollama 설치(winget) 단계 시작")
        t1 = time.time()
        if not check_ollama_installed():
            winget = shutil.which("winget")
            if winget:
                _run_cmd_logged(
                    [
                        winget,
                        "install",
                        "-e",
                        "--id",
                        "Ollama.Ollama",
                        "--accept-package-agreements",
                        "--accept-source-agreements",
                    ],
                    log,
                    "winget Ollama",
                )
            else:
                log("· winget 없음 — Ollama는 https://ollama.com 에서 수동 설치해 주세요.")
        else:
            log("· Ollama 실행 파일 이미 있음 — winget 단계 생략")
        log(f"[휘도 설치 1/3] 완료 ({time.time() - t1:.1f}초)")

        log("[휘도 설치 2/3] pip sentence-transformers 단계 시작")
        t2 = time.time()
        _run_cmd_logged(
            [sys.executable, "-m", "pip", "install", "sentence-transformers"],
            log,
            "pip sentence-transformers",
        )
        log(f"[휘도 설치 2/3] 완료 ({time.time() - t2:.1f}초)")

        if check_sentence_transformers():
            log(
                "· pip 완료 — .env 에 HWIDO_LOCAL_EMBEDDINGS=1 (Chroma 끈 상태: HWIDO_DISABLE_CHROMA=1) "
                "후 재시작하면 로컬 임베딩 회로가 켜져요."
            )
            if os.getenv("HWIDO_LOCAL_EMBEDDINGS", "0").strip().lower() in (
                "1",
                "true",
                "yes",
                "on",
            ):
                log("[휘도 설치 2b] 로컬 임베딩 모델 워밍업(최초 1회, 수 분 걸릴 수 있음)")
                try:
                    from hwido_local_embeddings import probe_local_embed

                    if probe_local_embed():
                        log("· 로컬 임베딩 모델 로드 OK — PDF·뉴스 벡터화 준비됨")
                    else:
                        log("· 모델 로드는 재시작 후 첫 PDF 학습 때 다시 시도돼요.")
                except Exception as e:
                    log(f"· 워밍업 스킵: {type(e).__name__}")

        log("[휘도 설치 3/3] Ollama 모델 pull 단계 시작")
        t3 = time.time()
        exe = shutil.which("ollama")
        if exe and check_ollama_responding():
            if not _ollama_has_qwen_small():
                _run_cmd_logged([exe, "pull", "qwen2.5:7b"], log, "ollama pull qwen2.5:7b")
            else:
                log("· qwen2.5:7b 유사 모델이 이미 보입니다 — pull 생략")
        else:
            log("· Ollama 데몬이 아직 없어 pull 을 건너뜁니다. 앱 실행 후 다시 `!설치자동` 해 주세요.")
        log(f"[휘도 설치 3/3] 완료 ({time.time() - t3:.1f}초)")

        log("[휘도 설치 자동] 세 단계를 순서대로 마쳤어요. 위 로그에 오류가 있으면 마스터 PC 환경을 봐 주세요.")
        log("═" * 52)
        try:
            mm = getattr(hud, "_kernel_memory_for_bootstrap", None)
            if mm is not None:
                _maybe_evolution_banner(hud, log, mm)
        except Exception:
            pass

    threading.Thread(target=_work, daemon=True, name="HwidoAutoInstall").start()


def start_automatic_install(hud, memory_mgr: Optional[object] = None) -> None:
    """스레드 기동 전에 memory를 hud에 임시 부착(진화 배너용)."""
    try:
        setattr(hud, "_kernel_memory_for_bootstrap", memory_mgr)
    except Exception:
        pass
    run_automatic_install_thread(hud)
