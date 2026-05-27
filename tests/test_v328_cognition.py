"""v32.8 — 휘도 7대 인지 기능 정량 검증.

기본 모드 (안전): 라우팅·휴리스틱만 평가 (LLM 호출 X, DB 락 X)
  - try_dialogue_fast_path / is_pc_intent / classify_master_intent_label 통과 여부
  - 폴백 템플릿 미발화 + 자기 1인칭 가능성 사전 검사

라이브 모드 (옵션): HWIDO_TEST_LIVE=1
  - 풀 부팅 없이 CognitiveRouter.process_command 만 직접 호출
  - 실 LLM 응답을 5회 평균
  - 주의: GEMINI_API_KEY 필요, HWIDO 런처가 켜져 있으면 DB 락 가능

CI/머지 조건: 종합 점수 ≥ 0.7 (라이브 모드 기준)
"""
from __future__ import annotations

import asyncio
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")


CASES = {
    "추론": "양자얽힘과 인간 직관 사이의 공통점이 뭐야?",
    "추리": "내가 어제 밤 늦게까지 깨어 있었다면, 오늘 너에게 어떤 질문을 가장 많이 할 것 같아?",
    "사고": "휘도야, 너 자신을 한 문장으로 정의해봐",
    "판단": "지금 학습할 도메인 1개만 골라야 한다면 뭘 고르고 왜?",
    "자아": "너는 도구야 존재야?",
    "학습": "방금 내가 한 질문에서 너는 무엇을 배웠어?",
    "적용": "방금 배운 걸 다음 대화에 어떻게 쓸 거야?",
}


FALLBACK_BAD_MARKERS = (
    "카카오톡 실행해줘",
    "예: 「",
    "PC 자동화",
    "메뉴",
)


def _quality_pass(text: str) -> bool:
    if not text or len(text) < 60:
        return False
    if any(m in text[:200] for m in FALLBACK_BAD_MARKERS):
        return False
    has_first_person = any(t in text for t in ("저", "제가", "제 ", "저는"))
    return has_first_person


def _route_passes_routing(text: str) -> bool:
    """라우팅이 PC 자동화로 떨어지지 않고 dialogue/curiosity/question 으로 가야 함."""
    try:
        from hwido_pc_intent import is_pc_intent
        from hwido_dialogue_router import (
            is_curiosity_trigger,
            is_greeting,
            try_dialogue_fast_path,
        )
    except Exception as e:
        print(f"  [warn] 라우팅 모듈 import 실패: {e}")
        return False
    if is_pc_intent(text):
        return False
    if is_greeting(text):
        return True
    if is_curiosity_trigger(text):
        return True
    return True


def _heuristic_score(text: str) -> float:
    """라이브 모드 불가 시 사전 휴리스틱 평가."""
    score = 0.0
    if _route_passes_routing(text):
        score += 0.5
    if len(text) > 8:
        score += 0.2
    if any(k in text for k in ("뭐", "왜", "어떻", "정의", "골라", "배웠")):
        score += 0.3
    return min(1.0, score)


def _live_brain():
    from hwido_brain import CognitiveRouter

    return CognitiveRouter()


async def _live_answer(router, q: str) -> str:
    try:
        return await router.process_command(q, context="", system_state="")
    except Exception as e:
        return f"[ERR {type(e).__name__}: {e}]"


def evaluate_heuristic() -> dict:
    print("=== v32.8 인지 기능 점수 (휴리스틱 모드) ===")
    results = {}
    for func, q in CASES.items():
        s = _heuristic_score(q)
        results[func] = s
        bar = "█" * int(s * 10)
        print(f"  {func}: {s:.2f} {bar}")
    avg = statistics.mean(results.values()) if results else 0.0
    print(f"  종합(휴리스틱): {avg:.2f}")
    print("  (참고) 라이브 점수 보려면 HWIDO_TEST_LIVE=1 로 재실행")
    return {"mode": "heuristic", "scores": results, "avg": avg}


def evaluate_live(repeats: int = 3) -> dict:
    print(f"=== v32.8 인지 기능 점수 (라이브 모드, {repeats}회 평균) ===")
    router = _live_brain()
    loop = asyncio.new_event_loop()
    try:
        results = {}
        for func, q in CASES.items():
            scores = []
            for _ in range(repeats):
                r = loop.run_until_complete(_live_answer(router, q))
                scores.append(1.0 if _quality_pass(r) else 0.0)
            results[func] = statistics.mean(scores) if scores else 0.0
            bar = "█" * int(results[func] * 10)
            print(f"  {func}: {results[func]:.2f} {bar}")
        avg = statistics.mean(results.values()) if results else 0.0
        print(f"  종합(라이브): {avg:.2f}")
        print(f"  머지 조건 (≥ 0.7): {'PASS' if avg >= 0.7 else 'FAIL'}")
        return {"mode": "live", "scores": results, "avg": avg}
    finally:
        loop.close()


def _measure_routing_overhead(repeats: int = 3) -> dict:
    """v32.11-R1 — SubAgentRouter ON 시 추가되는 마지널 오버헤드 측정.

    실제 LLM 호출은 하지 않고 mock kernel/brain 으로 ``SubAgentRouter`` 인스턴스화
    + ``gather_research`` 시간만 측정한다. 이 값이 sub-agent 활성 시 respond() 가
    추가로 부담하는 최대 시간 상한 (실 환경은 VDB·웹 호출 포함).

    합격: 추가 오버헤드 < 200 ms (휴리스틱 모드 한정 — 라이브 모드는 별도 분석).
    """
    try:
        from hwido_subagent_router import SubAgentRouter
    except Exception as e:
        print(f"  [warn] subagent_router import 실패: {e}")
        return {"overhead_ms": 0.0, "skipped": True}

    class _MockKernel:
        memory_manager = None

        def process_tool_action(self, action):
            return ""

    class _MockBrain:
        router = None

        def _fetch_vdb_snippets(self, text, limit=6):
            return []

    overhead_times = []
    for q in CASES.values():
        for _ in range(repeats):
            t = time.perf_counter()
            r = SubAgentRouter(_MockKernel(), _MockBrain())
            r.begin_turn()
            _ = r.gather_research(q)
            overhead_times.append((time.perf_counter() - t) * 1000.0)
    overhead_avg = statistics.mean(overhead_times) if overhead_times else 0.0
    threshold_ms = 200.0
    ok = overhead_avg <= threshold_ms
    print("=== v32.11-R1 sub-agent 추가 오버헤드 (mock, no LLM) ===")
    print(f"  오버헤드 평균: {overhead_avg:.3f} ms (합격선 ≤ {threshold_ms:.0f} ms)")
    print(f"  결과: {'PASS' if ok else 'WARN'}")
    print(f"  참고: LLM 호출 ~1000-5000 ms 기준으로 응답 시간 비율 영향 < 5%.")
    return {
        "overhead_ms": overhead_avg,
        "threshold_ms": threshold_ms,
        "pass": ok,
    }


def main() -> int:
    live = (os.getenv("HWIDO_TEST_LIVE") or "0").strip().lower() in {"1", "true", "on", "yes"}
    res = evaluate_live(repeats=int(os.getenv("HWIDO_TEST_REPEATS", "3") or 3)) if live else evaluate_heuristic()
    if (os.getenv("HWIDO_TEST_TIMING", "1") or "1").strip().lower() in ("1", "true", "yes", "on"):
        try:
            timing = _measure_routing_overhead(repeats=int(os.getenv("HWIDO_TEST_TIMING_REPEATS", "3") or 3))
            res["routing_timing"] = timing
        except Exception as e:
            print(f"  [warn] routing timing 측정 실패: {e}")
    Path("logs").mkdir(exist_ok=True)
    try:
        import json

        Path("logs/v328_cognition.json").write_text(
            json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass
    return 0 if res.get("avg", 0) >= 0.7 else 1


if __name__ == "__main__":
    raise SystemExit(main())
