"""v42 언어 체화 단위 테스트."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _stub_mm():
    class _MM:
        db_path = str(ROOT / "hwido_agi_memory.db")

    return _MM()


def test_pattern_extraction():
    from hwido_linguistic_embodiment import LinguisticEmbodimentEngine

    engine = LinguisticEmbodimentEngine(_stub_mm())

    samples = [
        "마스터, 정말 좋은 날이네요.",
        "음, 잠깐 생각보면 이런 거 같아요.",
        "그래서요, 결국 마음의 문제인 것 같아요.",
    ]

    total = 0
    for s in samples:
        patterns = engine.extract_patterns_from_text(s, "test")
        total += len(patterns)

    assert total >= 3, f"패턴 추출 부족: {total}"
    print(f"[PASS] 패턴 추출: {total}개")


def test_tone_detection():
    from hwido_linguistic_embodiment import LinguisticEmbodimentEngine

    engine = LinguisticEmbodimentEngine(_stub_mm())

    cases = [
        ("정말 좋아요 마스터", "warm"),
        ("음 생각보면 흠 곰곰이", "thoughtful"),
        ("괜찮아요 곁에 있을게요", "comforting"),
    ]

    for text, expected in cases:
        tone = engine._detect_tone(text)
        assert tone == expected, f"{text} → {tone} (기대 {expected})"
        print(f"[PASS] 어조 감지: {text[:20]} → {tone}")


def test_resource_guide():
    from hwido_language_resource_guide import (
        LANGUAGE_RESOURCES,
        build_resource_guide,
    )

    guide = build_resource_guide()
    assert "HuggingFace" in guide
    assert "AI Hub" in guide
    assert len(LANGUAGE_RESOURCES) >= 8
    print(f"[PASS] 자료 가이드: {len(LANGUAGE_RESOURCES)}개 자료원")


if __name__ == "__main__":
    test_pattern_extraction()
    test_tone_detection()
    test_resource_guide()
    print("\n[v42] 모든 단위 테스트 PASS")
