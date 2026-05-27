"""PDF 삭제·완료 상태 진단."""
from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from hwido_local_pdf_corpus import (
    _count_db_chunks,
    _delete_after_ingest_enabled,
    _list_active_pdfs,
    _path_key,
    resolve_pdf_dir,
)

db = ROOT / "hwido_agi_memory.db"
d = resolve_pdf_dir()
pdfs = _list_active_pdfs()
print("dir:", d)
print("DELETE_AFTER:", _delete_after_ingest_enabled())
print("active pdfs:", len(pdfs))
conn = sqlite3.connect(db, timeout=15)
for p in pdfs[:20]:
    pk = _path_key(str(p.resolve()))
    row = conn.execute(
        """SELECT chunk_count, expected_chunks, next_chunk_index, mtime, size_bytes
           FROM local_corpus_ingest WHERE path_key=?""",
        (pk,),
    ).fetchone()
    cdb = _count_db_chunks(conn, pk)
    exp = row[2] if row else None
    nxt = row[3] if row else None
    if row:
        exp_i = int(row[1]) if row[1] is not None else -1
        nxt_i = int(row[2]) if row[2] is not None else 0
        done = exp_i > 0 and (nxt_i >= exp_i or cdb >= exp_i)
        print(
            f"  {p.name[:50]:50} cdb={cdb:4} exp={exp_i:4} nxt={nxt_i:4} done={done}"
        )
    else:
        print(f"  {p.name[:50]:50} cdb={cdb:4} NO_META")
conn.close()
