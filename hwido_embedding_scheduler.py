"""HWIDO 임베딩 자동 유지 — 런타임 점검(v328) + 배치 웜업(v326) 주기 실행."""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger("HwidoEmbedSched")

_ROOT = Path(__file__).resolve().parent
_KV_DOCTOR_TS = "hwido_embed_doctor_last_ts"
_KV_WARM_TS = "hwido_embed_warm_last_ts"
_KV_WARM_OFFSET = "hwido_embed_warm_offset"
_KV_LAST_BACKEND = "hwido_embed_last_backend"

_lock = threading.Lock()
_running = False

HudLog = Optional[Callable[[str], None]]


def auto_maintain_enabled() -> bool:
    return os.getenv("HWIDO_EMBED_AUTO_MAINTAIN", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, str(default)) or default))
    except (TypeError, ValueError):
        return default


def doctor_interval_sec() -> int:
    return _env_int("HWIDO_EMBED_DOCTOR_INTERVAL_SEC", 6 * 3600)


def warm_interval_sec() -> int:
    return _env_int("HWIDO_EMBED_WARM_INTERVAL_SEC", 15 * 60)


def warm_batch_size() -> int:
    return _env_int("HWIDO_EMBED_WARM_BATCH_SIZE", 200)


def tick_interval_sec() -> int:
    return _env_int("HWIDO_EMBED_TICK_SEC", 120)


def boot_warm_enabled() -> bool:
    return os.getenv("HWIDO_EMBED_BOOT_WARM", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def boot_max_batches() -> int:
    return _env_int("HWIDO_EMBED_BOOT_MAX_BATCHES", 20)


def _kv_float(mm: Any, key: str) -> float:
    try:
        return float(mm.get_system_kv(key, "") or "0")
    except (TypeError, ValueError):
        return 0.0


def _kv_set(mm: Any, key: str, value: str) -> None:
    try:
        mm.set_system_kv(key, value)
    except Exception:
        pass


def _due(mm: Any, key: str, interval: float, now: float) -> bool:
    last = _kv_float(mm, key)
    return (now - last) >= interval


def _run_v328_diagnose(*, quiet: bool = True, save_file: bool = True) -> Dict[str, Any]:
    try:
        import importlib.util

        path = _ROOT / "tools" / "v328_runtime_doctor.py"
        spec = importlib.util.spec_from_file_location("hwido_v328_doctor", path)
        if spec is None or spec.loader is None:
            return {}
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.diagnose(quiet=quiet, save_file=save_file)
    except Exception as e:
        logger.debug("[EmbedSched] v328 diagnose: %s", e)
        return {"error": str(e)}


def run_runtime_doctor(
    memory_mgr: Any,
    hud_log: HudLog = None,
    *,
    save_json: bool = True,
) -> Dict[str, Any]:
    """PyTorch·ST·백엔드 점검. hashing이면 force_reload 시도."""
    from hwido_local_embeddings import (
        force_reload_backend,
        get_status,
        is_local_embed_enabled,
        persist_embedding_status,
        probe_local_embed,
    )

    if not is_local_embed_enabled():
        return {"skipped": True, "reason": "embeddings_off"}

    quiet_doc = os.getenv("HWIDO_EMBED_DOCTOR_QUIET", "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    try:
        from hwido_runtime_env import is_py314_stable_profile

        py314 = is_py314_stable_profile()
    except Exception:
        py314 = False
    if py314:
        save_json = False
        quiet_doc = True
    if save_json or py314:
        report = _run_v328_diagnose(quiet=quiet_doc, save_file=save_json)
    else:
        report = {}
    before = get_status().get("backend", "")
    skip_reload = os.getenv("HWIDO_EMBED_SKIP_DOCTOR_RELOAD", "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    if before in ("hashing", "", "(none)") and not skip_reload:
        force_reload_backend()
    probe_local_embed(memory_mgr)
    persist_embedding_status(memory_mgr)
    after = get_status().get("backend", "")
    _kv_set(memory_mgr, _KV_LAST_BACKEND, after or "")
    _kv_set(memory_mgr, _KV_DOCTOR_TS, str(time.time()))

    msg = f"[임베딩·점검] 백엔드 {before or '?'} → {after or '?'}"
    if after == "sentence-transformers":
        msg += f" ({get_status().get('model', '')[:40]})"
    elif after == "hashing":
        if py314:
            msg += " (py314 안정 hashing — RAG 동작)"
        else:
            msg += " — RAG 품질 저하, torch/ST 복구 필요"
    logger.info(msg)
    if hud_log:
        try:
            hud_log(msg)
        except Exception:
            pass
    return {
        "report": report,
        "backend_before": before,
        "backend_after": after,
    }


def run_warm_batch(
    memory_mgr: Any,
    hud_log: HudLog = None,
    *,
    batch_size: Optional[int] = None,
) -> Dict[str, Any]:
    """DB 청크 배치 웜업 — offset 순환, 메인 스레드 비블로킹용."""
    from hwido_local_embeddings import (
        embed_text,
        get_status,
        is_local_embed_enabled,
        persist_embedding_status,
        probe_local_embed,
    )

    if not is_local_embed_enabled():
        return {"skipped": True, "reason": "embeddings_off"}

    probe_local_embed(memory_mgr)
    persist_embedding_status(memory_mgr)
    backend = get_status().get("backend") or ""
    if backend == "hashing":
        return {"skipped": True, "backend": backend, "reason": "hashing"}
    if not backend or backend == "(none)":
        return {"skipped": True, "backend": backend, "reason": "no_backend"}

    batch = batch_size or warm_batch_size()
    try:
        offset = int(memory_mgr.get_system_kv(_KV_WARM_OFFSET, "0") or "0")
    except (TypeError, ValueError):
        offset = 0

    with sqlite3.connect(memory_mgr.db_path, timeout=15) as conn:
        total = int(
            conn.execute("SELECT COUNT(*) FROM quantum_vector_docs").fetchone()[0]
        )
        rows = conn.execute(
            "SELECT id, content FROM quantum_vector_docs ORDER BY id LIMIT ? OFFSET ?",
            (batch, offset),
        ).fetchall()

    if total == 0:
        _kv_set(memory_mgr, _KV_WARM_TS, str(time.time()))
        return {"skipped": False, "total": 0, "ok": 0, "batch": 0}

    ok = 0
    fail = 0
    for doc_id, content in rows:
        try:
            vec = embed_text((content or "")[:500])
            if vec and any(v != 0.0 for v in vec[:8]):
                ok += 1
            else:
                fail += 1
        except Exception as e:
            fail += 1
            if fail == 1:
                logger.debug("[EmbedSched] warm doc#%s: %s", doc_id, e)

    new_offset = offset + batch
    cycle_done = new_offset >= total
    if cycle_done:
        new_offset = 0

    _kv_set(memory_mgr, _KV_WARM_OFFSET, str(new_offset))
    _kv_set(memory_mgr, _KV_WARM_TS, str(time.time()))

    pct = min(100, int(100 * new_offset / max(1, total)))
    msg = (
        f"[임베딩·웜업] {ok}/{len(rows)}건 처리 "
        f"(전체 {total:,}, 다음 {new_offset:,}, ~{pct}%)"
    )
    if cycle_done:
        msg += " — 1회전 완료"
    logger.info(msg)
    if hud_log and (cycle_done or ok > 0):
        try:
            hud_log(msg)
        except Exception:
            pass

    return {
        "skipped": False,
        "backend": backend,
        "total": total,
        "batch": len(rows),
        "ok": ok,
        "fail": fail,
        "offset": new_offset,
        "cycle_done": cycle_done,
    }


def tick_embedding_maintenance(
    memory_mgr: Any,
    *,
    thinking: bool = False,
    hud_log: HudLog = None,
) -> None:
    """주기 타이머에서 호출 — v40 hashing 감지 시 즉시 복구 후 doctor·warm."""
    global _running
    if not auto_maintain_enabled():
        return
    if thinking:
        return
    if os.getenv("HWIDO_AUTO_EMBED_RECOVERY", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    ):
        try:
            from hwido_local_embeddings import force_reload_backend, get_status

            st = get_status()
            be = st.get("backend", "")
            if be in ("hashing", "(none)", ""):
                if os.getenv("HWIDO_EMBED_SKIP_DOCTOR_RELOAD", "0").strip().lower() not in (
                    "1",
                    "true",
                    "yes",
                    "on",
                ):
                    logger.warning("[EmbedSched v40] hashing detected — auto reload")
                    force_reload_backend()
                st = get_status()
                if st.get("backend") == "sentence-transformers" and hud_log:
                    try:
                        hud_log("[v40 임베딩] 자율 복구 완료 — BGE-M3")
                    except Exception:
                        pass
        except Exception as e:
            logger.debug("[EmbedSched] tick v40: %s", e)
    if not _lock.acquire(blocking=False):
        return
    if _running:
        _lock.release()
        return
    _running = True
    try:
        now = time.time()
        if _due(memory_mgr, _KV_DOCTOR_TS, doctor_interval_sec(), now):
            run_runtime_doctor(memory_mgr, hud_log=hud_log)
        if _due(memory_mgr, _KV_WARM_TS, warm_interval_sec(), now):
            run_warm_batch(memory_mgr, hud_log=hud_log)
        try:
            from hwido_embed_accelerator import tick_realtime_with_learning

            tick_realtime_with_learning(memory_mgr, hud_log=hud_log)
        except Exception as e:
            logger.debug("[EmbedSched] realtime pulse: %s", e)
    finally:
        _running = False
        _lock.release()


def schedule_boot_embedding_maintenance(
    memory_mgr: Any,
    *,
    hud_log: HudLog = None,
    init_hook: Optional[Callable[[], None]] = None,
) -> None:
    """부팅 후 백그라운드 — 점검 1회 + 웜업 배치(상한)."""

    def _boot() -> None:
        delay = float(os.getenv("HWIDO_EMBED_BOOT_DELAY_SEC", "5") or 5)
        time.sleep(max(1.0, delay))
        py314_light = False
        try:
            from hwido_runtime_env import is_py314_stable_profile

            py314_light = is_py314_stable_profile()
        except Exception:
            pass
        if not auto_maintain_enabled():
            if init_hook:
                try:
                    init_hook()
                except Exception:
                    pass
            return
        try:
            if init_hook:
                init_hook()
        except Exception as e:
            logger.debug("[EmbedSched] boot init: %s", e)
        if py314_light:
            logger.debug("[EmbedSched] py314 — 부팅 doctor·웜업 생략 (hashing 고정)")
            return
        try:
            run_runtime_doctor(memory_mgr, hud_log=hud_log)
        except Exception as e:
            logger.debug("[EmbedSched] boot doctor: %s", e)
        if not boot_warm_enabled():
            return
        max_batches = boot_max_batches()
        for i in range(max_batches):
            try:
                r = run_warm_batch(memory_mgr, hud_log=hud_log if i == 0 else None)
            except Exception as e:
                logger.debug("[EmbedSched] boot warm batch %s: %s", i, e)
                break
            if r.get("skipped"):
                break
            if r.get("cycle_done"):
                logger.info("[EmbedSched] 부팅 웜업 1회전 완료 (%d 배치)", i + 1)
                break
            time.sleep(0.5)

    threading.Thread(
        target=_boot, daemon=True, name="BootEmbedAutoMaint"
    ).start()
