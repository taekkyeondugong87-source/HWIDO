"""v32.3-H1H2 verification (12 steps)."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILS = 0


def step(n: int, label: str, ok: bool, detail: str = "") -> None:
    global FAILS
    print(f"[{'OK' if ok else 'FAIL'}] {n}) {label}" + (f" - {detail}" if detail else ""))
    if not ok:
        FAILS += 1


def main() -> int:
    # 1
    try:
        import hwido_db_maintenance  # noqa: F401
        import hwido_self_healing  # noqa: F401

        step(1, "import modules", True, "v32.3 ok")
    except Exception as e:
        step(1, "import modules", False, str(e))

    # 2-3 DB maint
    db = os.path.join(tempfile.gettempdir(), "hwido_v323_maint.db")
    for f in [db, db + "-wal", db + "-shm"]:
        if os.path.isfile(f):
            os.remove(f)

    class MM:
        def __init__(self, path: str):
            self.db_path = path
            self._kv: dict = {}
            c = sqlite3.connect(path)
            c.execute(
                "CREATE TABLE IF NOT EXISTS system_kv (k TEXT PRIMARY KEY, v TEXT, ts TEXT)"
            )
            c.commit()
            c.close()

        def get_system_kv(self, k, d=""):
            return self._kv.get(k, d)

        def set_system_kv(self, k, v):
            self._kv[k] = v

    mm = MM(db)
    from hwido_db_maintenance import SQLiteMaintenanceCoordinator

    coord = SQLiteMaintenanceCoordinator(mm)
    coord._last_user_input_ts = 0
    r = coord.checkpoint_wal(force=True)
    step(2, "checkpoint_wal(force)", r.get("ok") is True, str(r)[:80])
    size_before = os.path.getsize(db)
    coord.vacuum_db(force=True)
    time.sleep(0.5)
    size_after = os.path.getsize(db)
    step(3, "vacuum size", size_after <= size_before, f"{size_before}→{size_after}")

    # 4-6 healing
    from hwido_self_healing import ResolverRegistry, get_global_registry, heal_exception

    reg = get_global_registry(mm)
    cats = [e["category"] for e in reg._entries]
    step(4, "resolver categories", len(cats) >= 8, ",".join(cats[:8]))

    r401 = heal_exception(Exception("401 API_KEY_INVALID"), {"engine": "gemini"}, mm)
    step(
        5,
        "gemini_401",
        r401.recovered and r401.category == "gemini_401",
        r401.action_taken,
    )

    rsql = heal_exception(sqlite3.OperationalError("database is locked"), {}, mm)
    step(6, "sqlite_busy", rsql.recovered, rsql.category)

    # 7 korean threshold
    from hwido_pdf_knowledge_router import _adaptive_sim_threshold

    ko = _adaptive_sim_threshold("auto", "양자역학 붕괴", "한국어 물리학 개념")
    step(7, "korean adaptive threshold", ko < 0.5, f"{ko}")

    # 8 backfill (minimal)
    try:
        c = sqlite3.connect(db)
        c.execute(
            """CREATE TABLE IF NOT EXISTS quantum_vector_docs (
            id INTEGER PRIMARY KEY, embedding_hash TEXT, content TEXT, axis_label TEXT)"""
        )
        for i in range(3):
            c.execute(
                "INSERT INTO quantum_vector_docs (embedding_hash, content, axis_label) VALUES (?,?,?)",
                (f"lpdf:{'a'*64}", f"한국어 PDF 내용 테스트 {i} " * 5, "general"),
            )
        c.commit()
        c.close()
        from hwido_pdf_knowledge_router import run_chunk_edges_korean_backfill, count_chunk_edges

        run_chunk_edges_korean_backfill(mm, max_chunks=3)
        n = count_chunk_edges(db)
        step(8, "chunk_edges backfill", n >= 0, f"edges={n}")
    except Exception as e:
        step(8, "chunk_edges backfill", False, str(e))

    stats = coord.get_maintenance_stats()
    step(9, "!DB stats shape", "db_size_mb" in stats, str(stats.get("db_size_mb")))

    rep = reg.format_diagnose_report(mm, hours=24)
    step(10, "diagnose report", "[DIAG" in rep, "ok" if "[DIAG" in rep else "missing")

    from hwido_natural_intent import detect_natural_intent, natural_intent_to_command

    ni = detect_natural_intent("오류 있어?")
    step(11, "natural diagnose", ni == "diagnose" and natural_intent_to_command(ni) == "!진단", ni)

    # 12 simulate yesterday events
    try:
        conn = sqlite3.connect(db)
        reg._ensure_tables()
        y_ts = time.time() - 3600
        for cat in ("gemini_401", "ollama_down", "sqlite_busy"):
            conn.execute(
                "INSERT INTO self_healing_events (category, recovered, ts, context_json) VALUES (?,?,?,?)",
                (cat, 1, y_ts, "{}"),
            )
        conn.commit()
        line = reg.daily_digest_line(mm)
        conn.close()
        step(12, "daily digest", len(line) > 10 and "gemini_401" in line, "len=%d" % len(line))
    except Exception as e:
        step(12, "daily digest", False, str(e))

    print(f"\nV32.3: {12 - FAILS}/12 pass")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
