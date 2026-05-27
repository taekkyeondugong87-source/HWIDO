"""PDF 진행률 요약 출력."""
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
db = ROOT / "hwido_agi_memory.db"
conn = sqlite3.connect(str(db))
rows = conn.execute(
    """SELECT file_name, expected_chunks, next_chunk_index, chunk_count
       FROM local_corpus_ingest ORDER BY
         1.0 * chunk_count / NULLIF(expected_chunks, 0) DESC"""
).fetchall()
n_pdf = conn.execute(
    "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'local_pdf|%'"
).fetchone()[0]
conn.close()
total_exp = sum(r[1] or 0 for r in rows)
total_db = sum(r[3] or 0 for r in rows)
done = sum(1 for r in rows if (r[2] or 0) >= (r[1] or 0) and (r[1] or 0) > 0)
print(f"folder: {ROOT / 'local_corpus' / 'pdf'}")
print(f"files: {len(rows)} | vdb_chunks: {n_pdf} | ingested: {total_db}/{total_exp} ({100*total_db/max(1,total_exp):.1f}%) | marked_done: {done}")
print("-" * 72)
for fn, exp, nxt, cnt in rows:
    pct = 100.0 * (cnt or 0) / max(1, exp or 1)
    status = "DONE" if nxt >= exp and exp > 0 else "WIP"
    print(f"{pct:5.1f}% [{status:4}] {cnt:4d}/{exp:4d}  {fn}")
