"""운영 질문(임베딩·PDF) 분류·직답."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_detect_embed_status():
    from hwido_operational_queries import detect_operational_query

    assert detect_operational_query("전부 임베딩 한거야?") == "embed_status"
    assert detect_operational_query("PDF 몇 권 남았어?") == "pdf_progress"
    assert detect_operational_query("안녕") is None


def test_reply_has_db_facts():
    from hwido_operational_queries import build_embed_status_reply
    from hwido_kernel import MemoryManager

    mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
    r = build_embed_status_reply(mm)
    assert "벡터 DB" in r or "청크" in r
    assert "oa+arxiv" not in r
    assert "양자" not in r[:80]
