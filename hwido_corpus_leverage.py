"""임베딩·습득 데이터 120% 활용 — RAG 회수량·그래프·통합노트 강화."""
from __future__ import annotations

import logging
import os
import re
import sqlite3
import time
from typing import Any, List, Optional, Tuple

logger = logging.getLogger("HwidoCorpusLeverage")


def leverage_enabled() -> bool:
    return os.getenv("HWIDO_CORPUS_LEVERAGE", "1.2").strip().lower() not in (
        "0",
        "false",
        "off",
        "no",
    )


def leverage_ratio() -> float:
    try:
        r = float(os.getenv("HWIDO_CORPUS_LEVERAGE", "1.2") or 1.2)
        return max(1.0, min(2.0, r))
    except (TypeError, ValueError):
        return 1.2


def effective_rag_limits(
    memory_mgr: Any,
    user_query: str = "",
) -> Tuple[int, int, int]:
    """
    Returns (vdb_snippet_limit, pdf_graph_max_chunks, axiom_limit).
    기본 × HWIDO_CORPUS_LEVERAGE(1.2) + 자가치유 boost + 메타인지.
    """
    try:
        base = int(os.getenv("HWIDO_VDB_BASE_LIMIT", "8") or 8)
    except (TypeError, ValueError):
        base = 8
    base = max(4, min(16, base))

    if memory_mgr is not None:
        try:
            boost = int(memory_mgr.get_system_kv("hwido_rag_boost_topk", "") or 0)
            if boost > 0:
                base = max(base, boost)
        except (TypeError, ValueError):
            pass

    ratio = leverage_ratio() if leverage_enabled() else 1.0
    vdb = min(28, max(6, int(round(base * ratio))))
    graph = min(36, max(10, int(round(vdb * ratio))))
    axioms = min(16, max(6, int(round(8 * ratio))))

    try:
        from hwido_metacognition import MetacognitionLoop

        mode = MetacognitionLoop(memory_mgr).select_response_mode(
            user_input=user_query or ""
        )
        if mode in ("deep", "creative"):
            vdb += 1
            axioms += 2
        elif mode == "careful":
            vdb += 1
    except Exception:
        pass

    return vdb, graph, axioms


def _token_search_rows(
    memory_mgr: Any,
    query: str,
    limit: int,
) -> List[str]:
    toks = [t for t in re.findall(r"[가-힣a-zA-Z]{2,}", query or "") if len(t) >= 2][:6]
    if not toks:
        return []
    clause = " OR ".join(["content LIKE ?"] * len(toks))
    params = [f"%{t}%" for t in toks]
    out: List[str] = []
    try:
        with sqlite3.connect(memory_mgr.db_path, timeout=8) as conn:
            rows = conn.execute(
                f"""SELECT content FROM quantum_vector_docs
                    WHERE length(content) > 40
                      AND source NOT LIKE '%dialogue%'
                      AND ({clause})
                    ORDER BY
                      CASE WHEN source LIKE 'language_skill|%' THEN 0
                           WHEN source LIKE 'local_pdf|%' THEN 1
                           WHEN source LIKE 'local_json|%' THEN 1
                           WHEN source LIKE 'translation|%' THEN 2
                           WHEN source LIKE 'self_evolution%' THEN 3
                           ELSE 4 END,
                      id DESC
                    LIMIT ?""",
                (*params, limit),
            ).fetchall()
        for (c,) in rows:
            s = (c or "").strip().replace("\n", " ")[:240]
            if len(s) >= 12:
                out.append(s)
    except Exception as e:
        logger.debug("[CorpusLeverage] search: %s", e)
    return out


def build_corpus_leverage_block(
    memory_mgr: Any,
    user_query: str,
) -> str:
    """LLM 컨텍스트 — 학습 코퍼스를 질문에 맞게 추가 회수(120% 활용)."""
    if not leverage_enabled() or memory_mgr is None:
        return ""
    q = (user_query or "").strip()
    if len(q) < 4:
        return ""
    try:
        from hwido_context_filter import is_lightweight_chat

        if is_lightweight_chat(q):
            return ""
    except Exception:
        pass

    vdb_lim, _, ax_lim = effective_rag_limits(memory_mgr, q)
    extra_lim = max(4, vdb_lim - 6)
    parts: List[str] = [
        "[습득_코퍼스_120% — 마스터 질문에 직접 답할 근거. 태그명 출력 금지. "
        "아래를 우선 인용·재구성하고 무관한 화제는 끌어오지 말 것]",
    ]

    try:
        axioms = memory_mgr.get_axioms_for_query(q, limit=ax_lim)
        if axioms:
            lines = [f"· {(a.get('content') or '')[:200]}" for a in axioms[:ax_lim]]
            parts.append("[자기화 핵심]\n" + "\n".join(lines))
    except Exception:
        pass

    snippets = _token_search_rows(memory_mgr, q, limit=vdb_lim)
    if snippets:
        parts.append(
            "[학습 원문 단서]\n" + "\n".join(f"- {s}" for s in snippets[:vdb_lim])
        )

    try:
        from hwido_language_skill_corpus import sample_language_skill_snippets

        lang_hints = sample_language_skill_snippets(memory_mgr, q, limit=3)
        if lang_hints:
            parts.append(
                "[언어 스킬 단서]\n" + "\n".join(f"- {s}" for s in lang_hints)
            )
    except Exception:
        pass

    try:
        notes = memory_mgr.get_recent_integration_notes(max(4, extra_lim))
        rel_notes = [
            n
            for n in notes
            if any(t in (n or "").lower() for t in re.findall(r"[가-힣]{2,}", q)[:4])
        ]
        use_notes = rel_notes[:extra_lim] if rel_notes else notes[:3]
        if use_notes:
            parts.append(
                "[대화·통합 힌트]\n" + "\n".join(f"· {n[:180]}" for n in use_notes)
            )
    except Exception:
        pass

    if len(parts) <= 1:
        return ""
    try:
        memory_mgr.set_system_kv("hwido_corpus_leverage_last_ts", str(time.time()))
    except Exception:
        pass
    return "\n".join(parts)[:6500]
