"""마스터↔휘도 대화 — 다음 턴 회수·자기화(전 채널 학습)."""
from __future__ import annotations

import logging
import os
import re
import threading
from typing import Any, List, Optional

logger = logging.getLogger("HwidoDialogueLearn")


def dialogue_learning_enabled() -> bool:
    return os.getenv("HWIDO_CHAT_MEMORY", "1").strip().lower() not in (
        "0",
        "false",
        "off",
        "no",
    )


def recall_dialogue_for_query(
    memory_mgr: Any, query: str, *, limit: int = 4
) -> List[str]:
    """현재 질문과 맞는 최근 대화 턴(시냅스) — 무관 arXiv 대신 대화 맥락."""
    if memory_mgr is None:
        return []
    lim = max(1, min(8, int(limit)))
    try:
        recent = memory_mgr.get_recent_dialogue_turns(lim + 2)
        if not recent:
            return []
        toks = [
            t
            for t in re.findall(r"[가-힣a-zA-Z]{2,}", query or "")
            if len(t) >= 2
        ][:6]
        if not toks:
            return recent[-lim:]
        scored: List[tuple] = []
        for blob in reversed(recent):
            low = blob.lower()
            score = sum(1 for t in toks if t.lower() in low)
            if score > 0:
                scored.append((score, blob))
        if scored:
            scored.sort(key=lambda x: -x[0])
            return [b[:1950] for _, b in scored[:lim]]
        return recent[-lim:]
    except Exception as e:
        logger.debug("[DialogueLearn] recall: %s", e)
        return []


def build_dialogue_context_block(memory_mgr: Any, query: str) -> str:
    """LLM 컨텍스트용 — 직전 대화·관련 시냅스."""
    if not dialogue_learning_enabled():
        return ""
    try:
        from hwido_context_filter import is_lightweight_chat

        if is_lightweight_chat(query):
            return ""
    except Exception:
        pass
    turns = recall_dialogue_for_query(memory_mgr, query, limit=4)
    if not turns:
        return ""
    lesson = ""
    try:
        lesson = (memory_mgr.get_system_kv("hwido_last_lesson", "") or "").strip()
    except Exception:
        pass
    parts = ["[마스터_대화_맥락 — 반드시 반영, 태그명 출력 금지]"]
    if lesson:
        parts.append(f"· 직전 턴에서 정리한 한 줄: {lesson[:200]}")
    parts.append("\n---\n".join(turns[-4:]))
    parts.append(
        "[지시] 위는 마스터와 나(휘도)의 실제 대화이다. "
        "지금 질문은 이 흐름의 연장으로 해석하고, 무관한 학술·PDF 본문은 끌어오지 말 것."
    )
    return "\n".join(parts)[:5200]


def internalize_turn_after_chat(
    memory_mgr: Any,
    user_text: str,
    assistant_text: str,
    channel: str = "hud",
) -> None:
    """대화 → 시냅스 저장은 chat_memory가 담당. 여기서 자기화·다음 턴 힌트."""
    if not dialogue_learning_enabled() or memory_mgr is None:
        return
    u = (user_text or "").strip()
    a = (assistant_text or "").strip()
    if len(u) + len(a) < 12:
        return
    try:
        from hwido_learning_cycle import build_integration_note

        note = build_integration_note(u, a)
        if note:
            memory_mgr.set_system_kv("hwido_last_lesson", note[:220])
    except Exception:
        pass

    def _bg() -> None:
        try:
            from hwido_learning_policy import holistic_self_formation_enabled

            if holistic_self_formation_enabled():
                sig = memory_mgr.ingest_new_corpus_into_self_evolution()
                if sig:
                    logger.debug("[DialogueLearn] self_evolution: %s", sig[:80])
        except Exception as e:
            logger.debug("[DialogueLearn] self_evolution: %s", e)
    try:
        threading.Thread(target=_bg, daemon=True, name="DialogueInternalize").start()
    except Exception:
        pass
