"""hwido_embedding_health.py -- v44 embedding backend diagnostics.

The local embedding chain can fall back to hashing on constrained runtimes.
That keeps the system alive, but materially degrades retrieval quality. This
module watches the backend, persists timeseries events, attempts safe recovery,
and surfaces actionable guidance through HUD/system_kv.
"""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional

logger = logging.getLogger("HwidoEmbedHealth")

_DEGRADED_THRESHOLD = 3
_RECOVERY_INTERVAL_SEC = 300
_HUD_WARN_INTERVAL_SEC = 1800


def _env_flag(*keys: str, default: str = "1") -> bool:
    for key in keys:
        raw = os.getenv(key, "").strip().lower()
        if not raw:
            continue
        return raw in ("1", "true", "yes", "on")
    return default.strip().lower() in ("1", "true", "yes", "on")


def embed_health_enabled() -> bool:
    return _env_flag("HWIDO_EMBED_HEALTH_ENABLED", "HWIDO_EMBED_HEALTH", default="1")


@dataclass
class EmbeddingHealthStatus:
    backend: str
    model: str
    is_degraded: bool
    consecutive_failures: int
    last_check_ts: float
    last_recovery_attempt_ts: float
    recommendation: str = ""


class EmbeddingHealthMonitor:
    def __init__(self, memory_mgr: Any) -> None:
        self.memory = memory_mgr
        self._consecutive_failures = 0
        self._last_check = 0.0
        self._last_recovery = 0.0
        self._last_hud_warning = 0.0
        self._alive = False
        self._thread: Optional[threading.Thread] = None
        self._hud = None
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.memory.db_path, timeout=10)

    def _ensure_schema(self) -> None:
        try:
            with self._connect() as conn:
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS embedding_health_log (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        backend TEXT,
                        model TEXT,
                        is_degraded INTEGER DEFAULT 0,
                        recovery_attempted INTEGER DEFAULT 0,
                        recovery_success INTEGER DEFAULT 0,
                        ts REAL NOT NULL
                    )"""
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_ehl_ts ON embedding_health_log(ts)"
                )
                conn.commit()
        except Exception as exc:
            logger.debug("[EmbedHealth] schema: %s", exc)

    def _read_backend_status(self) -> tuple[str, str]:
        backend = "unknown"
        model = ""
        try:
            from hwido_local_embeddings import get_status

            status = get_status() or {}
            backend = (status.get("backend") or "unknown").strip()
            model = (status.get("model") or "").strip()
        except Exception:
            pass
        return backend or "unknown", model

    def _recommendation(self, degraded: bool, failures: int) -> str:
        if not degraded:
            return ""
        if failures >= _DEGRADED_THRESHOLD:
            return (
                f"임베딩이 {failures}회 연속 hashing/비정상 상태입니다. "
                "Python 3.12 venv 복구 권장: scripts/setup_py312_venv.bat"
            )
        return f"임베딩 폴백 감지 ({failures}/{_DEGRADED_THRESHOLD})"

    def _persist_health_row(
        self,
        backend: str,
        model: str,
        *,
        is_degraded: bool,
        recovery_attempted: int = 0,
        recovery_success: int = 0,
    ) -> None:
        try:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO embedding_health_log "
                    "(backend, model, is_degraded, recovery_attempted, recovery_success, ts) "
                    "VALUES (?,?,?,?,?,?)",
                    (
                        backend,
                        model,
                        1 if is_degraded else 0,
                        recovery_attempted,
                        recovery_success,
                        time.time(),
                    ),
                )
                conn.commit()
        except Exception:
            pass

    def _persist_hot_kv(self, status: EmbeddingHealthStatus) -> None:
        try:
            self.memory.set_system_kv("hwido_embed_health_backend", status.backend)
            self.memory.set_system_kv("hwido_embed_health_model", status.model)
            self.memory.set_system_kv(
                "hwido_embed_health_degraded", "1" if status.is_degraded else "0"
            )
            self.memory.set_system_kv(
                "hwido_embed_health_failures", str(status.consecutive_failures)
            )
            if status.recommendation:
                self.memory.set_system_kv(
                    "hwido_embed_health_recommendation", status.recommendation
                )
        except Exception:
            pass

    def check_now(self, *, track_failure: bool = True) -> EmbeddingHealthStatus:
        """Read current backend health and optionally advance failure streak."""
        backend, model = self._read_backend_status()
        is_degraded = backend in ("hashing", "(none)", "", "unknown")
        failures = self._consecutive_failures

        if track_failure:
            if is_degraded:
                failures += 1
            else:
                if self._consecutive_failures > 0:
                    logger.info("[EmbedHealth] 백엔드 회복: %s", backend)
                failures = 0
            self._consecutive_failures = failures
            self._last_check = time.time()
            self._persist_health_row(backend, model, is_degraded=is_degraded)
        elif self._last_check <= 0:
            self._last_check = time.time()

        status = EmbeddingHealthStatus(
            backend=backend,
            model=model,
            is_degraded=is_degraded,
            consecutive_failures=failures,
            last_check_ts=self._last_check or time.time(),
            last_recovery_attempt_ts=self._last_recovery,
            recommendation=self._recommendation(is_degraded, failures),
        )
        self._persist_hot_kv(status)
        return status

    def attempt_recovery(self) -> bool:
        """Force a fresh backend probe instead of reusing current hashing state."""
        now = time.time()
        if (now - self._last_recovery) < _RECOVERY_INTERVAL_SEC:
            return False

        self._last_recovery = now
        try:
            from hwido_local_embeddings import force_reload_backend, get_status

            force_reload_backend()
            status = get_status() or {}
            new_backend = (status.get("backend") or "").strip()
            new_model = (status.get("model") or "").strip()
            success = new_backend in ("sentence-transformers", "onnxruntime")
            self._persist_health_row(
                new_backend or "unknown",
                new_model,
                is_degraded=not success,
                recovery_attempted=1,
                recovery_success=1 if success else 0,
            )
            if success:
                logger.info("[EmbedHealth] 복구 성공 -> %s", new_backend)
                self._consecutive_failures = 0
                return True
        except Exception as exc:
            logger.debug("[EmbedHealth] 복구 실패: %s", exc)
        return False

    def start_monitoring(self, hud=None) -> None:
        if self._alive or not embed_health_enabled():
            return
        self._alive = True
        self._hud = hud
        self._thread = threading.Thread(
            target=self._monitor_loop, daemon=True, name="EmbedHealthMonitor"
        )
        self._thread.start()
        logger.info("[EmbedHealth] 모니터 가동")

    def stop_monitoring(self) -> None:
        self._alive = False

    def _maybe_emit_hud_warning(self, status: EmbeddingHealthStatus) -> None:
        if self._hud is None or not status.recommendation:
            return
        now = time.time()
        if (now - self._last_hud_warning) < _HUD_WARN_INTERVAL_SEC:
            return
        self._last_hud_warning = now
        try:
            self._hud.append_learning_log(f"[⚠️ 임베딩 경고] {status.recommendation}")
        except Exception:
            pass

    def _monitor_loop(self) -> None:
        while self._alive:
            try:
                status = self.check_now(track_failure=True)
                if (
                    status.is_degraded
                    and status.consecutive_failures >= _DEGRADED_THRESHOLD
                ):
                    recovered = self.attempt_recovery()
                    if not recovered and status.consecutive_failures >= (_DEGRADED_THRESHOLD * 2):
                        self._maybe_emit_hud_warning(status)
                        try:
                            self.memory.set_system_kv(
                                "hwido_embed_degraded_warning",
                                status.recommendation,
                            )
                        except Exception:
                            pass
            except Exception as exc:
                logger.debug("[EmbedHealth] loop: %s", exc)
            time.sleep(_RECOVERY_INTERVAL_SEC)

    def get_health_report(self) -> str:
        status = self.check_now(track_failure=False)
        lines = [
            "🔬 [임베딩 건강 보고]",
            "",
            f"  현재 백엔드: {status.backend}",
            f"  모델: {status.model or '(없음)'}",
            f"  상태: {'⚠️ 폴백' if status.is_degraded else '✅ 정상'}",
            f"  연속 실패: {status.consecutive_failures}",
        ]
        if status.recommendation:
            lines.append("")
            lines.append(f"  💡 권고: {status.recommendation}")
        return "\n".join(lines)


_MONITOR: Optional[EmbeddingHealthMonitor] = None


def get_monitor(memory_mgr: Any = None) -> Optional[EmbeddingHealthMonitor]:
    global _MONITOR
    if memory_mgr is not None and _MONITOR is None:
        _MONITOR = EmbeddingHealthMonitor(memory_mgr)
    return _MONITOR
