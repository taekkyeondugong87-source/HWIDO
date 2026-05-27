"""PDF 학습·반복·삭제 정책 스냅샷."""
from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from hwido_kernel import DB_PATH
from hwido_local_pdf_corpus import (
    _count_db_chunks,
    _delete_after_ingest_enabled,
    _list_active_pdfs,
    _path_key,
    resolve_pdf_dir,
)

d = resolve_pdf_dir()
del_on = _delete_after_ingest_enabled()
max_files = os.getenv("HWIDO_LOCAL_PDF_MAX_FILES_PER_CYCLE", "2")
max_chunks = os.getenv("HWIDO_LOCAL_PDF_MAX_CHUNKS_PER_RUN", "48")

print("=== 정책 ===")
print(f"HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST: {os.getenv('HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST', '(미설정→기본1)')}")
print(f"실제 삭제/격리 활성: {del_on}")
print(f"주기당 파일/청크 상한: {max_files} / {max_chunks}")

for sub in ("_done", "_unusable"):
    p = d / sub
    pdfs = list(p.glob("*.pdf")) if p.is_dir() else []
    print(f"{sub}/: {len(pdfs)}개")

active = _list_active_pdfs()
print(f"\n활성 PDF(폴더): {len(active)}개")

active_names = {p.name for p in active}
conn = sqlite3.connect(DB_PATH)
rows = conn.execute(
    """SELECT file_name, expected_chunks, next_chunk_index, chunk_count
       FROM local_corpus_ingest ORDER BY file_name"""
).fetchall()

done_meta = []
in_progress = []
unusable = []
for fn, exp, nxt, cc in rows:
    exp_i = int(exp) if exp is not None else -1
    nxt_i = int(nxt) if nxt is not None else 0
    on_disk = fn in active_names
    path = d / fn
    pk = _path_key(str(path.resolve())) if path.is_file() else ""
    cdb = _count_db_chunks(conn, pk) if pk else 0
    if exp_i == 0:
        unusable.append((fn, on_disk))
    elif exp_i > 0 and nxt_i >= exp_i and cdb >= exp_i:
        done_meta.append((fn, on_disk, cdb, exp_i, nxt_i))
    elif exp_i > 0:
        in_progress.append((fn, on_disk, nxt_i, exp_i, cdb))

conn.close()

print(f"\n=== DB 메타: 학습완료(next>=expected, db>=expected) === {len(done_meta)}")
still_on_disk = [x for x in done_meta if x[1]]
print(f"  완료인데 폴더에 남음: {len(still_on_disk)} (DELETE=0 이면 정상)")

print(f"\n=== DB 메타: 진행중 === {len(in_progress)}")
for fn, on_disk, nxt, exp, cdb in sorted(in_progress, key=lambda x: (x[4] / max(x[3], 1)))[:12]:
    pct = 100.0 * cdb / exp if exp > 0 else 0
    flag = " ← 반복추출 대상" if on_disk and cdb < exp and nxt < exp else ""
    print(f"  {fn}: db={cdb}/{exp} next={nxt} ({pct:.0f}%){flag}")

print(f"\n=== 추출불가(exp=0) === {len(unusable)}")
for fn, on_disk in unusable[:6]:
    print(f"  {fn} (폴더={'있음' if on_disk else '없음'})")
