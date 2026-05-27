"""OS/UI 부하 감지 — 무거운 학습·임베딩·PDF 인제스트 양보."""
from __future__ import annotations

import os
import sys
import time
from typing import Any, Optional

_DEFER_KV = "hwido_defer_heavy_until"


def _env_on(key: str, default: str = "1") -> bool:
    return os.getenv(key, default).strip().lower() in ("1", "true", "yes", "on")


def defer_heavy_learning(memory_mgr: Any = None) -> bool:
    """
    True면 PDF 대량 인제스트·임베딩 펄스·실시간 임베딩을 줄이거나 건너뜀.
    · 메인 스레드 지연 KV
    · hwido_defer_heavy_until (자가치유가 설정)
    · HWIDO_DEFER_HEAVY_LEARNING=1
    """
    if _env_on("HWIDO_DEFER_HEAVY_LEARNING", "0"):
        return True
    if memory_mgr is not None:
        try:
            until = float(memory_mgr.get_system_kv(_DEFER_KV, "0") or 0)
            if until > time.time():
                return True
            lag = float(memory_mgr.get_system_kv("hwido_last_main_lag_ms", "0") or 0)
            thr = float(os.getenv("HWIDO_MAIN_LAG_DEFER_MS", "2800") or 2800)
            if lag >= thr:
                memory_mgr.set_system_kv(_DEFER_KV, str(time.time() + _defer_seconds()))
                return True
        except (TypeError, ValueError):
            pass
    return False


def _defer_seconds() -> float:
    try:
        return max(120.0, float(os.getenv("HWIDO_DEFER_HEAVY_SEC", "900") or 900))
    except (TypeError, ValueError):
        return 900.0


def set_defer_heavy_learning(
    memory_mgr: Any,
    seconds: Optional[float] = None,
    *,
    reason: str = "",
) -> None:
    if memory_mgr is None:
        return
    sec = seconds if seconds is not None else _defer_seconds()
    try:
        memory_mgr.set_system_kv(_DEFER_KV, str(time.time() + sec))
        if reason:
            memory_mgr.set_system_kv("hwido_defer_heavy_reason", reason[:120])
    except Exception:
        pass


def effective_ingest_limits(
    memory_mgr: Any = None,
) -> tuple[int, int]:
    """(max_files, max_chunks) — 부하·py314 시 상한 축소."""
    try:
        from hwido_pdf_ingest_policy import ingest_limits

        mf, mc = ingest_limits()
    except Exception:
        mf, mc = 8, 160

    if defer_heavy_learning(memory_mgr):
        mf = min(mf, int(os.getenv("HWIDO_DEFER_MAX_FILES", "2") or 2))
        mc = min(mc, int(os.getenv("HWIDO_DEFER_MAX_CHUNKS", "36") or 36))
    elif sys.version_info >= (3, 14):
        mf = min(mf, int(os.getenv("HWIDO_PY314_MAX_FILES", "3") or 3))
        mc = min(mc, int(os.getenv("HWIDO_PY314_MAX_CHUNKS", "56") or 56))

    return max(1, mf), max(8, mc)


def embed_pulse_allowed(memory_mgr: Any = None) -> bool:
    if defer_heavy_learning(memory_mgr):
        return False
    if sys.version_info >= (3, 14) and not _env_on(
        "HWIDO_PY314_EMBED_PULSE", "0"
    ):
        return False
    return True


def realtime_embed_allowed(memory_mgr: Any = None) -> bool:
    if defer_heavy_learning(memory_mgr):
        return False
    if sys.version_info >= (3, 14) and not _env_on(
        "HWIDO_PY314_REALTIME_EMBED", "0"
    ):
        return False
    return True
