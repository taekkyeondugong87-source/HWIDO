"""v32.11-P1 진단 — 어떤 dedup 메커니즘이 200청크를 막는지 확인."""
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from hwido_kernel import DB_PATH
from hwido_local_pdf_corpus import _chunk, _extract_text, _path_key, resolve_pdf_dir
from hwido_pdf_knowledge_router import chunk_content_hash, normalize_chunk_text


def main() -> int:
    pdf_dir = resolve_pdf_dir()
    target = pdf_dir / "IIT.pdf"
    if not target.is_file():
        print(f"[ERR] {target} 없음")
        return 1
    pk = _path_key(str(target.resolve()))
    print(f"[TARGET] {target.name} pk={pk}")
    text = _extract_text(target)
    print(f"  추출 chars={len(text or '')}")
    if not text.strip():
        return 2
    chunks = _chunk(text)
    print(f"  청크 수={len(chunks)}")
    if not chunks:
        return 3
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.execute("PRAGMA busy_timeout=120000")
    # 1) chunk_hashes 매칭 점검
    hit_by_chunk_hashes = 0
    sample_hashes = []
    for i, c in enumerate(chunks[:30]):
        h = chunk_content_hash(c)
        sample_hashes.append((i, h, c[:60]))
        row = conn.execute(
            "SELECT first_pdf, ref_count FROM chunk_hashes WHERE hash=?", (h,)
        ).fetchone()
        if row:
            hit_by_chunk_hashes += 1
            if i < 3:
                print(f"  [chunk_hashes HIT] i={i} h={h[:10]}.. first_pdf={row[0][:80]}")
    print(f"  → chunk_hashes 직접 매칭(상위 30): {hit_by_chunk_hashes}/30")
    # 2) quantum_vector_docs content prefix 매칭 (embedding_hash dedup)
    hit_by_qvd = 0
    for i, c in enumerate(chunks[:30]):
        # 커널의 dedup: hash_val = f"h{abs(hash(content[:200]))}"
        hv = f"h{abs(hash(c[:200]))}"
        row = conn.execute(
            "SELECT source FROM quantum_vector_docs WHERE embedding_hash=? LIMIT 1", (hv,)
        ).fetchone()
        if row:
            hit_by_qvd += 1
            if i < 3:
                print(f"  [qvd HIT] i={i} hv={hv[:10]}.. source={row[0][:80]}")
    print(f"  → quantum_vector_docs embedding_hash 매칭(상위 30): {hit_by_qvd}/30")
    # 3) 정규화된 콘텐츠로 LIKE 검색 (다른 PDF의 content에 포함됐는지)
    sample_norm = normalize_chunk_text(chunks[0])[:120]
    print(f"  샘플 청크 정규화: {sample_norm[:80]}...")
    row = conn.execute(
        "SELECT source FROM quantum_vector_docs WHERE content LIKE ? LIMIT 3",
        (f"%{sample_norm[:50]}%",),
    ).fetchall()
    print(f"  → content LIKE 매칭: {len(row)}건")
    for r in row[:3]:
        print(f"     source={r[0][:90]}")
    # 4) chunk_hashes 의 first_pdf 분포 점검
    rows = conn.execute(
        "SELECT first_pdf FROM chunk_hashes WHERE first_pdf LIKE ? LIMIT 5",
        (f"%{pk[:8]}%",),
    ).fetchall()
    print(f"  → chunk_hashes WHERE first_pdf LIKE '%{pk[:8]}%': {len(rows)}건")
    for r in rows:
        print(f"     {r[0]}")
    # 5) chunk_hashes 전체 행 수
    total_rows = conn.execute("SELECT COUNT(*) FROM chunk_hashes").fetchone()[0]
    print(f"  → chunk_hashes 전체 행 수: {total_rows}")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
