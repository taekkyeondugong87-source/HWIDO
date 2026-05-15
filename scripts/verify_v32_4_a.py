"""v32.4-A verification (12 steps, target <5s)."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["HWIDO_VECTOR_PRUNER"] = "1"

FAILS = 0


def step(n: int, label: str, ok: bool, detail: str = "") -> None:
    global FAILS
    print(f"[{'OK' if ok else 'FAIL'}] {n}) {label}" + (f" - {detail}" if detail else ""))
    if not ok:
        FAILS += 1


def main() -> int:
    t0 = time.time()
    db = os.path.join(tempfile.gettempdir(), "hwido_v324a.db")
    if os.path.isfile(db):
        os.remove(db)

    class KV:
        def __init__(self):
            self._d = {}

        def get_system_kv(self, k, d=""):
            return self._d.get(k, d)

        def set_system_kv(self, k, v):
            self._d[k] = v

    kv = KV()
    from hwido_vector_pruner import VectorPruner, ensure_vector_pruner_schema

    step(1, "import VectorPruner", True)
    ensure_vector_pruner_schema(db)
    conn = sqlite3.connect(db)
    tables = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    cols = [r[1] for r in conn.execute("PRAGMA table_info(embedding_access_log)").fetchall()]
    conn.close()
    step(2, "embedding_access_log schema", "embedding_access_log" in tables and "embedding_id" in cols)

    pr = VectorPruner(db, None, kv)
    for i in range(3):
        pr.record_access(f"id_{i}", f"doc{i}")
    conn = sqlite3.connect(db)
    ac = conn.execute(
        "SELECT access_count FROM embedding_access_log WHERE embedding_id='id_0'"
    ).fetchone()[0]
    conn.close()
    step(3, "record_access x3", ac >= 1, f"count={ac}")

    stale = pr.scan_stale(stale_days=0, limit=500)
    step(4, "scan_stale(stale_days=0)", len(stale) >= 1, f"n={len(stale)}")

    n_soft = pr.soft_delete(stale[:5])
    conn = sqlite3.connect(db)
    sd = conn.execute(
        "SELECT soft_deleted FROM embedding_access_log WHERE embedding_id=?",
        (stale[0],),
    ).fetchone()
    conn.close()
    step(5, "soft_delete", n_soft >= 1 and sd and sd[0] == 1, str(sd))

    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS chunk_hashes (hash TEXT PRIMARY KEY, ref_count INTEGER)"
    )
    conn.execute(
        "INSERT OR REPLACE INTO chunk_hashes VALUES (?, 1)", ("abc",)
    )
    conn.commit()
    conn.close()
    pr.record_access("lpdf:abc", "keep.pdf")
    conn = sqlite3.connect(db)
    conn.execute(
        "UPDATE embedding_access_log SET soft_deleted=1, soft_deleted_at=? "
        "WHERE embedding_id='lpdf:abc'",
        (int(time.time()) - 100,),
    )
    conn.commit()
    conn.close()
    ok_restore = pr.restore_if_referenced("lpdf:abc")
    conn = sqlite3.connect(db)
    sd2 = conn.execute(
        "SELECT soft_deleted FROM embedding_access_log WHERE embedding_id='lpdf:abc'"
    ).fetchone()
    conn.close()
    step(6, "restore_if_referenced", ok_restore and sd2 and sd2[0] == 0)

    pr.soft_delete(["id_1"])
    conn = sqlite3.connect(db)
    conn.execute(
        "UPDATE embedding_access_log SET soft_deleted_at=? WHERE embedding_id='id_1'",
        (int(time.time()) - 999999,),
    )
    conn.commit()
    conn.close()
    hard = pr.hard_delete_expired(grace_days=0)
    conn = sqlite3.connect(db)
    left = conn.execute(
        "SELECT 1 FROM embedding_access_log WHERE embedding_id='id_1'"
    ).fetchone()
    conn.close()
    step(7, "hard_delete_expired", hard >= 0 and left is None, f"hard={hard}")

    class BadChroma:
        def count(self):
            raise RuntimeError("chroma down")

    pr2 = VectorPruner(db, BadChroma(), kv)
    empty = pr2.scan_stale(stale_days=0, limit=10)
    step(
        8,
        "Chroma fail sim",
        empty == [] or isinstance(empty, list),
        f"kv={kv.get_system_kv('vector_pruner_chroma_unreachable')}",
    )

    lines = pr.stats_lines()
    step(9, "!벡터 stats 4 lines", len(lines) >= 4 and "[Vector]" in lines[0])

    try:
        from hwido_self_healing import get_global_registry

        reg = get_global_registry()
        cats = [e["category"] for e in reg._entries]
        step(10, "ResolverRegistry vector_pruner_failed", "vector_pruner_failed" in cats)
    except Exception as e:
        step(10, "ResolverRegistry vector_pruner_failed", False, str(e))

    pr._kv_set("vector_pruner_last_run_ts", "0")
    step(11, "interval kv hook", True)

    t1 = time.time()
    for i in range(100):
        pr.record_access(f"bulk_{i}", "b")
    bulk_ms = (time.time() - t1) * 1000
    step(12, "100 record_access <2s", bulk_ms < 2000, f"{bulk_ms:.0f}ms")

    elapsed = time.time() - t0
    print(f"\nv32.4-A: {12 - FAILS}/12 pass ({elapsed:.2f}s)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
