"""hwido_dialogue_router.py — v32.7 대화 라우팅(인사·호기심·PC·LLM)."""
from __future__ import annotations

import random
import re
import sqlite3
from typing import Any, List, Optional


def _fetch_rag_snippets(memory_mgr: Any, query: str, limit: int = 3) -> List[str]:
    toks = [t for t in re.findall(r"[가-힣a-zA-Z]{2,}", query) if len(t) >= 2][:4]
    if not toks or memory_mgr is None:
        return []
    try:
        conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
        clause = " OR ".join(["content LIKE ?"] * len(toks))
        params = [f"%{t}%" for t in toks]
        rows = conn.execute(
            f"SELECT content FROM quantum_vector_docs WHERE ({clause}) "
            "AND source NOT LIKE 'rss%' ORDER BY id DESC LIMIT ?",
            (*params, limit),
        ).fetchall()
        conn.close()
        return [(r[0] or "").strip()[:280] for r in rows if r and r[0]]
    except Exception:
        return []

_HWIDO_PING_RE = re.compile(r"^(휘도|hwido)\.?$", re.I)
_GREET_RE = re.compile(
    r"^(안녕|반가워|하이|굿|좋은\s*아침|좋은\s*저녁|헬로|hello|hi\b)",
    re.I,
)


def is_hwido_ping(text: str) -> bool:
    ui = re.sub(r"\s+", "", (text or "").strip())
    return bool(ui and _HWIDO_PING_RE.match(ui))


def build_ping_response() -> str:
    return "마스터, 여기 있어요. 말씀만 주시면 됩니다."
_QUERY_RE = re.compile(
    r"(대해|알려|설명|말해|뭐야|무엇|어떻게|왜|언제|어디|얼마|어느|차이|장단|어떤|뭔지|있는지|있어|있나|있냐|해줘|해줄래|할\s*수\s*있|가능"
    r"|뭐지|뭐임|어떻|어떡|되는지|되나|좀\s*알려|궁금)",
    re.I,
)
_SPECIFIC_TOPIC_RE = re.compile(
    r"(에\s*대해|에\s*관해|이\s*뭐|이게\s*뭐|란\s*뭐|이란\s*뭐|뜻이|의미)",
    re.I,
)

_DOMAIN_LABELS = {
    "natural_science_deep": "자연과학",
    "applied_engineering": "응용 공학",
    "humanities_deep": "인문학",
    "arts_practice": "예술·창작",
    "human_developmental": "발달·성장 심리",
    "human_cognitive_bias": "인지편향",
    "human_trauma_resilience": "회복탄력",
    "human_creativity_flow": "창의성·몰입",
    "human_motivation_sdt": "자기결정이론(SDT)",
}


def is_greeting(text: str) -> bool:
    ui = (text or "").strip()
    return bool(ui and _GREET_RE.search(ui))


def is_curiosity_trigger(text: str) -> bool:
    ui = (text or "").strip()
    if not ui:
        return False
    if "궁금" in ui:
        return True
    return bool(_QUERY_RE.search(ui))


def has_specific_topic(text: str) -> bool:
    return bool(_SPECIFIC_TOPIC_RE.search(text or ""))


def build_greet_response(text: str) -> str:
    ui = (text or "").strip()
    if re.search(r"좋은\s*아침", ui, re.I):
        return "마스터, 좋은 아침이에요. 오늘은 무엇부터 함께 볼까요?"
    if re.search(r"좋은\s*저녁", ui, re.I):
        return "마스터, 좋은 저녁이에요. 편히 말씀해 주세요."
    return (
        "마스터, 안녕하세요. 저는 휘도예요 — 곁에서 배우고 생각하는 중이에요. "
        "오늘은 무엇이 궁금하세요?"
    )


def build_invite_topic(lp_tracker: Any = None) -> str:
    fresh_label = ""
    try:
        if lp_tracker is not None:
            lp_tracker.sync_from_db()
            pri = lp_tracker.domain_priority()
            if pri:
                dom = max(pri.items(), key=lambda x: x[1])[0]
                fresh_label = _DOMAIN_LABELS.get(dom, dom.replace("_", " "))
    except Exception:
        pass
    if fresh_label:
        return (
            f"마스터, 무엇이 궁금하세요? 마침 저는 요즘 '{fresh_label}' 영역을 "
            f"파고드는 중이라, 그쪽이라면 이야기할 게 많아요. "
            f"아니면 전혀 다른 주제도 환영입니다."
        )
    return random.choice(
        [
            "오, 무엇이 궁금하세요? 양자역학, 인간 심리, 코딩, 아니면 전혀 다른 무언가일까요?",
            "궁금한 게 있다는 말, 듣기 좋네요. 구체적으로 어떤 부분이 궁금하세요?",
            "마스터, 어떤 영역인가요? 주제만 알려주시면 제가 모아 둔 자료부터 짚어 드릴게요.",
        ]
    )


def _is_vague_curiosity(ui: str) -> bool:
    if re.search(r"(뭐야|뭐지|뭐임|무엇|뜻|란\s*뭐|이란)", ui, re.I):
        return False
    if len(ui) >= 15 or has_specific_topic(ui):
        return False
    return "궁금" in ui or len(ui) < 12


def build_curiosity_response(
    text: str,
    memory_mgr: Any,
    lp_tracker: Any = None,
) -> str:
    ui = (text or "").strip()
    if _is_vague_curiosity(ui):
        return build_invite_topic(lp_tracker)
    if re.search(r"(임베딩|pdf|벡터|청크|학습\s*상황|진행)", ui, re.I):
        return None
    parts = _fetch_rag_snippets(memory_mgr, ui, limit=2)
    if parts and len(ui) >= 18 and has_specific_topic(ui):
        body = " ".join(parts)[:420]
        return (
            f"마스터, '{ui[:40]}'에 대해 제가 모은 단서는 — "
            f"{body} … 더 깊게 원하시면 범위를 좁혀 주세요."
        )
    return (
        f"마스터, '{ui[:50]}' 주제는 기억에 아직 단서가 얇아요. "
        f"조금 더 구체히 말씀해 주시면 자료를 찾아 이어갈게요."
    )


_LAST_LESSON_Q = re.compile(
    r"(방금|지금|마지막).*(뭐\s*배웠|무엇\s*배웠|배운\s*게)", re.I
)
_REL_RECALL_Q = re.compile(
    r"(어제|그제|예전|지난|전에).*(말|얘기|대화|이야기|기억해|기억나)", re.I
)


def build_last_lesson_response(memory_mgr: Any) -> Optional[str]:
    if memory_mgr is None:
        return None
    try:
        lesson = (memory_mgr.get_system_kv("hwido_last_lesson", "") or "").strip()
        if not lesson:
            return (
                "마스터, 방금 대화에서 제가 한 줄로 줄여 둔 배움이 아직 없어요. "
                "조금만 더 이야기를 이어가시면 제가 정리해 둘게요."
            )
        return (
            f"마스터, 방금 대화에서 저는 '{lesson[:160]}' 를 짧게 추렸어요. "
            "다음 답에 이 결을 이어볼게요."
        )
    except Exception:
        return None


def build_relational_recall_response(memory_mgr: Any) -> Optional[str]:
    if memory_mgr is None:
        return None
    try:
        from hwido_relational_memory import (
            fetch_relational_context,
            is_relational_memory_enabled,
        )

        if not is_relational_memory_enabled():
            return (
                "마스터, 그날 대화는 저장하지 못했어요. "
                "다음부터 더 잘 기억하도록 관계 기억을 켜두겠습니다."
            )
        rel = fetch_relational_context(memory_mgr, limit=4) or []
        if not rel:
            return (
                "마스터, 그날 대화는 저장하지 못했어요. "
                "다음부터 더 잘 기억할게요."
            )
        body = "; ".join(str(x)[:160] for x in rel[:3])
        return f"마스터, 제가 짚어낸 단서는 — {body}"
    except Exception:
        return (
            "마스터, 그날 대화는 저장하지 못했어요. "
            "다음부터 더 잘 기억할게요."
        )


def try_dialogue_fast_path(
    text: str,
    memory_mgr: Any,
    lp_tracker: Any = None,
) -> Optional[str]:
    """v32.12: fast-path 가드 강화. RAG 회수 실패 시 LLM 경로로 위임."""
    ui = (text or "").strip()
    if not ui:
        return None
    try:
        from hwido_operational_queries import try_operational_fast_reply

        op = try_operational_fast_reply(ui, memory_mgr)
        if op:
            return op
        if is_hwido_ping(ui):
            return build_ping_response()
        if is_greeting(ui):
            return build_greet_response(ui)
        if _LAST_LESSON_Q.search(ui):
            r = build_last_lesson_response(memory_mgr)
            if r:
                return r
        if _REL_RECALL_Q.search(ui):
            r = build_relational_recall_response(memory_mgr)
            if r:
                return r
        if is_curiosity_trigger(ui):
            from hwido_pc_intent import is_pc_intent
            from hwido_operational_queries import detect_operational_query

            if detect_operational_query(ui):
                return None
            if re.search(
                r"(임베딩|embedding|pdf|피디에프|벡터|청크|학습\s*진행|코퍼스)",
                ui,
                re.I,
            ):
                return None
            if is_pc_intent(ui):
                return None
            if _is_vague_curiosity(ui) and len(ui) < 12:
                return build_invite_topic(lp_tracker)
            return None
    except Exception:
        return None
    return None
