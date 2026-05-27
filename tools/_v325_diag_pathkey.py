"""path_key 부정합 진단 — 변경 0."""
from __future__ import annotations

import hashlib
import re
import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "hwido_agi_memory.db"
PDF_DIR = Path(__file__).resolve().parent.parent / "local_corpus" / "pdf"


def pk_abs(p: str) -> str:
    return hashlib.sha256(p.encode("utf-8")).hexdigest()[:16]


def pk_name_size(name: str, size: int) -> str:
    return hashlib.sha256(f"{name.lower()}|{size}".encode("utf-8")).hexdigest()[:16]


def main() -> None:
    conn = sqlite3.connect(str(DB), timeout=15)
    conn.row_factory = sqlite3.Row

    db_pks: dict[str, int] = {}
    for row in conn.execute(
        "SELECT source FROM quantum_vector_docs WHERE source LIKE 'local_pdf|%'"
    ):
        m = re.match(r"local_pdf\|([a-f0-9]{16})\|", row["source"] or "")
        if m:
            db_pks[m.group(1)] = db_pks.get(m.group(1), 0) + 1

    folder_pks: dict[str, str] = {}
    for p in PDF_DIR.glob("*.pdf"):
        try:
            st = p.stat()
            folder_pks[pk_name_size(p.name, int(st.st_size))] = p.name
        except OSError:
            continue

    meta_pks = {
        r["path_key"]: (r["file_name"], r["expected_chunks"], r["next_chunk_index"])
        for r in conn.execute(
            "SELECT path_key, file_name, expected_chunks, next_chunk_index "
            "FROM local_corpus_ingest"
        )
    }

    print(f"DB pk 수: {len(db_pks)}")
    print(f"폴더 pk 수(파일명+크기): {len(folder_pks)}")
    print(f"메타 pk 수: {len(meta_pks)}")
    print(f"\n폴더 pk ∩ DB pk: {len(set(folder_pks) & set(db_pks))}")
    print(f"폴더 pk \\ DB pk: {len(set(folder_pks) - set(db_pks))}")
    print(f"DB pk \\ 메타 pk: {len(set(db_pks) - set(meta_pks))}")

    print("\n--- 파일명 매칭으로 옛 pk 복구 후보 ---")
    for old_pk, count in sorted(db_pks.items(), key=lambda x: -x[1])[:30]:
        if old_pk in meta_pks:
            continue
        row = conn.execute(
            "SELECT content FROM quantum_vector_docs WHERE source LIKE ? LIMIT 1",
            (f"local_pdf|{old_pk}|%",),
        ).fetchone()
        hint = ""
        if row and row[0]:
            m = re.search(r"\[로컬 PDF: ([^\]]+)", row[0])
            hint = m.group(1) if m else "(헤더 없음)"
        print(f"  옛 pk={old_pk} 청크={count} 파일힌트={hint[:60]}")

    conn.close()


if __name__ == "__main__":
    main()
