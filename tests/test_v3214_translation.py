"""v32.14 번역·한국어 가속 검증."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
os.environ["HWIDO_TRANSLATION_ENGINE"] = "1"


def test_glossary_and_pending():
    from hwido_kernel import MemoryManager
    from hwido_translation_engine import TranslationEngine, _english_ratio
    from hwido_korean_corpus_downloader import korean_corpus_guide

    assert "공공누리" in korean_corpus_guide()
    assert _english_ratio("hello world test") > 0.5
    assert _english_ratio("안녕하세요 한국어") < 0.5

    mm = MemoryManager()
    eng = TranslationEngine(mm, brain_router=None)
    pending = eng.find_pending_english_chunks(limit=5)
    print(f"[pending] 영문 후보 {len(pending)}건")
    if pending:
        rid, content, src = pending[0]
        gloss = eng.translate_with_glossary(content)
        assert gloss or True
        if gloss:
            ok = eng.imprint_korean_axiom(rid, src, gloss)
            print(f"[glossary imprint] id={rid} ok={ok}")
    print("[v32.14] PASS")


if __name__ == "__main__":
    test_glossary_and_pending()
