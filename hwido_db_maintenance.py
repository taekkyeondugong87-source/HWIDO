"""v32.3-H1: SQLite WAL checkpoint / VACUUM / ANALYZE coordinator."""
from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger("hwido.db_maint")

_HISTORY_KV = "hwido_db_maint_history"
_COOLDOWN_SEC = 8.0


def _enabled() -> bool:
    v = (os.getenv("HWIDO_DB_MAINTENANCE") or os.getenv("HWIDO_DB_MAINTAIN") or "1").strip().lower()
    return v not in ("0", "false", "off", "no")


def _checkpoint_interval_h() -> float:
    return float(
        os.getenv("HWIDO_DB_CHECKPOINT_INTERVAL_HOURS")
        or os.getenv("HWIDO_DB_CHECKPOINT_H", "1")
        or 1
    )


def _vacuum_interval_h() -> float:
    return float(
        os.getenv("HWIDO_DB_VACUUM_INTERVAL_HOURS")
        or os.getenv("HWIDO_DB_VACUUM_H", "24")
        or 24
    )


def _analyze_interval_d() -> float:
    return float(
        os.getenv("HWIDO_DB_ANALYZE_INTERVAL_DAYS")
        or os.getenv("HWIDO_DB_ANALYZE_D", "7")
        or 7
    )


def _json_kv_get(raw_get: Callable[[str, str], str], key: str, default: Any) -> Any:
    raw = raw_get(key, "")
    if not (raw or "").strip():
        return default
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return default


def _json_kv_set(raw_set: Callable[[str, str], None], key: str, value: Any) -> None:
    try:
        raw_set(key, json.dumps(value, ensure_ascii=False)[:7900])
    except (TypeError, ValueError) as e:
        logger.debug("[db_maint] kv_set %s: %s", key, e)


class SQLiteMaintenanceCoordinator:
    """WAL/VACUUM/ANALYZE — 8초 사용자 쿨다운, system_kv 영속."""

    def __init__(self, memory_mgr):
        self.memory_mgr = memory_mgr
        self.db_path = memory_mgr.db_path
        self._lock = threading.Lock()
        self._vacuum_thread: Optional[threading.Thread] = None
        self._last_user_input_ts = 0.0
        self.last_checkpoint_ts = self._ts_from_kv("hwido_db_last_checkpoint")
        self.last_vacuum_ts = self._ts_from_kv("hwido_db_last_vacuum")
        self.last_analyze_ts = self._ts_from_kv("hwido_db_last_analyze")
        if (
            not self.last_checkpoint_ts
            and not self.last_vacuum_ts
            and not self.last_analyze_ts
            and os.getenv("HWIDO_DB_MAINT_RUN_ON_BOOT", "").strip().lower()
            not in ("1", "true", "yes", "on")
        ):
            now = time.time()
            self.last_checkpoint_ts = now
            self.last_vacuum_ts = now
            self.last_analyze_ts = now

    @classmethod
    def from_memory_manager(cls, memory_mgr) -> "SQLiteMaintenanceCoordinator":
        return cls(memory_mgr)

    def _kv_get(self, key: str, default: Any = "") -> Any:
        return _json_kv_get(self.memory_mgr.get_system_kv, key, default)

    def _kv_set(self, key: str, value: Any) -> None:
        _json_kv_set(self.memory_mgr.set_system_kv, key, value)

    def _ts_from_kv(self, key: str) -> float:
        data = self._kv_get(key, {})
        if isinstance(data, dict):
            try:
                return float(data.get("ts") or 0)
            except (TypeError, ValueError):
                pass
        return 0.0

    def notify_user_input(self) -> None:
        self._last_user_input_ts = time.time()

    def _cooldown_ok(self, force: bool) -> bool:
        if force:
            return True
        if (time.time() - self._last_user_input_ts) < _COOLDOWN_SEC:
            return False
        return True

    def _append_history(self, op: str, payload: Dict) -> None:
        hist: List[Dict] = self._kv_get(_HISTORY_KV, [])
        if not isinstance(hist, list):
            hist = []
        entry = {"op": op, "ts": time.time(), **payload}
        hist.append(entry)
        cutoff = time.time() - 7 * 86400
        hist = [h for h in hist if float(h.get("ts") or 0) >= cutoff][-200:]
        self._kv_set(_HISTORY_KV, hist)

    def _wal_bytes(self) -> int:
        p = Path(self.db_path + "-wal")
        return p.stat().st_size if p.exists() else 0

    def _shm_bytes(self) -> int:
        p = Path(self.db_path + "-shm")
        return p.stat().st_size if p.exists() else 0

    def _estimate_fragmentation_pct(self) -> float:
        try:
            with sqlite3.connect(self.db_path, timeout=8) as conn:
                page_count = int(conn.execute("PRAGMA page_count").fetchone()[0] or 0)
                freelist = int(conn.execute("PRAGMA freelist_count").fetchone()[0] or 0)
            if page_count <= 0:
                return 0.0
            return round(100.0 * freelist / page_count, 2)
        except Exception:
            return 0.0

    def checkpoint_wal(self, force: bool = False) -> Dict[str, Any]:
        if not _enabled():
            return {"ok": False, "reason": "disabled"}
        if not self._cooldown_ok(force):
            return {"ok": False, "reason": "skipped_cooldown"}
        now = time.time()
        if not force and (now - self.last_checkpoint_ts) < _checkpoint_interval_h() * 3600:
            return {"ok": False, "reason": "interval_not_due"}
        with self._lock:
            wal_before = self._wal_bytes()
            try:
                with sqlite3.connect(self.db_path, timeout=12) as conn:
                    row = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                frames_cp = int(row[0]) if row else 0
                frames_moved = int(row[1]) if row and len(row) > 1 else 0
                wal_after = self._wal_bytes()
                self.last_checkpoint_ts = time.time()
                out = {
                    "ok": True,
                    "frames_checkpointed": frames_cp,
                    "frames_moved": frames_moved,
                    "wal_size_before_kb": round(wal_before / 1024, 1),
                    "wal_size_after_kb": round(wal_after / 1024, 1),
                    "ts": self.last_checkpoint_ts,
                }
                self._kv_set("hwido_db_last_checkpoint", out)
                self._append_history("checkpoint", out)
                self._kv_set("hwido_db_maintenance_stats", self.get_maintenance_stats())
                return out
            except Exception as e:
                err = {"ok": False, "reason": str(e), "category": "sqlite_busy"}
                self._append_history("checkpoint", err)
                return err

    def _vacuum_worker(self, force: bool, hud_cb: Optional[Callable[[str], None]]) -> None:
        def _log(msg: str) -> None:
            if hud_cb:
                try:
                    hud_cb(msg)
                except Exception:
                    pass

        if not self._cooldown_ok(force):
            return
        now = time.time()
        if not force and (now - self.last_vacuum_ts) < _vacuum_interval_h() * 3600:
            return
        try:
            db_size = os.path.getsize(self.db_path)
            free = shutil.disk_usage(os.path.dirname(self.db_path) or ".").free
            if free < db_size * 2:
                _log(
                    f"[DB 유지] VACUUM 거부 — 디스크 여유 {free // (1024*1024)}MB "
                    f"< DB×2 ({db_size * 2 // (1024*1024)}MB 필요)"
                )
                return
        except Exception:
            pass
        t0 = time.time()
        size_before = os.path.getsize(self.db_path)
        for attempt in range(2):
            try:
                with sqlite3.connect(self.db_path, timeout=60) as conn:
                    conn.execute("VACUUM;")
                size_after = os.path.getsize(self.db_path)
                saved_pct = (
                    round(100.0 * (size_before - size_after) / size_before, 2)
                    if size_before > 0
                    else 0.0
                )
                self.last_vacuum_ts = time.time()
                out = {
                    "ok": True,
                    "size_before_mb": round(size_before / 1e6, 2),
                    "size_after_mb": round(size_after / 1e6, 2),
                    "saved_pct": saved_pct,
                    "elapsed_sec": round(time.time() - t0, 1),
                    "ts": self.last_vacuum_ts,
                }
                self._kv_set("hwido_db_last_vacuum", out)
                self._append_history("vacuum", out)
                self._kv_set("hwido_db_maintenance_stats", self.get_maintenance_stats())
                _log(f"[DB 유지] VACUUM 완료 — {out}")
                return
            except Exception as e:
                if attempt == 0:
                    time.sleep(2.0)
                    continue
                err = {"ok": False, "reason": str(e), "ts": time.time()}
                self._append_history("vacuum", err)
                _log(f"[DB 유지] VACUUM 실패 — {e}")

    def vacuum_db(self, force: bool = False, hud_cb: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
        if not _enabled():
            return {"ok": False, "reason": "disabled"}
        if self._vacuum_thread and self._vacuum_thread.is_alive():
            return {"ok": False, "reason": "vacuum_in_progress"}
        self._vacuum_thread = threading.Thread(
            target=self._vacuum_worker,
            args=(force, hud_cb),
            daemon=True,
            name="HwidoDbVacuum",
        )
        self._vacuum_thread.start()
        return {"ok": True, "reason": "vacuum_scheduled_async"}

    def analyze_db(self, force: bool = False) -> Dict[str, Any]:
        if not _enabled():
            return {"ok": False, "reason": "disabled"}
        if not self._cooldown_ok(force):
            return {"ok": False, "reason": "skipped_cooldown"}
        now = time.time()
        if not force and (now - self.last_analyze_ts) < _analyze_interval_d() * 86400:
            return {"ok": False, "reason": "interval_not_due"}
        with self._lock:
            try:
                t0 = time.time()
                with sqlite3.connect(self.db_path, timeout=20) as conn:
                    tables = [
                        r[0]
                        for r in conn.execute(
                            "SELECT name FROM sqlite_master WHERE type='table'"
                        ).fetchall()
                    ]
                    conn.execute("ANALYZE;")
                self.last_analyze_ts = time.time()
                out = {
                    "ok": True,
                    "tables_analyzed": len(tables),
                    "elapsed_ms": int((time.time() - t0) * 1000),
                    "ts": self.last_analyze_ts,
                }
                self._kv_set("hwido_db_last_analyze", out)
                self._append_history("analyze", out)
                self._kv_set("hwido_db_maintenance_stats", self.get_maintenance_stats())
                return out
            except Exception as e:
                err = {"ok": False, "reason": str(e)}
                self._append_history("analyze", err)
                return err

    def _counts_last_7d(self) -> Dict[str, int]:
        hist: List[Dict] = self._kv_get(_HISTORY_KV, [])
        if not isinstance(hist, list):
            return {"checkpoint": 0, "vacuum": 0, "analyze": 0}
        cutoff = time.time() - 7 * 86400
        counts = {"checkpoint": 0, "vacuum": 0, "analyze": 0}
        for h in hist:
            if float(h.get("ts") or 0) < cutoff:
                continue
            op = h.get("op", "")
            if op in counts and h.get("ok") is not False:
                counts[op] += 1
        return counts

    @staticmethod
    def _with_reduced_mb(record: Any) -> Dict[str, Any]:
        if not isinstance(record, dict):
            return {}
        r = dict(record)
        if "reduced_mb" not in r:
            if "wal_size_before_kb" in r:
                r["reduced_mb"] = round(
                    (float(r.get("wal_size_before_kb") or 0) - float(r.get("wal_size_after_kb") or 0))
                    / 1024,
                    2,
                )
            elif "size_before_mb" in r:
                r["reduced_mb"] = round(
                    float(r.get("size_before_mb") or 0) - float(r.get("size_after_mb") or 0),
                    2,
                )
        return r

    def get_maintenance_stats(self) -> Dict[str, Any]:
        counts = self._counts_last_7d()
        wal_b = self._wal_bytes()
        return {
            "db_size_mb": round(os.path.getsize(self.db_path) / 1e6, 2),
            "wal_size_mb": round(wal_b / 1e6, 2),
            "wal_size_kb": round(wal_b / 1024, 1),
            "shm_size_kb": round(self._shm_bytes() / 1024, 1),
            "fragmentation_pct": self._estimate_fragmentation_pct(),
            "counts_7d": counts,
            "last_checkpoint": self._with_reduced_mb(self._kv_get("hwido_db_last_checkpoint", {})),
            "last_vacuum": self._with_reduced_mb(self._kv_get("hwido_db_last_vacuum", {})),
            "last_analyze": self._kv_get("hwido_db_last_analyze", {}),
        }

    def format_hud_report(self) -> str:
        s = self.get_maintenance_stats()
        c = s.get("counts_7d") or {}
        lines = [
            "[DB 상태 v32.3]",
            f"· DB {s.get('db_size_mb')}MB · WAL {s.get('wal_size_kb')}KB · SHM {s.get('shm_size_kb')}KB",
            f"· 단편화 추정 {s.get('fragmentation_pct')}%",
            f"· 최근 7일: checkpoint×{c.get('checkpoint',0)} vacuum×{c.get('vacuum',0)} analyze×{c.get('analyze',0)}",
        ]
        for key, label in (
            ("last_checkpoint", "체크포인트"),
            ("last_vacuum", "VACUUM"),
            ("last_analyze", "ANALYZE"),
        ):
            rec = s.get(key) or {}
            if isinstance(rec, dict) and rec.get("ok"):
                lines.append(f"  → {label}: {rec}")
        lines.append("· `!DB 압축` 즉시 WAL+VACUUM · `!DB 통계` 상세")
        return "\n".join(lines)

    def run_scheduled(
        self,
        checkpoint_h: float,
        vacuum_h: float,
        analyze_d: float,
    ) -> Dict[str, Dict]:
        """타이머에서 호출. 주기 충족 시 checkpoint / vacuum / analyze."""
        now = time.time()
        out: Dict[str, Dict] = {}
        if now - self.last_checkpoint_ts >= checkpoint_h * 3600:
            r = self.checkpoint_wal(force=False)
            if r.get("ok"):
                out["checkpoint"] = r
        if now - self.last_vacuum_ts >= vacuum_h * 3600:
            r = self.vacuum_db(force=False)
            if r.get("ok") or r.get("reason") == "vacuum_scheduled_async":
                out["vacuum"] = r
        if now - self.last_analyze_ts >= analyze_d * 86400:
            r = self.analyze_db(force=False)
            if r.get("ok"):
                out["analyze"] = r
        return out

    def run_scheduled_tick(self) -> Dict[str, Dict]:
        return self.run_scheduled(
            _checkpoint_interval_h(),
            _vacuum_interval_h(),
            _analyze_interval_d(),
        )

    def force_compact(self, hud_cb: Optional[Callable[[str], None]] = None) -> Dict[str, Dict]:
        cp = self.checkpoint_wal(force=True)
        vac = self.vacuum_db(force=True, hud_cb=hud_cb)
        return {"checkpoint": cp, "vacuum": vac}
