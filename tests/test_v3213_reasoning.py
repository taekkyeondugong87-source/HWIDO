"""v32.13 자체 추론 엔진 검증."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
os.environ["HWIDO_REASONING_CORE"] = "1"


def test_reasoning_without_llm():
    from hwido_kernel import MemoryManager
    from hwido_reasoning_core import HwidoReasoningCore

    mm = MemoryManager()
    reasoner = HwidoReasoningCore(mm)

    test_queries = [
        "사람과 의사소통에서 가장 중요한게 뭐라고 생각해?",
        "수면이 학습에 어떤 영향을 줄까?",
        "습관을 어떻게 만들지?",
    ]

    print("=== v32.13 자체 추론 엔진 검증 ===")
    passed = 0
    for q in test_queries:
        result = reasoner.reason(q)
        if result:
            print(f"\n[질문] {q}")
            print(f"[응답] {result[:200]}...")
            print(f"[길이] {len(result)}자")

            assert "단편을 모아" not in result, "v32.12 거짓말 템플릿 잔존"
            assert "마스터" in result, "1인칭 호명 누락"

            print("[검증] PASS — 거짓 템플릿 없음, 1인칭 유지")
            passed += 1
        else:
            print(f"\n[질문] {q}")
            print("[응답] None (회수 부족) — 정상 폴백")

    assert passed >= 1, "최소 1건 이상 자체 추론 응답 필요"


if __name__ == "__main__":
    test_reasoning_without_llm()
    print("\n=== 모든 검증 PASS ===")
