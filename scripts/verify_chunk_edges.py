"""Master verification: chunk_edges count and PDF system_kv (no sqlite3 CLI)."""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "hwido_agi_memory.db"
KV_KEYS = ("pdf_dedup_total", "pdf_edge_total", "pdf_chunk_edges_migrated")


def verify(db_path: Path) -> int:
    if not db_path.is_file():
        print(f"DB not found: {db_path}", file=sys.stderr)
        return 1
    conn = sqlite3.connect(str(db_path))
    try:
        try:
            n = int(conn.execute("SELECT COUNT(*) FROM chunk_edges").fetchone()[0] or 0)
        except sqlite3.OperationalError as e:
            print(f"chunk_edges: (table missing or error: {e})", file=sys.stderr)
            return 2
        print(f"db: {db_path}")
        print(f"chunk_edges: {n}")
        for key in KV_KEYS:
            row = conn.execute("SELECT v FROM system_kv WHERE k=?", (key,)).fetchone()
            print(f"{key}: {row[0] if row else None}")
    finally:
        conn.close()
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Verify chunk_edges and PDF system_kv")
    p.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB,
        help=f"SQLite path (default: {DEFAULT_DB.name} in project root)",
    )
    args = p.parse_args()
    return verify(args.db.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
