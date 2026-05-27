"""PDF 청크 0권 분류 — logs/zero_chunks.json."""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from hwido_kernel import DB_PATH
from hwido_local_pdf_corpus import (
    UNUSABLE_DIR_NAME,
    _count_db_chunks,
    _extract_text,
    _path_key,
    resolve_pdf_dir,
)


def _classify_zero_chunk_pdf(conn: sqlite3.Connection, path: Path) -> str:
    root = resolve_pdf_dir()
    unusable = root / UNUSABLE_DIR_NAME / path.name
    if unusable.is_file():
        return "unusable_dir"
    pk = _path_key(str(path.resolve()))
    row = conn.execute(
        "SELECT expected_chunks, next_chunk_index FROM local_corpus_ingest WHERE path_key=?",
        (pk,),
    ).fetchone()
    if row:
        exp = int(row[0]) if row[0] is not None else -1
        nxt = int(row[1]) if row[1] is not None else 0
        if exp > 0 and 0 < nxt < exp:
            return "in_progress"
    text = _extract_text(path)
    if not (text or "").strip():
        return "extract_zero"
    return "never_attempted"


def main() -> int:
    pdf_dir = resolve_pdf_dir()
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.execute("PRAGMA busy_timeout=120000")
    items = []
    buckets: dict[str, list] = {
        "unusable_dir": [],
        "extract_zero": [],
        "never_attempted": [],
        "in_progress": [],
    }
    for path in sorted(pdf_dir.glob("*.pdf")):
        pk = _path_key(str(path.resolve()))
        cdb = _count_db_chunks(conn, pk)
        if cdb > 0:
            continue
        cat = _classify_zero_chunk_pdf(conn, path)
        entry = {"file": path.name, "path_key": pk, "category": cat}
        items.append(entry)
        buckets.setdefault(cat, []).append(path.name)
        if cat == "extract_zero":
            try:
                import os

                half = max(10, int(os.getenv("HWIDO_LOCAL_PDF_MAX_PAGES_PER_FILE", "1500") or 1500) // 2)
                os.environ["HWIDO_LOCAL_PDF_MAX_PAGES_PER_FILE"] = str(half)
                retry = _extract_text(path)
                entry["retry_half_pages"] = half
                entry["retry_chars"] = len(retry or "")
            except Exception as e:
                entry["retry_error"] = str(e)[:120]
    conn.close()
    out = {
        "ts": datetime.now().isoformat(),
        "pdf_dir": str(pdf_dir),
        "zero_chunk_count": len(items),
        "buckets": {k: v for k, v in buckets.items()},
        "items": items,
    }
    log_dir = ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    out_path = log_dir / "zero_chunks.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] zero-chunk PDF {len(items)} → {out_path}")
    for k, names in buckets.items():
        if names:
            print(f"  {k}: {len(names)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
