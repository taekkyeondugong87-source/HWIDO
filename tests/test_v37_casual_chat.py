"""v37 잡담 분리 검증."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def test_casual_detection() -> None:
    from hwido_context_filter import is_casual_small_talk

    casual_cases = [
        "오늘 날씨가 참 좋다",
        "오늘 날씨 좋네",
        "기분 좋아",
        "커피 한 잔 할래?",
        "잘자",
        "신나는 일이 있어",
        "햇살이 따뜻해",
    ]
    not_casual_cases = [
        "양자얽힘 원리 설명해줘",
        "PDF 학습해줘",
        "왜 그래?",
        "코드 좀 수정해줘",
        "어떻게 자랐어?",
        "너 본성이 어때?",
    ]
    for c in casual_cases:
        assert is_casual_small_talk(c), f"FAIL casual: {c}"
    for nc in not_casual_cases:
        assert not is_casual_small_talk(nc), f"FAIL not-casual: {nc}"


def test_classify_layers() -> None:
    from hwido_context_filter import classify_input_layer

    cases = [
        ("오늘 날씨 좋다", "reflex"),
        ("안녕", "reflex"),
        ("양자얽힘 설명해줘", "reasoning"),
        ("PDF 학습해줘", "autonomy"),
        ("!신경", "autonomy"),
        ("너 본성이 어때?", "reasoning"),
    ]
    for text, expected in cases:
        result = classify_input_layer(text)
        assert result == expected, f"FAIL {text}: {result} != {expected}"


def test_meta_leak_filter() -> None:
    from hwido_local_llm import strip_leak_for_master

    leaky = (
        "마스터, 학습한 자료에서 핵심을 보면 — [oa+arxiv+ref|quantum] "
        "[arXiv] HTTP 429 tone: 따뜻하고 솔직 [DMN·recall] domain=quantum"
    )
    cleaned = strip_leak_for_master(leaky)
    forbidden = [
        "oa+arxiv",
        "[arXiv]",
        "HTTP 429",
        "tone:",
        "[DMN·",
        "domain=",
    ]
    for f in forbidden:
        assert f not in cleaned, f"FAIL leak: {f}"


if __name__ == "__main__":
    test_casual_detection()
    test_classify_layers()
    test_meta_leak_filter()
    print("[v37] 모든 단위 테스트 PASS")
