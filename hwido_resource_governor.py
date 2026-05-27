"""로컬 PC 자원 — UI 우선, 백그라운드는 남는 CPU 코어 활용."""
from __future__ import annotations

import logging
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Optional

logger = logging.getLogger("HwidoResourceGov")

_POOL: Optional[ThreadPoolExecutor] = None
_POOL_LOCK = threading.Lock()


def ui_performance_mode() -> str:
    """
    stable — HUD 경량·3D틸트 OFF·진화/DMN 양보
    balanced — 기본
    performance — 시각 효과·고속 학습 허용
    """
    raw = (os.getenv("HWIDO_UI_PERFORMANCE_MODE") or "").strip().lower()
    if raw in ("stable", "balanced", "performance"):
        return raw
    if sys.version_info >= (3, 14):
        return "stable"
    try:
        from hwido_system_load import defer_heavy_learning

        if defer_heavy_learning():
            return "stable"
    except Exception:
        pass
    return "balanced"


def cpu_worker_cap() -> int:
    """백그라운드 동시 작업 — UI·시스템용 2코어 여유."""
    try:
        n = os.cpu_count() or 4
    except Exception:
        n = 4
    try:
        reserve = int(os.getenv("HWIDO_CPU_RESERVE", "2") or 2)
    except (TypeError, ValueError):
        reserve = 2
    cap = max(1, n - max(1, reserve))
    try:
        hard = int(os.getenv("HWIDO_BG_WORKERS", "0") or 0)
        if hard > 0:
            cap = min(cap, hard)
    except (TypeError, ValueError):
        pass
    return max(1, min(6, cap))


def subsystem_enabled(name: str, memory_mgr: Any = None) -> bool:
    """stable 모드에서 부하 큰 하위 시스템 일시 비활성."""
    mode = ui_performance_mode()
    if mode == "performance":
        return True
    if mode == "balanced":
        if name in ("evolution",):
            try:
                from hwido_system_load import defer_heavy_learning

                return not defer_heavy_learning(memory_mgr)
            except Exception:
                return True
        return True
    # stable
    if name in ("evolution", "life_cycle_pulse", "pdf_edge_backfill"):
        return False
    if name == "dmn":
        return os.getenv("HWIDO_DMN", "1").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )
    if name == "embed_maint":
        return os.getenv("HWIDO_EMBED_AUTO_MAINTAIN", "1").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )
    return True


def hud_3d_tilt_enabled() -> bool:
    if os.getenv("HWIDO_HUD_3D_TILT", "").strip().lower() in ("0", "false", "off", "no"):
        return False
    if ui_performance_mode() == "stable":
        return False
    return os.getenv("HWIDO_HUD_3D_TILT", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def hud_tilt_interval_ms() -> int:
    if ui_performance_mode() == "stable":
        return 100
    if ui_performance_mode() == "balanced":
        return 50
    return 33


def hud_ui_poll_ms() -> int:
    if ui_performance_mode() == "stable":
        return max(200, int(os.getenv("HWIDO_HUD_UI_POLL_MS", "280") or 280))
    return int(os.getenv("HWIDO_HUD_UI_POLL_MS", "150") or 150)


def _lower_thread_priority() -> None:
    if sys.platform != "win32":
        return
    if os.getenv("HWIDO_BG_PRIORITY_LOW", "1").strip().lower() in (
        "0",
        "false",
        "off",
        "no",
    ):
        return
    try:
        import psutil

        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    except Exception:
        pass


def background_pool() -> ThreadPoolExecutor:
    global _POOL
    with _POOL_LOCK:
        if _POOL is None:
            _POOL = ThreadPoolExecutor(
                max_workers=cpu_worker_cap(),
                thread_name_prefix="HwidoBg",
            )
    return _POOL


def run_background(
    name: str,
    fn: Callable[..., Any],
    *args: Any,
    **kwargs: Any,
) -> None:
    """낮은 우선순위·풀 제한으로 백그라운드 실행."""

    def _job() -> None:
        _lower_thread_priority()
        try:
            fn(*args, **kwargs)
        except Exception as e:
            logger.debug("[%s] %s", name, e)

    try:
        background_pool().submit(_job)
    except Exception:
        t = threading.Thread(target=_job, daemon=True, name=name)
        t.start()


def apply_process_tuning() -> dict:
    """부팅 시 1회 — 모드·워커 수 로그."""
    mode = ui_performance_mode()
    cap = cpu_worker_cap()
    os.environ.setdefault("HWIDO_UI_PERFORMANCE_MODE", mode)
    if mode == "stable":
        os.environ.setdefault("HWIDO_HUD_3D_TILT", "0")
        os.environ.setdefault("HWIDO_HUD_STATUS_TICK_MS", "8000")
        os.environ.setdefault("HWIDO_HUD_UI_POLL_MS", "200")
    info = {
        "mode": mode,
        "cpu_workers": cap,
        "cpu_count": os.cpu_count(),
        "tilt": hud_3d_tilt_enabled(),
    }
    logger.info(
        "[ResourceGov] mode=%s workers=%s cpus=%s tilt=%s",
        mode,
        cap,
        info["cpu_count"],
        info["tilt"],
    )
    return info
