"""로컬 PDF 폴더 JSON 인제스트 배선 검증."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from hwido_local_pdf_corpus import (
        _corpus_suffixes,
        _extract_json_text,
        _is_corpus_file,
        _json_ingest_enabled,
        _list_active_pdfs,
        corpus_chunk_source_clause,
    )

    ok = True

    def check(name: str, cond: bool) -> None:
        nonlocal ok
        print(f"  {'PASS' if cond else 'FAIL'} {name}")
        ok = ok and cond

    print("=== JSON corpus ingest ===")
    check("json_ingest_enabled", _json_ingest_enabled())
    check("suffixes_has_json", ".json" in _corpus_suffixes())
    check("sql_clause", "local_json" in corpus_chunk_source_clause())

    sample = {"chunks": [{"text": "휘도 JSON 학습 테스트"}, {"content": "두번째"}]}
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "sample_learn.json"
        p.write_text(json.dumps(sample, ensure_ascii=False), encoding="utf-8")
        check("is_corpus_file", _is_corpus_file(p))
        txt = _extract_json_text(p)
        check("extract_text", "JSON 학습" in txt and "두번째" in txt)

    src = (ROOT / "hwido_local_pdf_corpus.py").read_text(encoding="utf-8")
    check("extract_corpus_text", "_extract_corpus_text" in src)
    check("local_json_source", "local_json|" in src)

    active = _list_active_pdfs()
    json_active = [x for x in active if x.suffix.lower() == ".json"]
    print(f"\n  live folder json files: {len(json_active)}")
    print("RESULT:", "ALL PASS" if ok else "SOME FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
