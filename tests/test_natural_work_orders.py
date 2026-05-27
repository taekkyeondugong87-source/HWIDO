"""v32.17 — 자연어 작업 지시 라우팅."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def test_pdf_sweep_phrases():
    from hwido_natural_intent import detect_natural_intent, natural_intent_to_command

    cases = [
        "pdf 학습 다한거 정리하자",
        "로컬 pdf 폴더 정리해줘",
        "학습 끝난 PDF 삭제해",
    ]
    for t in cases:
        assert detect_natural_intent(t) == "pdf_sweep", t
        assert natural_intent_to_command("pdf_sweep") == "!pdf정리"


def test_pdf_ingest_vs_sweep():
    from hwido_natural_intent import detect_natural_intent

    assert detect_natural_intent("pdf 학습 다한거 정리하자") == "pdf_sweep"
    assert detect_natural_intent("pdf 폴더 학습해줘") == "pdf_ingest"


def test_code_and_file_edit():
    from hwido_natural_intent import detect_natural_intent, natural_intent_to_command

    assert detect_natural_intent("코드 수정해줘") == "code_edit"
    assert natural_intent_to_command("code_edit") == "!자가코딩"
    assert detect_natural_intent("파일 수정해줘") == "file_edit"


def test_autonomy_not_bang():
    from hwido_kernel import IntentClassifier
    from hwido_natural_intent import detect_natural_intent, is_direct_natural_handler

    msg = "화면보호로 켜놓고 갈 테니 계속 학습하도록 알았지?"
    assert detect_natural_intent(msg) == "autonomy_learning"
    assert is_direct_natural_handler("autonomy_learning")
    assert IntentClassifier.classify(msg) == "CHAT"


if __name__ == "__main__":
    test_pdf_sweep_phrases()
    test_pdf_ingest_vs_sweep()
    test_code_and_file_edit()
    test_autonomy_not_bang()
    print("[natural work orders] ALL PASS")
