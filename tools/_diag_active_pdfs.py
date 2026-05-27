"""v32.11-P1 진단 #2 — ingest_local_pdf_folder 가 어떤 파일을 처리하는지 추적."""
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
from hwido_local_pdf_corpus import (
    QUARANTINE_DIR_NAME,
    UNUSABLE_DIR_NAME,
    _list_active_pdfs,
    _path_key,
    resolve_pdf_dir,
)


def main() -> int:
    pdf_dir = resolve_pdf_dir()
    print(f"[PDF DIR] {pdf_dir}")
    print(f"[QUARANTINE] {pdf_dir / QUARANTINE_DIR_NAME}")
    print(f"[UNUSABLE]   {pdf_dir / UNUSABLE_DIR_NAME}")

    targets = [
        "38_a_little_taxonomy_of_open_ende.pdf",
        "526230BRI0Nonv10Box345574B01PUBLIC1.pdf",
        "aristotle-nicomachean-ethics.pdf",
        "artl_a_00210.pdf",
        "IIT.pdf",
        "SELFCOMESTOMIND.pdf",
        "TaoTeChing.pdf",
    ]

    print("\n[TARGET STATUS]")
    for name in targets:
        root_path = pdf_dir / name
        unusable = pdf_dir / UNUSABLE_DIR_NAME / name
        done = pdf_dir / QUARANTINE_DIR_NAME / name
        print(
            f"  {name}: root={root_path.is_file()} "
            f"unusable={unusable.is_file()} done={done.is_file()}"
        )

    active = _list_active_pdfs()
    print(f"\n[ACTIVE PDFs scanned by _list_active_pdfs]: {len(active)}")
    active_names = {p.name for p in active}
    in_active = [n for n in targets if n in active_names]
    out_active = [n for n in targets if n not in active_names]
    print(f"  타깃 in active: {len(in_active)}/{len(targets)}")
    print(f"  타깃 missing from active: {out_active}")

    print("\n[local_corpus_ingest 상태]")
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    for name in targets:
        path = pdf_dir / name
        if not path.is_file():
            continue
        pk = _path_key(str(path.resolve()))
        row = conn.execute(
            "SELECT path_key, abs_path, chunk_count, expected_chunks, next_chunk_index "
            "FROM local_corpus_ingest WHERE path_key=?",
            (pk,),
        ).fetchone()
        if row:
            print(f"  {name}: meta=O cc={row[2]} exp={row[3]} next={row[4]}")
        else:
            print(f"  {name}: meta=∅")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
