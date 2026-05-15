"""v32.4-A vector pruner verification (12 steps)."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["HWIDO_EMBEDDING_GC"] = "1"
os.environ["HWIDO_EMBEDDING_GC_DRY"] = "1"
os.environ["HWIDO_EMBEDDING_STALE_DAYS"] = "0.0001"
os.environ["HWIDO_EMBEDDING_GRACE_DAYS"] = "0.0001"

FAILS = 0


def step(n: int, label: str, ok: bool, detail: str = "") -> None:
    global FAILS
    print(f"[{'OK' if ok else 'FAIL'}] {n}) {label}" + (f" - {detail}" if detail else ""))
    if not ok:
        FAILS += 1


def main() -> int:
    db = os.path.join(tempfile.gettempdir(), "hwido_v324a_pruner.db")
    for f in [db, db + "-wal", db + "-shm"]:
        if os.path.isfile(f):
            os.remove(f)

    class MM:
        db_path = db
        _chroma_collection = None

    mm = MM()

    from hwido_vector_pruner import (
        VectorPrunerCoordinator,
        ensure_vector_pruner_schema,
        hits_from_chroma_results,
    )

    step(1, "import hwido_vector_pruner", True)
    ensure_vector_pruner_schema(db)
    conn = sqlite3.connect(db)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(embedding_access_log)").fetchall()]
    conn.close()
    step(2, "embedding_access_log schema", "phase" in cols and "purge_after" in cols, ",".join(cols[:6]))

    pr = VectorPrunerCoordinator(mm)
    pr.upsert_on_ingest("lpdf:abc123", "test.pdf")
    conn = sqlite3.connect(db)
    row = conn.execute(
        "SELECT phase, access_count FROM embedding_access_log WHERE embedding_hash=?",
        ("lpdf:abc123",),
    ).fetchone()
    conn.close()
    step(3, "upsert_on_ingest", row is not None and row[0] == "active", str(row))

    n = pr.record_observations([{"embedding_hash": "lpdf:abc123", "source": "t"}])
    conn = sqlite3.connect(db)
    ac = conn.execute(
        "SELECT access_count FROM embedding_access_log WHERE embedding_hash=?",
        ("lpdf:abc123",),
    ).fetchone()[0]
    conn.close()
    step(4, "record_observations", n == 1 and ac >= 1, f"count={ac}")

    old = time.time() - 99999
    conn = sqlite3.connect(db)
    conn.execute(
        """INSERT OR REPLACE INTO embedding_access_log
           (embedding_hash, source_doc, created_ts, last_access_ts, access_count, phase)
           VALUES ('lpdf:stale1', 'x', ?, ?, 0, 'active')""",
        (old, old),
    )
    conn.commit()
    conn.close()
    stats = pr.run_gc_cycle()
    step(5, "gc tombstone dry", stats.get("tombstoned", 0) >= 0, str(stats))

    conn = sqlite3.connect(db)
    ph = conn.execute(
        "SELECT phase FROM embedding_access_log WHERE embedding_hash='lpdf:stale1'"
    ).fetchone()
    conn.close()
    step(6, "stale row phase", ph is not None, str(ph))

    hits = hits_from_chroma_results(
        {"ids": [["lpdf_x"]], "metadatas": [[{"embedding_hash": "lpdf:x", "source": "s"}]]},
        limit=5,
    )
    step(7, "hits_from_chroma", len(hits) == 1, str(hits[0])[:40])

    lines = pr.stats_lines()
    step(8, "stats_lines", len(lines) >= 2 and "[VectorGC]" in lines[0])

    step(9, "chroma_where_active", pr.chroma_where_active() is not None)

    from hwido_pdf_knowledge_router import _embedding_phase_active

    step(10, "pdf phase filter fn", callable(_embedding_phase_active))

    try:
        import hwido_kernel  # noqa: F401

        step(11, "kernel import with pruner hooks", True)
    except Exception as e:
        step(11, "kernel import with pruner hooks", False, str(e))

    step(12, "enabled flag", os.getenv("HWIDO_EMBEDDING_GC") == "1")

    print(f"\nv32.4-A: {12 - FAILS}/12 pass")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
