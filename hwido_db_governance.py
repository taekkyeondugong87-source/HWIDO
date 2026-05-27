"""hwido_db_governance.py -- v44 SQLite governance loop.

Keeps long-running local state manageable by archiving stale integration notes,
pruning one-shot low-value patterns, trimming aged metrics, and scheduling
periodic VACUUM maintenance.
"""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger("HwidoDBGov")

_GOVERNANCE_INTERVAL_SEC = 24 * 3600
_ARCHIVE_AGE_DAYS = 90
_PATTERN_PRUNE_AGE_DAYS = 30


def _env_flag(*keys: str, default: str = "1") -> bool:
    for key in keys:
        raw = os.getenv(key, "").strip().lower()
        if not raw:
            continue
        return raw in ("1", "true", "yes", "on")
    return default.strip().lower() in ("1", "true", "yes", "on")


def db_governance_enabled() -> bool:
    return _env_flag(
        "HWIDO_DB_GOVERNANCE_ENABLED",
        "HWIDO_DB_GOVERNANCE",
        default="1",
    )


class DBGovernor:
    def __init__(self, memory_mgr: Any) -> None:
        self.memory = memory_mgr
        self._alive = False
        self._thread: Optional[threading.Thread] = None
        self._ensure_archive_schema()

    def _connect(self, timeout: int = 15) -> sqlite3.Connection:
        return sqlite3.connect(self.memory.db_path, timeout=timeout)

    def _table_exists(self, conn: sqlite3.Connection, table: str) -> bool:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone()
        return row is not None

    def _ensure_archive_schema(self) -> None:
        try:
            with self._connect() as conn:
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS integration_notes_archive (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        note TEXT,
                        source TEXT,
                        original_ts REAL,
                        archived_ts REAL
                    )"""
                )
                conn.commit()
        except Exception as exc:
            logger.debug("[DBGov] schema: %s", exc)

    def archive_old_integration_notes(self) -> int:
        try:
            cutoff = time.time() - (_ARCHIVE_AGE_DAYS * 86400)
            cutoff_iso = datetime.fromtimestamp(cutoff).isoformat()
            with self._connect() as conn:
                if not self._table_exists(conn, "integration_notes"):
                    return 0
                rows = conn.execute(
                    """SELECT id, note, source, ts FROM integration_notes
                       WHERE ts < ? LIMIT 500""",
                    (cutoff_iso,),
                ).fetchall()
                archived = 0
                for row_id, note, source, ts in rows:
                    try:
                        original_ts = (
                            datetime.fromisoformat(str(ts)).timestamp() if ts else 0.0
                        )
                    except Exception:
                        original_ts = 0.0
                    conn.execute(
                        "INSERT INTO integration_notes_archive "
                        "(note, source, original_ts, archived_ts) VALUES (?,?,?,?)",
                        (note, source, original_ts, time.time()),
                    )
                    conn.execute("DELETE FROM integration_notes WHERE id=?", (row_id,))
                    archived += 1
                conn.commit()
            if archived:
                logger.info("[DBGov] %d개 통합 노트 아카이브", archived)
            return archived
        except Exception as exc:
            logger.debug("[DBGov] archive: %s", exc)
            return 0

    def prune_low_quality_patterns(self) -> int:
        pruned = 0
        cutoff = time.time() - (_PATTERN_PRUNE_AGE_DAYS * 86400)
        tables = ("linguistic_patterns", "reasoning_patterns", "computation_skills")
        for table in tables:
            try:
                with self._connect() as conn:
                    if not self._table_exists(conn, table):
                        continue
                    cur = conn.execute(
                        f"DELETE FROM {table} WHERE frequency=1 AND last_used < ?",
                        (cutoff,),
                    )
                    pruned += cur.rowcount or 0
                    conn.commit()
            except Exception as exc:
                logger.debug("[DBGov] prune %s: %s", table, exc)
        if pruned:
            logger.info("[DBGov] %d개 저품질 패턴 정리", pruned)
        return pruned

    def prune_old_metrics(self) -> int:
        try:
            cutoff = time.time() - (90 * 86400)
            with self._connect() as conn:
                if not self._table_exists(conn, "metrics_timeseries"):
                    return 0
                cur = conn.execute(
                    "DELETE FROM metrics_timeseries WHERE ts < ?",
                    (cutoff,),
                )
                pruned = cur.rowcount or 0
                conn.commit()
            return pruned
        except Exception:
            return 0

    def vacuum_db(self) -> bool:
        try:
            last_vacuum = float(
                self.memory.get_system_kv("hwido_last_vacuum_ts", "0") or 0
            )
            if (time.time() - last_vacuum) < (7 * 86400):
                return False
            conn = sqlite3.connect(self.memory.db_path, timeout=60)
            try:
                conn.isolation_level = None
                conn.execute("VACUUM")
            finally:
                conn.close()
            self.memory.set_system_kv("hwido_last_vacuum_ts", str(time.time()))
            logger.info("[DBGov] VACUUM 완료")
            return True
        except Exception as exc:
            logger.debug("[DBGov] vacuum: %s", exc)
            return False

    def run_full_cycle(self) -> Dict[str, int]:
        return {
            "archived_notes": self.archive_old_integration_notes(),
            "pruned_patterns": self.prune_low_quality_patterns(),
            "pruned_metrics": self.prune_old_metrics(),
            "vacuumed": 1 if self.vacuum_db() else 0,
        }

    def start_loop(self) -> None:
        if self._alive or not db_governance_enabled():
            return
        self._alive = True
        self._thread = threading.Thread(
            target=self._governance_loop, daemon=True, name="DBGovernance"
        )
        self._thread.start()
        logger.info("[DBGov] 거버넌스 루프 가동 (24시간 주기)")

    def stop_loop(self) -> None:
        self._alive = False

    def _sleep_with_stop(self, total_sec: float) -> bool:
        end_at = time.time() + max(0.0, total_sec)
        while self._alive and time.time() < end_at:
            time.sleep(min(5.0, max(0.0, end_at - time.time())))
        return self._alive

    def _governance_loop(self) -> None:
        if not self._sleep_with_stop(3600):
            return
        while self._alive:
            try:
                self.run_full_cycle()
            except Exception as exc:
                logger.debug("[DBGov] loop: %s", exc)
            if not self._sleep_with_stop(_GOVERNANCE_INTERVAL_SEC):
                return

    def get_db_stats(self) -> str:
        try:
            db_size_mb = Path(self.memory.db_path).stat().st_size / 1024.0 / 1024.0
            tables = (
                "quantum_vector_docs",
                "integration_notes",
                "linguistic_patterns",
                "reasoning_patterns",
                "computation_skills",
                "stock_knowledge",
                "kg_nodes",
                "kg_edges",
            )
            lines = [f"💾 [DB 상태]", f"  크기: {db_size_mb:.1f} MB", "", "  주요 테이블:"]
            with self._connect(timeout=10) as conn:
                for table in tables:
                    if not self._table_exists(conn, table):
                        continue
                    count = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                    lines.append(f"    · {table:30s} {count:>10,}")
            last_vacuum = float(self.memory.get_system_kv("hwido_last_vacuum_ts", "0") or 0)
            if last_vacuum > 0:
                age_days = (time.time() - last_vacuum) / 86400.0
                lines.append("")
                lines.append(f"  마지막 VACUUM: {age_days:.1f}일 전")
            return "\n".join(lines)
        except Exception as exc:
            return f"DB 상태 오류: {exc}"


_GOV: Optional[DBGovernor] = None


def get_governor(memory_mgr: Any = None) -> Optional[DBGovernor]:
    global _GOV
    if memory_mgr is not None and _GOV is None:
        _GOV = DBGovernor(memory_mgr)
    return _GOV
