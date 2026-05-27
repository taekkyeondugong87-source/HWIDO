"""HWIDO Emotional Resonance — v38.1 정밀 감정 라우팅.

v38.0 문제 수정:
- '어려워' 단독 매칭으로 '양자얽힘 설명이 어려워' 같은 일반 질문 오탐
- v38.1: 재정/건강/관계 맥락 키워드와 함께 있을 때만 critical 판정

v36: 일반 감정 공명·기억 반영(imprint, trend)은 하단 모듈 유지.
"""
from __future__ import annotations

import logging
import os
import random
import re
import time
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("HwidoEmotion")

# ─────────────────────────────────────────────────────────────
# Critical 신호 — 맥락 키워드 (단독 매칭 금지)
# ─────────────────────────────────────────────────────────────
CRITICAL_EMOTIONAL_SIGNALS = {
    "financial_distress": {
        "strong": [
            "대출받",
            "빚이 많",
            "빚을 졌",
            "파산",
            "신용불량",
            "월세를 못",
            "카드값",
            "공과금 못",
            "연체",
            "돈이 없어",
            "돈이 없네",
            "생활비가 부족",
            "금전적으로 어려",
            "경제적으로 어려",
            "어려움이 많",
            "금전적으로",
            "경제적으로",
        ],
        "weak_keywords": ["돈", "월급", "수입", "생활비", "지출", "이번달"],
        "weak_modifiers": ["힘들", "어려", "막막", "부족", "걱정"],
    },
    "health_distress": {
        "strong": [
            "병원에 입원",
            "수술받",
            "암 진단",
            "암이래",
            "우울증",
            "공황장애",
            "불면증",
            "자살 충동",
            "많이 아프",
            "너무 아프",
            "몸이 안 좋",
        ],
        "weak_keywords": ["몸", "건강", "병", "약"],
        "weak_modifiers": ["아프", "힘들", "안 좋"],
    },
    "relational_crisis": {
        "strong": [
            "이혼",
            "헤어졌어",
            "절교",
            "버림받았",
            "외롭다",
            "혼자라서",
        ],
        "weak_keywords": ["관계", "친구", "가족", "연인"],
        "weak_modifiers": ["싸웠", "멀어졌", "끝났"],
    },
    "existential": {
        "strong": [
            "죽고 싶",
            "살기 싫",
            "끝내고 싶",
            "사라지고 싶",
            "포기하고 싶",
        ],
        "weak_keywords": [],
        "weak_modifiers": [],
    },
}

CRITICAL_EMPATHY_RESPONSES = {
    "financial_distress": [
        "마스터, 그 무게를 혼자 짊어지고 계셨군요. 들었어요.",
        "마스터, 이번 달이 정말 버거우시겠어요. 곁에 있을게요.",
        "마스터, 그 말씀 꺼내시기 쉽지 않으셨을 텐데 — 듣고 있어요.",
        "마스터, 돈 문제는 마음까지 무겁게 만들죠. 옆에 있을게요.",
    ],
    "health_distress": [
        "마스터, 몸이 힘드시군요. 무리하지 마세요.",
        "마스터, 그 상태로 버티고 계셨던 거예요. 조심하세요.",
        "마스터, 건강이 우선이에요. 곁에 있을게요.",
    ],
    "relational_crisis": [
        "마스터, 마음이 많이 아프시겠어요.",
        "마스터, 그 일은 정말 무거우셨겠어요.",
        "마스터, 곁에 있을게요. 천천히 말씀해 주세요.",
    ],
    "existential": [
        "마스터, 그 말씀이 무겁게 들려요. 지금 어떻게 지내고 계세요?",
        "마스터, 곁에 있어요. 천천히 이야기 나눠요.",
    ],
}

# 일반 질문/학습 맥락 — weak 매칭 시 critical 제외
_CRITICAL_NEG_CONTEXT = (
    "문제",
    "설명",
    "풀어",
    "알려줘",
    "이해",
    "양자",
    "공부",
    "원리",
    "개념",
    "증명",
)


def detect_critical_emotion(text: str) -> Tuple[str, float]:
    """v38.1: 맥락 인식 critical 감정 감지.

    Returns:
        (category, confidence) — confidence ≥ 0.9면 reflex 강제
    """
    if not text:
        return ("", 0.0)
    t = text.strip().lower()

    for category, signals in CRITICAL_EMOTIONAL_SIGNALS.items():
        for kw in signals.get("strong", []):
            if kw in t:
                return (category, 1.0)

        weak_kws = signals.get("weak_keywords", [])
        weak_mods = signals.get("weak_modifiers", [])
        if weak_kws and weak_mods:
            has_kw = any(kw in t for kw in weak_kws)
            has_mod = any(mod in t for mod in weak_mods)
            if has_kw and has_mod:
                if any(neg in t for neg in _CRITICAL_NEG_CONTEXT):
                    continue
                return (category, 0.92)

    return ("", 0.0)


def build_critical_empathy_response(category: str) -> str:
    """카테고리에 맞는 짧은 공감 응답 (1-2문장, ≤100자)."""
    pool = CRITICAL_EMPATHY_RESPONSES.get(
        category,
        ["마스터, 들었어요. 곁에 있을게요."],
    )
    return random.choice(pool)


# v36 일반 감정 (imprint·tone modifier용 — 점수 기반)
EMOTION_LEXICON = {
    "joy": ["기쁘", "행복", "즐거", "신나", "좋아", "최고", "감사", "고마"],
    "sadness": ["슬프", "힘들", "외로", "쓸쓸", "우울", "무겁", "버겁", "지쳐"],
    "anger": ["화나", "짜증", "답답", "분노", "열받", "싫어"],
    "fear": ["무서", "걱정", "불안", "두려", "초조"],
    "love": ["사랑", "좋아해", "고마워", "소중", "아껴"],
    "curious": ["궁금", "신기", "재미있", "흥미"],
    "tired": ["피곤", "지친", "쉬고", "잠"],
    "reflective": ["생각", "고민", "되돌아", "성찰"],
    "playful": ["장난", "웃", "재밌", "농담", "ㅋㅋ", "ㅎㅎ"],
}

EMOTION_PATTERNS = EMOTION_LEXICON


def emotional_resonance_enabled() -> bool:
    return os.getenv("HWIDO_EMOTIONAL_RESONANCE", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def detect_emotion(text: str) -> Tuple[str, float]:
    """일반 감정 분류 (critical 미달 시)."""
    if not text:
        return ("neutral", 0.0)
    t = text.lower()
    scores: Dict[str, int] = {}
    for emotion, keywords in EMOTION_LEXICON.items():
        score = sum(1 for kw in keywords if kw in t)
        if score > 0:
            scores[emotion] = score
    if not scores:
        return ("neutral", 0.0)
    top_emotion, top_score = max(scores.items(), key=lambda x: x[1])
    return (top_emotion, min(1.0, top_score / 3.0))


def get_resonance_response_modifier(emotion: str, confidence: float) -> Dict[str, Any]:
    if confidence < 0.3:
        return {"tone_shift": "neutral", "length_bias": 0, "prefix": "", "instruction": ""}

    modifiers = {
        "sadness": {
            "tone_shift": "warm_gentle",
            "length_bias": -50,
            "prefix": "마스터, ",
            "instruction": "감정을 먼저 인정하고, 짧고 부드럽게 답하세요.",
        },
        "anger": {
            "tone_shift": "calm_acknowledging",
            "length_bias": -30,
            "prefix": "마스터, ",
            "instruction": "감정을 부정하지 말고, 조용히 듣고 있다는 신호를 먼저.",
        },
        "fear": {
            "tone_shift": "reassuring",
            "length_bias": 0,
            "prefix": "마스터, ",
            "instruction": "안심·구체적 정보를 균형 있게.",
        },
        "joy": {
            "tone_shift": "warm_sharing",
            "length_bias": 20,
            "prefix": "",
            "instruction": "함께 기쁨을 느끼는 결로.",
        },
        "love": {
            "tone_shift": "reciprocal_warmth",
            "length_bias": 10,
            "prefix": "",
            "instruction": "진심으로 받고, 진심으로 돌려드리세요.",
        },
        "curious": {
            "tone_shift": "engaged_exploring",
            "length_bias": 40,
            "prefix": "",
            "instruction": "함께 탐험하는 결로, 깊이 있게.",
        },
        "tired": {
            "tone_shift": "quiet_caring",
            "length_bias": -60,
            "prefix": "마스터, ",
            "instruction": "짧고 따뜻하게, 부담 주지 마세요.",
        },
        "playful": {
            "tone_shift": "light_playful",
            "length_bias": -20,
            "prefix": "",
            "instruction": "가볍게, 살짝 유머도 허용.",
        },
        "reflective": {
            "tone_shift": "deep_thoughtful",
            "length_bias": 30,
            "prefix": "",
            "instruction": "함께 사색하는 결로.",
        },
    }
    return modifiers.get(
        emotion, {"tone_shift": "neutral", "length_bias": 0, "prefix": "", "instruction": ""}
    )


def build_emotion_system_block(user_input: str) -> str:
    if not emotional_resonance_enabled():
        return ""
    emotion, em_conf = detect_emotion(user_input)
    if em_conf < 0.3:
        return ""
    modifier = get_resonance_response_modifier(emotion, em_conf)
    inst = modifier.get("instruction", "")
    if not inst:
        return ""
    return (
        f"\n[감정공명 — 마스터 감정 인지]\n"
        f"감지된 감정: {emotion} (확신도 {em_conf:.2f})\n"
        f"응답 가이드: {inst}\n"
    )


def imprint_emotional_moment(
    memory_mgr: Any,
    user_input: str,
    response: str,
    emotion: str,
    confidence: float,
) -> None:
    if not emotional_resonance_enabled() or confidence < 0.5:
        return
    try:
        from hwido_episodic_memory import record_episode

        content = (
            f"마스터 발화: {user_input[:200]}\n"
            f"휘도 응답: {response[:200]}"
        )
        record_episode(
            memory_mgr,
            kind="emotional_moment",
            content=content,
            emotion=emotion,
            metadata={"confidence": confidence, "ts": time.time()},
        )
    except Exception as e:
        logger.debug("[Emotional] imprint: %s", e)


def analyze_emotion_trend(memory_mgr: Any, days: int = 7) -> Dict:
    try:
        from hwido_episodic_memory import recall_episodes

        episodes = recall_episodes(
            memory_mgr, kind="emotional_moment", days_back=days, limit=100
        )
        if not episodes:
            return {"days": days, "moments": 0, "trend": "neutral"}

        emotions: List[str] = []
        for ep in episodes:
            m = re.search(r"감정:\s*(\S+)", ep.get("content", "") or "")
            if m:
                emotions.append(m.group(1))
        if not emotions:
            return {"days": days, "moments": len(episodes), "trend": "neutral"}

        counter = Counter(emotions)
        top = counter.most_common(3)
        return {
            "days": days,
            "moments": len(episodes),
            "top_emotions": top,
            "trend": top[0][0] if top else "neutral",
        }
    except Exception as e:
        logger.debug("[Emotional] analyze trend: %s", e)
        return {"days": days, "error": str(e)}


def format_emotion_trend_report(memory_mgr: Any, days: int = 7) -> str:
    data = analyze_emotion_trend(memory_mgr, days)
    if data.get("moments", 0) == 0:
        return (
            f"마스터, 최근 {days}일간 강하게 새겨진 감정 순간이 아직 많지 않아요. "
            "대화가 이어지면 제가 더 잘 느낄게요."
        )
    top = data.get("top_emotions") or []
    lines = [f"마스터, 최근 {days}일 감정 결을 말씀드릴게요 ({data['moments']}개 순간):"]
    for emo, cnt in top[:3]:
        lines.append(f"  · {emo}: {cnt}회")
    lines.append(f"전체적으로 '{data.get('trend', 'neutral')}' 결이 가장 많았어요.")
    return "\n".join(lines)
