"""v35 인지 주권 케스케이드 — CognitiveRouter 보조."""
from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any, Optional

logger = logging.getLogger("HwidoBrainV35")


def v35_cognitive_sovereign_enabled() -> bool:
    from hwido_cognitive_processor import cognitive_processor_enabled

    return cognitive_processor_enabled()


async def run_v35_synthesis(
    router: Any,
    user_input: str,
    context_axioms: str,
    system_state: str,
    *,
    cache_sig: str,
    pmode: str,
    cascade_t0: float,
    gw_rereason: bool,
) -> str:
    """본체 우선 케스케이드 — HwidoCognitiveProcessor → 보조 다듬기 → 폴백."""
    from hwido_brain import _response_quality_pass

    used_engine = ""
    primary_response: Optional[str] = None

    logger.info("[Brain v35] 본체 사고 시작 — HwidoCognitiveProcessor")
    router.active_engine = "HwidoCore (본체 사고 중)"

    mem = router.persona_memory or getattr(router.synthesizer, "memory", None)
    if mem is not None:
        try:
            from hwido_cognitive_processor import HwidoCognitiveProcessor

            processor = HwidoCognitiveProcessor(mem, brain_router=router)
            primary_response = await processor.think(
                user_input=user_input,
                context=context_axioms,
                system_state=system_state,
            )
            if primary_response and _response_quality_pass(user_input, primary_response):
                logger.info(
                    "[Brain v35] 본체 사고 완료 (%d자, %.1fs)",
                    len(primary_response),
                    time.time() - cascade_t0,
                )
                router.active_engine = "HwidoCore (본체)"
                router._engine_stats.setdefault("hwido_core", {"success": 0, "fail": 0})
                router._engine_stats["hwido_core"]["success"] += 1
            else:
                logger.info("[Brain v35] 본체 1차 품질 미달 — 보조 다듬기 검토")
        except Exception as e:
            logger.warning("[Brain v35] 본체 사고 예외: %s", e)

    refined: Optional[str] = None
    if primary_response and len(primary_response) < 100:
        refined = await router._auxiliary_polish_v35(
            user_input, primary_response, context_axioms, system_state
        )
    elif not primary_response:
        logger.info("[Brain v35] 본체 0건 → 외부 보조 1회")
        refined = await router._auxiliary_generate_v35(
            user_input, context_axioms, system_state
        )

    if refined and _response_quality_pass(user_input, refined):
        final = refined
        used_engine = "HwidoCore + Auxiliary"
    elif primary_response:
        final = primary_response
        used_engine = "HwidoCore (본체 단독)"
    else:
        final = router._try_synthesizer(user_input, context_axioms)
        used_engine = "Synthesizer"
        if not final:
            final = router._offline_fallback(user_input, context_axioms)
            used_engine = "Offline"

    elapsed = (time.time() - cascade_t0) * 1000.0
    logger.info(
        "[Brain v35] 응답 채택: %s (%d자, %.1fs)",
        used_engine,
        len(final or ""),
        elapsed / 1000.0,
    )
    router.active_engine = used_engine

    try:
        router._resp_cache.put(
            user_input, final, used_engine, cache_sig, persona_mode=pmode
        )
    except Exception:
        pass

    final = await router._post_language_guard_async(
        used_engine, user_input, final, context_axioms, system_state
    )
    try:
        from hwido_kernel import sanitize_meta_self_leak

        cleaned = sanitize_meta_self_leak(final)
        if cleaned and cleaned != final:
            final = cleaned
    except Exception:
        pass
    try:
        router._persist_continuity_state(user_input, used_engine)
    except Exception:
        pass
    try:
        from hwido_free_energy import active_inference_after_response

        mem2 = router.persona_memory or getattr(router.synthesizer, "memory", None)
        if mem2:
            proactive, prec, _ = active_inference_after_response(mem2, user_input, final)
            router._last_fep_precision = prec
            router._fep_turn = True
            if proactive:
                final = final.rstrip() + "\n\n" + proactive
    except Exception:
        pass
    try:
        from hwido_novelty_archive import novelty_after_turn

        mem2 = router.persona_memory or getattr(router.synthesizer, "memory", None)
        if mem2:
            novelty_after_turn(mem2, user_input, "")
            router._novelty_turn = True
    except Exception:
        pass
    try:
        from hwido_metacognition import MetacognitionLoop, metacognition_enabled

        if metacognition_enabled() and getattr(router, "memory", None):
            mode = getattr(router, "_last_meta_mode", "deep")
            final = MetacognitionLoop(router.memory).apply_to_response(final, mode)
    except Exception:
        pass
    try:
        from hwido_brain_architecture import fire as _arch_fire

        _arch_fire("cerebrum", f"v35:{used_engine}", latency_ms=elapsed)
        mem3 = router.persona_memory or getattr(router.synthesizer, "memory", None)
        from hwido_brain_architecture import get_brain_architecture

        triggered = get_brain_architecture().synapse.check_synapses(mem3)
        if triggered:
            logger.info("[Brain v35] 시냅스 결합 %d회", len(triggered))
    except Exception:
        pass
    try:
        from hwido_output_sanitizer import v38_sanitize_for_master

        final = v38_sanitize_for_master(final, user_input)
    except Exception:
        pass
    router._gw_commit_synthesis(
        user_input,
        final,
        context_axioms,
        quality_pass=_response_quality_pass(user_input, final),
        rereason=gw_rereason,
    )
    return final
