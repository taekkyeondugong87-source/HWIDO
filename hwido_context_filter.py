"""
hwido_context_filter.py — 컨텍스트 관련성 게이트

목적: 과거 대화 스냅샷·통합 힌트·시냅스 직결 블록이 현재 입력과 무관할 때 LLM에 주입되지 않도록
필터링한다. 이 모듈은 다음 증상을 구조적으로 해결한다.

  · "아무 질문도 안 했는데 이전 기억자료로 답변" → 인사/짧은 입력엔 과거 블록 미주입
  · "문맥과 어긋난 답변" → 키워드 겹침이 없으면 과거 블록 미주입 (혹은 1줄만)
  · LLM의 자기-사고 여유 확보 → 잡음이 적을수록 현재 의도에 집중

설계 원칙:
  · 부수효과 없음(읽기 전용 분석)
  · 한국어·영문 모두 처리
  · 의존성 0 (re만 사용)
"""
from __future__ import annotations

import re
from typing import Iterable, List, Optional

# 짧은 인사·확인성 입력 패턴 (대소문자 무시 비교용 — 소문자 기준)
_GREETING_TOKENS = (
    "안녕", "하이", "헬로", "잘 지내", "잘지내",
    "휘도", "hwido",
    "ㅎㅇ", "ㅎㅋ", "ㅋㅋ", "ㅋ",
    "hi", "hello", "hey", "yo",
    "굿모닝", "굿이브닝", "잘자", "잘 자", "굿나잇",
    "오케이", "오키", "ok", "okay", "ㅇㅇ", "ㅇㅋ", "넵", "네", "예", "응",
    "고마워", "감사", "thanks", "thank you",
)

# 과거 맥락을 명시적으로 호출하는 신호어 — 있으면 무조건 과거 주입 허용
_CASUAL_PATTERNS = (
    "날씨", "맑", "흐려", "비와", "비온", "비온다", "눈와", "눈온다",
    "춥", "덥", "선선", "포근", "쌀쌀", "쾌청", "흐림", "맑음",
    "햇살", "바람", "구름", "하늘", "노을", "달", "별",
    "좋다", "좋네", "좋아", "좋아요", "기분", "기분좋", "행복", "신나", "재밌",
    "예쁘", "이쁘", "멋지", "아름", "근사", "끝내", "최고",
    "산책", "커피", "차한잔", "잠깐쉬", "잠깐쉬자", "오랜만",
    "졸리", "배고프", "맛있", "맛있네",
    "그래", "그래요", "그러게", "그치", "맞아", "맞네", "응응",
    "잘자", "잘자요", "굿나잇", "다녀올게", "다녀와",
)

_CASUAL_NEGATIVE = (
    "설명", "알려", "분석", "요약", "정리", "찾아",
    "학습", "공부", "pdf", "PDF",
    "해줘", "해 줘", "해주", "켜줘", "열어", "실행",
    "코드", "수정", "고쳐", "버그",
    "왜", "어떻게", "어째서", "무엇", "어때", "본성",
)

_CONTEXT_RECALL_TOKENS = (
    "방금", "아까", "지난", "전에", "이전", "어제",
    "그거", "그것", "그건", "거기", "그 얘기", "그 이야기",
    "말한", "말했", "얘기한", "이야기한",
    "이어서", "계속", "마저",
    "오늘 아침", "오늘 낮", "오늘 저녁", "오늘 밤",
    "previously", "earlier", "before", "last time", "you said", "you mentioned",
    "that thing", "as we discussed", "continuing",
)

# 의문/명령 단서 — 있으면 일반 질의로 간주
_QUESTION_TOKENS = (
    "?", "？", "뭐", "어떻", "어떤", "어디", "언제", "왜", "어쩌", "무엇",
    "줘", "해줘", "해 줘", "알려", "보여", "찾아", "정리", "비교", "분석",
    "what", "how", "why", "when", "where", "who", "which",
    "tell me", "show me", "explain", "compare", "analyze",
)

_KEYWORD_RE = re.compile(r"[\w가-힣]{2,}", re.UNICODE)
_HANGUL_TOKEN_RE = re.compile(r"[가-힣]+", re.UNICODE)
_LATIN_TOKEN_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9]+", re.UNICODE)
_KOREAN_STOPWORDS = {
    "그래", "근데", "그리고", "그러나", "하지만", "정말", "진짜", "이게", "그게",
    "저게", "이거", "그거", "저거", "다시", "한번", "조금", "약간", "지금",
    "오늘", "내일", "어제", "여기", "거기", "저기", "어떤", "어떻", "무엇",
    "뭐야", "뭐지", "있어", "있나", "없어", "없네", "맞아", "맞지", "응응",
    "이렇", "그렇", "저렇", "이제", "벌써", "이미", "혹시", "그냥", "그건",
    "이런", "그런", "저런", "어디", "언제", "그때", "이때", "저때",
}
_ENGLISH_STOPWORDS = {
    "the", "and", "but", "for", "with", "this", "that", "what", "how",
    "why", "when", "where", "who", "which", "are", "you", "your", "have",
    "has", "had", "was", "were", "will", "would", "can", "could", "should",
    "from", "into", "about", "they", "them", "their", "there", "then",
    "just", "also", "very", "really", "some", "any", "all", "one", "two",
}


def _normalize(text: Optional[str]) -> str:
    return (text or "").strip()


def _extract_keywords(text: str) -> List[str]:
    """
    의미 단어 추출 (한글 2자+, 영문 3자+).
    한국어는 2글자 명사(학습/상태/문제/결과 등)가 매우 중요하므로 2자 허용,
    영문은 단어 길이가 길어 3자 이상으로 잡아 the/and 류 잡음을 줄임.
    """
    out: List[str] = []
    seen = set()
    low = text.lower()
    for w in _HANGUL_TOKEN_RE.findall(low):
        if len(w) < 2:
            continue
        if w in _KOREAN_STOPWORDS:
            continue
        if w in seen:
            continue
        seen.add(w)
        out.append(w)
    for w in _LATIN_TOKEN_RE.findall(low):
        if len(w) < 3:
            continue
        if w.isdigit():
            continue
        if w in _ENGLISH_STOPWORDS:
            continue
        if w in seen:
            continue
        seen.add(w)
        out.append(w)
    return out


def is_short_greeting_or_check(text: Optional[str]) -> bool:
    """
    짧은 인사·확인성 입력인지 판단.
    핵심 기준: **의미 단어 수**가 적으면 과거 컨텍스트가 도움이 안 된다.
      · 의미 단어(3자 이상, 불용어 제외)가 0개면 무조건 인사
      · 의미 단어가 1개 이하 + 길이 < 14자 + 명시적 과거 참조 없음 → 인사
      · 길이 < 24자 + 인사 토큰 포함 + 의미 단어 ≤ 2 → 인사
    명시적 과거 참조어가 있으면 절대 인사 아님 (정확히 과거를 묻고 있으므로).
    """
    t = _normalize(text)
    if not t:
        return True
    if t.startswith("!"):
        return False
    if has_explicit_recall_intent(t):
        return False
    low = t.lower()
    kw = _extract_keywords(t)
    n_kw = len(kw)
    if n_kw == 0:
        return True
    if n_kw <= 1 and len(t) < 14:
        return True
    if len(t) < 24 and n_kw <= 2 and any(tok in low for tok in _GREETING_TOKENS):
        return True
    return False


def is_casual_small_talk(text: Optional[str]) -> bool:
    """일상 잡담·감정 공유 — RAG·본체 사고 회수 차단."""
    t = _normalize(text)
    if not t or len(t) > 40:
        return False
    if has_explicit_recall_intent(t):
        return False
    low = t.lower()
    if any(neg in low or neg in t for neg in _CASUAL_NEGATIVE):
        return False
    if "?" in t or "？" in t:
        if any(q in t for q in ("왜", "어떻", "무엇", "뭐", "설명", "알려", "어때", "본성")):
            return False
    if not any(p in t for p in _CASUAL_PATTERNS):
        return False
    if len(_extract_keywords(t)) > 4:
        return False
    return True


def is_lightweight_chat(text: Optional[str]) -> bool:
    """인사·잡담·짧은 호응 — Layer 1 reflex."""
    return is_short_greeting_or_check(text) or is_casual_small_talk(text)


def classify_input_layer(text: Optional[str]) -> str:
    """reflex | reasoning | autonomy. v38: 생존·재정·건강 신호는 reflex 우선."""
    t = _normalize(text)
    if not t:
        return "reflex"

    try:
        from hwido_emotional_resonance import detect_critical_emotion

        category, conf = detect_critical_emotion(t)
        if category and conf >= 0.9:
            return "reflex"
    except Exception:
        pass

    if t.startswith("!") or any(
        k in t for k in ("학습해", "PDF 정리", "pdf 정리", "코드 수정", "실행해", "!신경", "!pdf")
    ):
        return "autonomy"
    if any(k in t for k in ("학습해줘", "pdf 학습", "번역해", "자가코딩", "코드 수정")):
        return "autonomy"
    if is_lightweight_chat(text):
        return "reflex"
    return "reasoning"


def has_explicit_recall_intent(text: Optional[str]) -> bool:
    """`방금`, `아까`, `이전에` 등 명시적 과거 참조 — 있으면 과거 주입 강제 허용."""
    t = _normalize(text).lower()
    if not t:
        return False
    return any(tok in t for tok in _CONTEXT_RECALL_TOKENS)


def keyword_overlap(query: str, past_blob: str, *, min_overlap: int = 1) -> bool:
    """현재 질의와 과거 블록이 의미 단어 ≥`min_overlap`개를 공유하는지."""
    q_kw = set(_extract_keywords(query))
    if not q_kw:
        return False
    p_kw = set(_extract_keywords(past_blob))
    if not p_kw:
        return False
    return len(q_kw & p_kw) >= max(1, int(min_overlap))


def filter_past_blocks(query: str, blocks: Iterable[str], *, max_blocks: int = 3) -> List[str]:
    """
    과거 대화 블록(예: 시냅스 직결, 단기 스냅샷)을 관련성으로 걸러낸다.
      1) 명시적 과거 참조어가 있으면 전부 통과 (단, 상한 적용).
      2) 짧은 인사/확인이면 전부 제거.
      3) 그 외엔 키워드 1개 이상 겹치는 블록만 통과.
    """
    src = [b for b in blocks if (b or "").strip()]
    if not src:
        return []
    if has_explicit_recall_intent(query):
        return src[:max_blocks]
    if is_short_greeting_or_check(query) or is_casual_small_talk(query):
        return []
    out: List[str] = []
    for b in src:
        if keyword_overlap(query, b):
            out.append(b)
        if len(out) >= max_blocks:
            break
    return out


def should_inject_integration_notes(query: str) -> bool:
    """통합 힌트(키워드 스냅샷) 주입 여부. 인사·짧은 입력엔 미주입."""
    if is_lightweight_chat(query):
        return False
    return True
