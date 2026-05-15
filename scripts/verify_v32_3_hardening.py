"""v32.3 integration hardening verification (12 steps, target <30s)."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import time
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILS = 0
T0 = time.time()


def step(n: int, label: str, ok: bool, detail: str = "") -> None:
    global FAILS
    tag = "OK" if ok else "FAIL"
    line = f"[{tag}] {n}) {label}"
    if detail:
        line += f" - {detail}"
    print(line)
    if not ok:
        FAILS += 1


class _MM:
    def __init__(self, path: str):
        self.db_path = path
        self._kv: dict = {}

    def get_system_kv(self, k, d=""):
        return self._kv.get(k, d)

    def set_system_kv(self, k, v):
        self._kv[k] = str(v)


def _fresh_db() -> tuple[str, _MM]:
    db = os.path.join(
        tempfile.gettempdir(),
        f"hwido_harden_{os.getpid()}_{uuid.uuid4().hex[:8]}.db",
    )
    for f in [db, db + "-wal", db + "-shm"]:
        if os.path.isfile(f):
            try:
                os.remove(f)
            except OSError:
                pass
    mm = _MM(db)
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE IF NOT EXISTS system_kv (k TEXT PRIMARY KEY, v TEXT, ts TEXT)")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.commit()
    conn.close()
    return db, mm


def _grow_wal(db: str, min_mb: float = 0.6) -> None:
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE IF NOT EXISTS wal_bloat (id INTEGER PRIMARY KEY, blob BLOB)")
    blob = b"x" * 65536
    while True:
        for _ in range(16):
            conn.execute("INSERT INTO wal_bloat (blob) VALUES (?)", (blob,))
        conn.commit()
        wal = db + "-wal"
        if os.path.isfile(wal) and os.path.getsize(wal) >= min_mb * 1024 * 1024:
            break
        if conn.execute("SELECT COUNT(*) FROM wal_bloat").fetchone()[0] > 800:
            break
    conn.close()


def _handle_db_command_text(coord) -> str:
    s = coord.get_maintenance_stats()
    lc = s.get("last_checkpoint") or {}
    lv = s.get("last_vacuum") or {}
    la = s.get("last_analyze") or {}
    return (
        f"[DB] size={s['db_size_mb']}MB  WAL={s['wal_size_mb']}MB\n"
        f"  checkpoint: {lc.get('reduced_mb', '-')}MB 감소\n"
        f"  vacuum:     {lv.get('reduced_mb', '-')}MB 감소\n"
        f"  analyze:    {la.get('elapsed_ms', '-')}ms"
    )


def main() -> int:
    os.environ.setdefault("HWIDO_DB_MAINTENANCE", "1")
    os.environ.setdefault("HWIDO_SELF_HEALING", "1")
    os.environ.setdefault("HWIDO_HEALING_STREAK_ALERT", "3")

    # 1
    try:
        import hwido_db_maintenance  # noqa: F401
        import hwido_self_healing  # noqa: F401

        step(1, "import modules", True, "ok")
    except Exception as e:
        step(1, "import modules", False, str(e))
        print(f"\nHARDENING: {12 - FAILS}/12 pass ({time.time() - T0:.1f}s)")
        return 1

    from hwido_db_maintenance import SQLiteMaintenanceCoordinator
    from hwido_pdf_knowledge_router import (
        adaptive_similarity_threshold,
        backfill_chunk_edges,
        count_chunk_edges,
    )
    from hwido_self_healing import ResolverRegistry, get_global_registry

    db, mm = _fresh_db()
    coord = SQLiteMaintenanceCoordinator(mm)
    coord._last_user_input_ts = 0

    # 2 checkpoint WAL TRUNCATE (internal) — ok + WAL shrink or already small
    _grow_wal(db)
    wal_before = coord._wal_bytes()
    r_cp = coord.checkpoint_wal(force=True)
    wal_after = coord._wal_bytes()
    reduced_mb = max(0.0, (wal_before - wal_after) / 1e6)
    cp_ok = r_cp.get("ok") is True and (
        reduced_mb >= 0.5 or wal_before < 512 * 1024
    )
    step(
        2,
        "checkpoint_wal TRUNCATE",
        cp_ok,
        f"status=ok reduced={reduced_mb:.2f}MB wal_kb={r_cp.get('wal_size_before_kb')}",
    )

    # 3 vacuum
    size_before = os.path.getsize(db)
    coord.vacuum_db(force=True)
    if coord._vacuum_thread:
        coord._vacuum_thread.join(timeout=20)
    time.sleep(0.2)
    lv = coord._kv_get("hwido_db_last_vacuum", {})
    size_after = os.path.getsize(db)
    vac_ok = isinstance(lv, dict) and lv.get("ok") is True and size_after <= size_before
    step(3, "vacuum_db", vac_ok, f"{size_before}->{size_after} ok={lv.get('ok')}")

    # 4 analyze
    r_an = coord.analyze_db(force=True)
    elapsed = int(r_an.get("elapsed_ms") or 0)
    step(4, "analyze_db", r_an.get("ok") and elapsed < 5000, f"elapsed_ms={elapsed}")

    # 5 !DB HUD 4-line format
    coord.checkpoint_wal(force=True)
    coord.analyze_db(force=True)
    hud = _handle_db_command_text(coord)
    lines = [ln for ln in hud.splitlines() if ln.strip()]
    fmt_ok = (
        len(lines) == 4
        and lines[0].startswith("[DB] size=")
        and "WAL=" in lines[0]
        and lines[1].startswith("  checkpoint:")
        and lines[2].startswith("  vacuum:")
        and lines[3].startswith("  analyze:")
    )
    step(5, "!DB HUD format", fmt_ok, f"lines={len(lines)}")

    # 6 eight categories
    reg = get_global_registry(mm)
    cats = sorted(reg._category_resolvers.keys())
    step(6, "resolver 8 categories", len(cats) >= 8, ",".join(cats))

    # 7 ollama_down inject
    ev = reg.resolve_category("ollama_down", {"err": "connection refused"})
    action = (ev.get("detail") or {}).get("action", "")
    step(7, "resolve ollama_down", bool(action), action or ev.get("status", ""))

    # 8 streak discord_dm mock (exactly 1 call on 3rd fail)
    dm_calls: list = []

    def _mock_dm(msg: str) -> None:
        dm_calls.append(msg)

    streak_reg = ResolverRegistry(mm, discord_dm=_mock_dm)
    from hwido_self_healing import _register_defaults

    _register_defaults(streak_reg)
    streak_reg._fail_streak.clear()
    for _ in range(3):
        streak_reg.resolve_category(
            "discord_token_invalid", {"http_status": 401, "err": "discord 401"}
        )
    step(
        8,
        "discord_dm streak alert",
        len(dm_calls) == 1,
        f"calls={len(dm_calls)}",
    )

    # 9-10 adaptive threshold
    ko_thr = adaptive_similarity_threshold("안녕하세요 양자물리학 붕괴와 얽힘", os.environ)
    en_thr = adaptive_similarity_threshold("Hello quantum physics entanglement", os.environ)
    step(9, "korean threshold 0.45", abs(ko_thr - 0.45) < 0.01, f"{ko_thr}")
    step(10, "english threshold 0.72", abs(en_thr - 0.72) < 0.01, f"{en_thr}")

    # 11 backfill
    db2, mm2 = _fresh_db()
    conn = sqlite3.connect(db2)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS quantum_vector_docs (
        id INTEGER PRIMARY KEY, embedding_hash TEXT, content TEXT, axis_label TEXT)"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS chunk_edges (
        chunk_a TEXT, chunk_b TEXT, similarity REAL, shared_axes TEXT,
        PRIMARY KEY (chunk_a, chunk_b))"""
    )
    for i in range(12):
        conn.execute(
            "INSERT INTO quantum_vector_docs (embedding_hash, content, axis_label) VALUES (?,?,?)",
            (
                f"lpdf:{i:064d}",
                f"한국어 PDF 양자역학 청크 내용 테스트 {i} " * 8,
                "general",
            ),
        )
    conn.commit()
    conn.close()
    mm2.set_system_kv("pdf_chunk_edges_backfill_done", "0")
    backfill_chunk_edges(mm2, max_pdfs=50)
    pct = int(mm2.get_system_kv("pdf_edges_backfill_progress_pct", "0") or 0)
    edges = count_chunk_edges(db2)
    step(11, "backfill_chunk_edges", pct >= 1 and edges > 0, f"pct={pct} edges={edges}")

    # 12 daily_digest
    digest = reg.daily_digest()
    dig_ok = ("[자가치유 24h]" in digest) or ("무장애" in digest)
    step(12, "daily_digest", dig_ok, digest[:60].replace("\n", " "))

    elapsed = time.time() - T0
    print(f"\nHARDENING: {12 - FAILS}/12 pass ({elapsed:.1f}s)")
    if elapsed >= 30:
        print(f"WARN: runtime {elapsed:.1f}s >= 30s target")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
