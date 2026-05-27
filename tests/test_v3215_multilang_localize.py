"""v32.15 — 다언어 학습 + 한국어 자기화 정책 검증."""
from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")


def test_policy_not_korean_only_corpus():
    from hwido_response_policy import (
        learning_korean_only_enabled,
        learning_localize_to_korean_enabled,
        master_korean_persona_hint,
    )

    assert learning_localize_to_korean_enabled()
    assert learning_korean_only_enabled()  # alias
    hint = master_korean_persona_hint()
    assert "모든 언어" in hint or "영어" in hint
    assert "한국어 자료만" not in hint


def test_english_sources_still_in_db_and_translation_queue():
    from hwido_kernel import DB_PATH
    from hwido_kernel import MemoryManager
    from hwido_translation_engine import TranslationEngine, _english_ratio

    conn = sqlite3.connect(DB_PATH, timeout=10)
    foreign = conn.execute(
        """SELECT COUNT(*) FROM quantum_vector_docs
           WHERE source LIKE 'local_pdf|%' OR source LIKE 'oa+arxiv%'"""
    ).fetchone()[0]
    conn.close()
    assert foreign > 0, "외국어/영문 학습 행이 DB에 있어야 함"

    mm = MemoryManager()
    eng = TranslationEngine(mm, brain_router=None)
    pending = eng.find_pending_english_chunks(limit=8)
    sources = {src for _, _, src in pending}
    # 번역 대기는 영문 비중 높은 행 — 한국어-only 코퍼스가 아님을 의미
    if pending:
        rid, content, src = pending[0]
        assert _english_ratio(content) >= 0.42 or len(content) > 80
        assert "translation|" not in (src or "")
    print(f"[v32.15] DB학습={foreign} pending번역={len(pending)} sources={sources}")


def test_korean_imprint_skips_already_korean_pending():
    from hwido_response_policy import is_korean_dominant

    assert is_korean_dominant("안녕하세요. 이것은 한국어 학습 요약입니다.")
    assert not is_korean_dominant("The free energy principle states that agents minimize surprise.")


def test_guide_clarifies_multilang():
    from hwido_korean_corpus_downloader import korean_corpus_guide

    g = korean_corpus_guide()
    assert "다언어" in g or "외국" in g or "영어" in g


if __name__ == "__main__":
    test_policy_not_korean_only_corpus()
    test_english_sources_still_in_db_and_translation_queue()
    test_korean_imprint_skips_already_korean_pending()
    test_guide_clarifies_multilang()
    print("[v32.15 multilang localize] ALL PASS")
