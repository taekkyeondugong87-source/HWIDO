"""v32.5 path_key 일괄 이관 — HWIDO 종료 후 실행 권장."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

import sqlite3

from hwido_kernel import DB_PATH
from hwido_local_pdf_corpus import (
    _list_active_pdfs,
    _migrate_legacy_pk_for_pdfs,
    _resync_ingest_meta_for_pdfs,
    resolve_pdf_dir,
)


def main() -> int:
    pdfs = _list_active_pdfs()
    print(f"PDF {len(pdfs)}권 @ {resolve_pdf_dir()}")
    conn = sqlite3.connect(DB_PATH, timeout=120)
    conn.execute("PRAGMA busy_timeout=180000")
    before = conn.execute(
        "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'local_pdf|%'"
    ).fetchone()[0]
    moved = _migrate_legacy_pk_for_pdfs(conn, pdfs)
    synced = _resync_ingest_meta_for_pdfs(conn, pdfs)
    after = conn.execute(
        "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'local_pdf|%'"
    ).fetchone()[0]
    conn.close()
    print(f"이관 행: {moved}, 메타 보정: {synced}")
    print(f"local_pdf 청크: {before} → {after} (동일해야 함)")
    if after < before:
        print("[FAIL] 청크 수 감소 — 중단")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
