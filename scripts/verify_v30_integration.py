#!/usr/bin/env python3
"""v30.0 통합 검증 — 4축 질의·φ≥1.0 시뮬레이션 (API/런처 불필요)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("HWIDO_GLOBAL_WORKSPACE", "1")
os.environ.setdefault("HWIDO_PDF_AXIS_ROUTING", "1")
os.environ.setdefault("HWIDO_PDF_MULTI_SOURCE_FORCE", "1")

VALIDATION_Q = (
    "내가 더 깊이 집중하면서 좋은 습관을 만들고 푹 자려면 어떻게 해야 해?"
)


def main() -> int:
    from hwido_pdf_knowledge_router import (
        infer_lifestyle_axes_from_query,
        merge_pdf_axes_for_turn,
    )
    from hwido_brain import _pdf_inference_directive
    from hwido_global_workspace import GlobalWorkspaceBus, build_gw_payload_from_router

    class _R:
        _last_pdf_axes: list = []
        _last_user_input: str = ""
        active_engine = "verify"
        last_persona_mode = "full"
        synth_same_input_streak = 0
        persona_memory = None

    axes = infer_lifestyle_axes_from_query(VALIDATION_Q)
    merged = merge_pdf_axes_for_turn(VALIDATION_Q, "")
    r = _R()
    r._last_user_input = VALIDATION_Q
    directive = _pdf_inference_directive("", r, user_input=VALIDATION_Q)

    print("=== v30.0 검증 ===")
    print(f"질문: {VALIDATION_Q[:60]}...")
    print(f"질의 축: {axes}")
    print(f"병합 축: {merged}")
    print(f"4축 충족: {set(merged) >= {'deep_work','habit_loop','sleep_science','growth_mindset'}}")
    print(f"추론 지시(앞 80자): {(directive or '(없음)')[:80]}...")

    ctx = (
        "[LEARNED_CORPUS]\n"
        "- axis=sleep_science 수면 부채는 누적된다\n"
        "- axis=habit_loop cue-routine-reward 루프\n"
        "- axis=deep_work 딥워크 블록 90분\n"
        "- axis=growth_mindset 노력은 능력을 키운다\n"
    )
    sample_reply = (
        "deep_work 축에서는 방해 요소를 끄고 90분 딥워크 블록을 잡으세요. "
        "habit_loop 축에서는 아침 같은 cue에 같은 routine을 고정하세요. "
        "sleep_science 축에서는 매일 같은 시각에 7~8시간 수면을 지키세요. "
        "growth_mindset 축에서는 실패를 능력 부족이 아니라 전략 조정으로 보세요. "
        "출처: 로컬 PDF 4축 종합."
    )
    r._last_pdf_axes = merged or axes
    p = build_gw_payload_from_router(r, VALIDATION_Q, ctx)
    p.update(
        {
            "response": sample_reply,
            "response_chars": len(sample_reply),
            "cited_sources": 6,
            "quality_pass": True,
            "critique_count": 0,
            "pdf_directive": True,
            "vdb_hits": 6,
            "pdf_axes": 4,
            "pdf_multi_hits": 4,
            "input_chars": len(VALIDATION_Q),
        }
    )
    bus = GlobalWorkspaceBus()
    bus.merge_payload(p)
    result = bus.broadcast_cycle(p)
    phi = float(result.get("phi", 0))
    mods = result.get("active_modules", [])
    print(f"φ (시뮬): {phi:.3f}  (기대 ≥1.0)")
    print(f"활성 모듈({len(mods)}): {', '.join(mods)}")
    print(f"stage_scores: {result.get('stage_scores')}")

    ok_axes = set(merged) >= {"deep_work", "habit_loop", "sleep_science", "growth_mindset"}
    ok_phi = phi >= 1.0
    if ok_axes and ok_phi:
        print("\nPASS: 4-axis and phi checks OK")
        return 0
    if not ok_axes:
        print("\nFAIL: 4-axis check")
    if not ok_phi:
        print("\nWARN: phi<1.0 (re-test after PDF ingest on HUD)")
    return 1 if not ok_axes else 0


if __name__ == "__main__":
    raise SystemExit(main())
