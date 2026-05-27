"""v38 P0 — 공감 우선·메타 누출 차단 검증."""
import re

import pytest


@pytest.mark.parametrize(
    "text,expected_category",
    [
        ("금전적으로 이번달에 어려움이 많아서 대출받고 있어", "financial_distress"),
        ("금전적으로 어려워", "financial_distress"),
        ("오늘 너무 힘들어", ""),
        ("대출 받고 월세가 버거워", "financial_distress"),
        ("양자얽힘 설명이 어려워", ""),
        ("양자얽힘 원리 설명해줘", ""),
    ],
)
def test_detect_critical_emotion(text, expected_category):
    from hwido_emotional_resonance import detect_critical_emotion

    category, conf = detect_critical_emotion(text)
    if expected_category:
        assert category == expected_category
        assert conf >= 0.9
    else:
        assert category == "" or conf < 0.9


def test_critical_empathy_no_academic_meta():
    from hwido_emotional_resonance import build_critical_empathy_response

    r = build_critical_empathy_response("financial_distress")
    assert "마스터" in r
    assert len(r) <= 100
    assert "Annual" not in r
    assert "Impact Factor" not in r


def test_classify_critical_as_reflex():
    from hwido_context_filter import classify_input_layer

    assert classify_input_layer("금전적으로 어려워") == "reflex"


def test_strip_leak_v38_patterns():
    from hwido_local_llm import strip_leak_for_master

    dirty = (
        "마스터, 금전적으로·이번달에·어려움이에 대해 제 안에서 모아본 단서를 말씀드릴게요. "
        "연구정보가이드: 심리학: 저널 | Annual Review of Psychology | Impact Factor 18. SCIE"
    )
    clean = strip_leak_for_master(dirty)
    assert "Annual Review" not in clean
    assert "Impact Factor" not in clean
    assert "단서를 말씀드릴게요" not in clean
    assert not re.search(r"[가-힣]{2,15}·[가-힣]{2,15}·[가-힣]{2,15}", clean)


def test_v38_sanitizer_forbidden_fallback():
    from hwido_output_sanitizer import v38_sanitize_for_master

    out = v38_sanitize_for_master(
        "연구정보가이드 심리학 저널 Annual Review",
        "금전적으로 어려워",
    )
    assert "Annual" not in out
    assert "마스터" in out
