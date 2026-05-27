"""hwido_unified_learning.py — !학습 통합 학습 오케스트레이터."""
from __future__ import annotations

import asyncio
import logging
import os
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger("HwidoUnifiedLearn")

LogFn = Optional[Callable[[str], None]]


def _log(fn: LogFn, msg: str) -> None:
    if fn:
        try:
            fn(msg)
        except Exception:
            pass
    logger.info(msg)


def run_unified_learning(
    kernel: Any,
    *,
    max_harvest: int = 200,
    translation_items: int = 40,
    log_fn: LogFn = None,
) -> str:
    """PDF·언어스킬·번역·체화(v42/v43) 일괄 학습."""
    lines: List[str] = ["[HWIDO 통합 학습 !학습]"]
    mm = kernel.memory_manager
    toolbox = kernel.toolbox

    # 1) 로컬 PDF
    _log(log_fn, "[!학습] 1/7 로컬 PDF 인제스트")
    try:
        pdf_msg = toolbox.execute("ingest_local_pdf_corpus") or ""
        lines.append(f"PDF: {pdf_msg[:120]}")
    except Exception as e:
        lines.append(f"PDF: 오류 ({type(e).__name__})")

    # 2) 언어 스킬 JSON
    _log(log_fn, "[!학습] 2/7 언어 스킬 JSON")
    try:
        ls_msg = toolbox.execute("ingest_language_skill_corpus") or ""
        lines.append(f"언어스킬: {ls_msg[:100]}")
    except Exception as e:
        lines.append(f"언어스킬: 오류 ({type(e).__name__})")

    # 3) 영문→한국어 자기화
    _log(log_fn, "[!학습] 3/7 번역 자기화")
    try:
        from hwido_translation_engine import TranslationEngine

        router = getattr(getattr(kernel, "brain", None), "router", None)
        engine = TranslationEngine(mm, router)
        loop = asyncio.new_event_loop()
        try:
            stats = loop.run_until_complete(
                engine.process_batch(max_items=max(5, translation_items))
            )
        finally:
            loop.close()
        lines.append(
            f"번역: 대상 {stats.get('found', 0)} · LLM {stats.get('translated_llm', 0)}"
        )
    except Exception as e:
        lines.append(f"번역: 스킵 ({type(e).__name__})")

    # 4–7) 체화 harvest
    harvest_steps = [
        (
            "언어(v42)",
            "hwido_linguistic_embodiment",
            "LinguisticEmbodimentEngine",
            "embodiment_enabled",
            "patterns_new",
        ),
        (
            "추론(v43)",
            "hwido_reasoning_embodiment",
            "ReasoningEmbodimentEngine",
            "reasoning_embodiment_enabled",
            "patterns_new",
        ),
        (
            "연산(v43)",
            "hwido_computation_embodiment",
            "ComputationEmbodimentEngine",
            "computation_embodiment_enabled",
            "skills_new",
        ),
        (
            "주식(v43)",
            "hwido_stock_embodiment",
            "StockEmbodimentEngine",
            "stock_embodiment_enabled",
            "terms_new",
        ),
    ]
    for label, mod_name, cls_name, en_fn, stat_key in harvest_steps:
        _log(log_fn, f"[!학습] 체화 — {label}")
        try:
            mod = __import__(mod_name, fromlist=[cls_name, en_fn])
            if not getattr(mod, en_fn)():
                lines.append(f"{label}: 비활성")
                continue
            engine = getattr(mod, cls_name)(mm)
            stats = engine.harvest_from_corpus_batch(max_items=max_harvest)
            new_n = stats.get(stat_key, 0)
            lines.append(f"{label}: 신규 +{new_n}")
        except Exception as e:
            lines.append(f"{label}: 오류 ({type(e).__name__})")

    # 자기 진화 코퍼스 동기화
    try:
        evo = mm.ingest_new_corpus_into_self_evolution()
        if evo:
            lines.append(f"자기진화: {evo[:80]}")
    except Exception:
        pass

    lines.append("통합 학습 사이클 완료.")
    return "\n".join(lines)
