"""로컬 PDF 폴더 경로 연결 확인."""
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
from hwido_local_pdf_corpus import _list_active_pdfs, default_pdf_dir, resolve_pdf_dir

EXPLORER = Path(r"C:\Project HWIDO\local_corpus\pdf").resolve()
resolved = resolve_pdf_dir()
default = default_pdf_dir()
env_raw = (os.getenv("HWIDO_LOCAL_PDF_DIR") or "").strip() or "(미설정 → 프로젝트 기본)"
pdfs = _list_active_pdfs()

print("=== 로컬 PDF 경로 연결 ===")
print(f"탐색기 경로:     {EXPLORER}")
print(f"코드 기본값:     {default}")
print(f"실제 사용 경로:  {resolved}")
print(f"탐색기↔코드 일치: {resolved == EXPLORER}")
print(f"HWIDO_LOCAL_PDF_DIR: {env_raw}")
print(f"활성 PDF 수:     {len(pdfs)}")
if pdfs:
    print(f"샘플 파일:       {', '.join(p.name for p in pdfs[:4])}")

conn = sqlite3.connect(DB_PATH)
row = conn.execute(
    "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'local_pdf|%'"
).fetchone()
meta = conn.execute("SELECT COUNT(*) FROM local_corpus_ingest").fetchone()
sample = conn.execute(
    "SELECT file_name, abs_path FROM local_corpus_ingest LIMIT 3"
).fetchall()
conn.close()
print(f"DB local_pdf 청크: {row[0]}행")
print(f"ingest 메타:       {meta[0]}건")
for fn, ap in sample:
    on_disk = Path(ap).parent.resolve() == resolved if ap else False
    print(f"  · {fn} → 경로일치={on_disk}")
