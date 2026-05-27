"""hwido_observability.py -- v44 operational metrics layer.

Collects lightweight in-process metrics and periodically flushes them to
SQLite/system_kv so the live runtime can be inspected over long horizons.
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import statistics
import threading
import time
from collections import defaultdict, deque
from typing import Any, Deque, Dict, Optional

logger = logging.getLogger("HwidoObservability")


def _env_flag(*keys: str, default: str = "1") -> bool:
    for key in keys:
        raw = os.getenv(key, "").strip().lower()
        if not raw:
            continue
        return raw in ("1", "true", "yes", "on")
    return default.strip().lower() in ("1", "true", "yes", "on")


def observability_enabled() -> bool:
    return _env_flag("HWIDO_OBSERVABILITY_ENABLED", "HWIDO_OBSERVABILITY", default="1")


class MetricsCollector:
    def __init__(self, memory_mgr: Any) -> None:
        self.memory = memory_mgr
        self._latency_buffer: Deque[tuple[float, float, str]] = deque(maxlen=1000)
        self._engine_calls: Dict[str, Dict[str, int]] = defaultdict(
            lambda: {"success": 0, "fail": 0}
        )
        self._lock = threading.Lock()
        self._flush_interval = 300
        self._alive = False
        self._flush_thread: Optional[threading.Thread] = None
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.memory.db_path, timeout=10)

    def _ensure_schema(self) -> None:
        try:
            with self._connect() as conn:
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS metrics_timeseries (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        metric_name TEXT NOT NULL,
                        metric_value REAL NOT NULL,
                        metric_tags TEXT,
                        ts REAL NOT NULL
                    )"""
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_mt_name_ts "
                    "ON metrics_timeseries(metric_name, ts)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_mt_ts ON metrics_timeseries(ts)"
                )
                conn.commit()
        except Exception as exc:
            logger.debug("[Observability] schema: %s", exc)

    def record_response_latency(self, latency_sec: float, engine: str = "") -> None:
        if not observability_enabled():
            return
        with self._lock:
            self._latency_buffer.append((time.time(), float(latency_sec), engine or "unknown"))

    def record_engine_call(self, engine: str, success: bool) -> None:
        if not observability_enabled():
            return
        with self._lock:
            bucket = self._engine_calls[engine or "unknown"]
            bucket["success" if success else "fail"] += 1

    def get_latency_percentiles(self) -> Dict[str, float]:
        with self._lock:
            values = sorted(lat for _, lat, _ in self._latency_buffer)
        return self._compute_percentiles(values)

    def _compute_percentiles(self, values: list[float]) -> Dict[str, float]:
        if not values:
            return {}
        idx95 = min(len(values) - 1, int(len(values) * 0.95))
        idx99 = min(len(values) - 1, int(len(values) * 0.99))
        return {
            "p50": values[len(values) // 2],
            "p95": values[idx95],
            "p99": values[idx99],
            "samples": float(len(values)),
            "mean": statistics.mean(values),
        }

    def get_engine_stats(self) -> Dict[str, Dict[str, float]]:
        with self._lock:
            snapshot = {
                engine: {"success": counts["success"], "fail": counts["fail"]}
                for engine, counts in self._engine_calls.items()
            }
        result: Dict[str, Dict[str, float]] = {}
        for engine, counts in snapshot.items():
            total = counts["success"] + counts["fail"]
            result[engine] = {
                "success": float(counts["success"]),
                "fail": float(counts["fail"]),
                "total": float(total),
                "success_rate": counts["success"] / max(1, total),
            }
        return result

    def _extra_gauges(self) -> list[tuple[str, float, Optional[str]]]:
        gauges: list[tuple[str, float, Optional[str]]] = []
        try:
            cycle_total = float(
                self.memory.get_system_kv("autonomous_cycle_total", "0") or 0
            )
            gauges.append(("autonomous_cycle_total", cycle_total, None))
        except Exception:
            pass

        try:
            from hwido_six_quotients import compute_current_quotients

            q = compute_current_quotients(self.memory)
            for key in ("iq", "eq", "aq", "cq", "mq", "fq"):
                gauges.append((f"six_q_{key}", float(getattr(q, key, 0.0)), None))
            gauges.append(("six_q_average", float(q.average()), None))
        except Exception:
            pass

        try:
            from hwido_local_embeddings import get_status

            status = get_status() or {}
            backend = (status.get("backend") or "unknown").strip()
            degraded = 1.0 if backend in ("hashing", "(none)", "", "unknown") else 0.0
            gauges.append(
                (
                    "embedding_degraded",
                    degraded,
                    json.dumps({"backend": backend or "unknown"}, ensure_ascii=False),
                )
            )
        except Exception:
            pass

        return gauges

    def flush_to_db(self) -> int:
        """Persist current rolling metrics to SQLite and hot system_kv."""
        if not observability_enabled():
            return 0

        with self._lock:
            latencies = [lat for _, lat, _ in self._latency_buffer]
            engines = {
                engine: {"success": counts["success"], "fail": counts["fail"]}
                for engine, counts in self._engine_calls.items()
            }

        now = time.time()
        pct = self._compute_percentiles(sorted(latencies))
        extra_gauges = self._extra_gauges()
        flushed = 0

        try:
            with self._connect() as conn:
                for key, value in pct.items():
                    if key == "samples":
                        metric_value = float(value)
                    elif isinstance(value, (int, float)):
                        metric_value = float(value)
                    else:
                        continue
                    conn.execute(
                        "INSERT INTO metrics_timeseries "
                        "(metric_name, metric_value, metric_tags, ts) VALUES (?,?,?,?)",
                        (f"latency_{key}", metric_value, None, now),
                    )
                    flushed += 1

                for engine, counts in engines.items():
                    total = counts["success"] + counts["fail"]
                    if total <= 0:
                        continue
                    tags = json.dumps({"engine": engine}, ensure_ascii=False)
                    conn.execute(
                        "INSERT INTO metrics_timeseries "
                        "(metric_name, metric_value, metric_tags, ts) VALUES (?,?,?,?)",
                        ("engine_success_rate", counts["success"] / max(1, total), tags, now),
                    )
                    conn.execute(
                        "INSERT INTO metrics_timeseries "
                        "(metric_name, metric_value, metric_tags, ts) VALUES (?,?,?,?)",
                        ("engine_total_calls", float(total), tags, now),
                    )
                    flushed += 2

                for metric_name, metric_value, metric_tags in extra_gauges:
                    conn.execute(
                        "INSERT INTO metrics_timeseries "
                        "(metric_name, metric_value, metric_tags, ts) VALUES (?,?,?,?)",
                        (metric_name, float(metric_value), metric_tags, now),
                    )
                    flushed += 1

                conn.commit()
        except Exception as exc:
            logger.debug("[Observability] flush: %s", exc)
            return flushed

        try:
            if pct:
                self.memory.set_system_kv(
                    "hwido_metrics_latency_p95", f"{pct.get('p95', 0.0):.2f}"
                )
                self.memory.set_system_kv(
                    "hwido_metrics_latency_p50", f"{pct.get('p50', 0.0):.2f}"
                )
                self.memory.set_system_kv(
                    "hwido_metrics_latency_samples",
                    str(int(pct.get("samples", 0.0))),
                )
        except Exception:
            pass
        return flushed

    def start_flush_loop(self) -> None:
        if self._alive or not observability_enabled():
            return
        self._alive = True
        self._flush_thread = threading.Thread(
            target=self._flush_loop, daemon=True, name="MetricsFlush"
        )
        self._flush_thread.start()
        logger.info("[Observability] 메트릭 플러시 루프 가동")

    def stop_flush_loop(self) -> None:
        self._alive = False

    def _flush_loop(self) -> None:
        while self._alive:
            time.sleep(self._flush_interval)
            try:
                self.flush_to_db()
            except Exception as exc:
                logger.debug("[Observability] flush_loop: %s", exc)

    def get_metrics_report(self) -> str:
        pct = self.get_latency_percentiles()
        engines = self.get_engine_stats()
        lines = ["📊 [HWIDO 운영 메트릭]", ""]

        if pct:
            lines.append(f"  응답 지연 (최근 {int(pct.get('samples', 0))}건):")
            lines.append(f"    · p50: {pct.get('p50', 0.0):.2f}s")
            lines.append(f"    · p95: {pct.get('p95', 0.0):.2f}s")
            lines.append(f"    · p99: {pct.get('p99', 0.0):.2f}s")
            lines.append(f"    · 평균: {pct.get('mean', 0.0):.2f}s")
        else:
            lines.append("  지연 데이터 없음 (아직 응답 미수집)")

        lines.append("")
        lines.append("  엔진별 호출 통계:")
        if engines:
            for engine, stats in sorted(
                engines.items(), key=lambda item: -item[1]["total"]
            ):
                rate = stats["success_rate"] * 100.0
                lines.append(
                    f"    · {engine[:25]:25s} {int(stats['total']):5d}회 "
                    f"성공률 {rate:5.1f}%"
                )
        else:
            lines.append("    (아직 데이터 없음)")

        return "\n".join(lines)


_COLLECTOR: Optional[MetricsCollector] = None


def get_collector(memory_mgr: Any = None) -> Optional[MetricsCollector]:
    global _COLLECTOR
    if memory_mgr is not None and _COLLECTOR is None:
        _COLLECTOR = MetricsCollector(memory_mgr)
    return _COLLECTOR
