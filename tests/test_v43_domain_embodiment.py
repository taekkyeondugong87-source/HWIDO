"""v43 도메인 체화 단위 테스트."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _stub_mm():
    _db = str(ROOT / "hwido_agi_memory.db")

    class _MM:
        db_path = _db

    return _MM()


def test_reasoning_extraction():
    from hwido_reasoning_embodiment import ReasoningEmbodimentEngine

    engine = ReasoningEmbodimentEngine(_stub_mm())

    samples = [
        "왜냐하면 시장은 변동성이 크기 때문에 분산투자가 필요하다.",
        "만약 금리가 오른다면 채권 가격은 하락할 것이다.",
        "따라서 포트폴리오 리밸런싱이 중요하다고 결론지을 수 있다.",
    ]

    total = 0
    for s in samples:
        patterns = engine.extract_reasoning_patterns(s, "test")
        total += len(patterns)
    assert total >= 3, f"추론 패턴 부족: {total}"
    print(f"[PASS] 추론 패턴: {total}개")


def test_safe_calculator():
    from hwido_computation_embodiment import SafeCalculator

    cases = [
        ("100 + 50", 150.0),
        ("1000 * 0.05", 50.0),
        ("(100 + 200) / 3", 100.0),
    ]
    for expr, expected in cases:
        result = SafeCalculator.evaluate(expr)
        assert result is not None and abs(result - expected) < 0.01
        print(f"[PASS] {expr} = {result}")


def test_stock_detection():
    from hwido_stock_embodiment import StockEmbodimentEngine

    engine = StockEmbodimentEngine(_stub_mm())

    cases = [
        ("코스피 PER이 얼마야?", "stock"),
        ("오늘 날씨 좋다", None),
        ("삼성전자 주식 매수해도 될까?", "stock"),
    ]
    for text, expected in cases:
        result = engine.detect_stock_query(text)
        assert result == expected, f"{text} → {result} (기대 {expected})"
        print(f"[PASS] {text[:20]} → {result}")


def test_resource_guides():
    from hwido_advanced_resource_guide import (
        COMPUTATION_RESOURCES,
        REASONING_RESOURCES,
        STOCK_RESOURCES,
        build_computation_guide,
        build_reasoning_guide,
        build_stock_guide,
    )

    assert len(REASONING_RESOURCES) >= 3
    assert len(COMPUTATION_RESOURCES) >= 2
    assert len(STOCK_RESOURCES) >= 4
    assert "GSM8K" in build_reasoning_guide()
    assert "MathQA" in build_computation_guide() or "AI Hub" in build_computation_guide()
    assert "yfinance" in build_stock_guide() or "FinGPT" in build_stock_guide()
    print(
        f"[PASS] 자료 가이드 - 추론 {len(REASONING_RESOURCES)}, "
        f"연산 {len(COMPUTATION_RESOURCES)}, 주식 {len(STOCK_RESOURCES)}"
    )


if __name__ == "__main__":
    test_reasoning_extraction()
    test_safe_calculator()
    test_stock_detection()
    test_resource_guides()
    print("\n[v43] 모든 단위 테스트 PASS")
