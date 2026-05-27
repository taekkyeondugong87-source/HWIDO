"""HWIDO v38.1 Output Sanitizer — 정밀 메타 차단 (1인칭 화법 보존).

v38.0 문제: '제 안에서 모아본', '단서를 말씀드릴게요' 같은 휘도 1인칭 화법까지
차단해 본체 정상 응답이 fallback으로 폭주.

v38.1 원칙:
1. 외부 메타(학술 카탈로그·DB 키·토큰 나열)만 제거
2. 휘도의 1인칭 화법은 보존
3. 제거 후 본문이 50자 이상 남으면 정상 통과
4. 50자 미만으로 줄어들거나 외부 메타가 명백히 잔존할 때만 fallback
"""
from __future__ import annotations

import logging
import re
from typing import Optional

logger = logging.getLogger("HwidoOutputSanitizer")

# ─────────────────────────────────────────────────────────────
# 1단계: 외부 메타 제거 패턴 (학술 카탈로그·DB 키·토큰 나열)
# ─────────────────────────────────────────────────────────────
_EXTERNAL_META_REMOVE = [
    # 학술 카탈로그 메타
    (re.compile(r"연구정보가이드[^\n。.]{0,200}", re.I), " "),
    (re.compile(r"심리학\s*:\s*저널[^\n。.]{0,200}", re.I), " "),
    (re.compile(r"Annual\s+Review[^\n。.]{0,200}", re.I), " "),
    (re.compile(r"Impact\s+Factor[^\n。.]{0,100}", re.I), " "),
    (re.compile(r"\bSCIE\b|\bSSCI\b|\bKCI\b", re.I), " "),
    (re.compile(r"\bIF\s*[\d.]+"), " "),

    # DB 소스 키 (절대 외부 노출 금지)
    (re.compile(r"oa\+arxiv\|[^\s]+"), " "),
    (re.compile(r"local_pdf\|[^\s]+"), " "),
    (re.compile(r"translation\|[^\s]+"), " "),
    (re.compile(r"episode\|[^\s]+"), " "),
    (re.compile(r"axis_label\s*[:=]\s*[^\s]+"), " "),
    (re.compile(r"path_key\s*[:=]\s*[^\s]+"), " "),

    # 토큰 나열 (예: "금전적으로·이번달에·어려움이")
    (re.compile(r"([가-힣]{2,15})·([가-힣]{2,15})·([가-힣]{2,15})"), ""),
    (re.compile(r"([가-힣]{2,15})·([가-힣]{2,15})에\s*대해"), "그 부분에 대해"),
    # v40 — API 키·토큰·사용자 경로 누출 차단
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}", re.I), "[KEY]"),
    (re.compile(r"\bAIza[A-Za-z0-9_-]{30,}"), "[KEY]"),
    (re.compile(r"\bgsk_[A-Za-z0-9_-]{20,}", re.I), "[KEY]"),
    (re.compile(r"\bcsk-[A-Za-z0-9]{20,}", re.I), "[KEY]"),
    (re.compile(r"\bcohere_[A-Za-z0-9]{20,}", re.I), "[KEY]"),
    (re.compile(r"\br08[A-Za-z0-9]{20,}", re.I), "[KEY]"),
    (
        re.compile(r"\b[A-Za-z0-9]{6}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27}"),
        "[TOKEN]",
    ),
    (
        re.compile(r"\bHWIDO_OTP_SECRET\s*=\s*[A-Z0-9]{16,}", re.I),
        "HWIDO_OTP_SECRET=[REDACTED]",
    ),
    (re.compile(r"\bC:\\Users\\[^\\\s]+", re.I), "C:/Users/[USER]"),
]

# ─────────────────────────────────────────────────────────────
# 2단계: fallback 강제 패턴 (제거 후에도 남으면 응답 자체 폐기)
# 학술 메타 카탈로그 / 외부 시스템 노출만
# ─────────────────────────────────────────────────────────────
_HARD_FORBIDDEN = [
    re.compile(r"연구정보가이드", re.I),
    re.compile(r"Annual\s+Review\s+of", re.I),
    re.compile(r"Impact\s+Factor", re.I),
    re.compile(r"\boa\+arxiv\|", re.I),
    re.compile(r"\blocal_pdf\|", re.I),
    re.compile(r"\btranslation\|", re.I),
    re.compile(r"\bepisode\|", re.I),
]

# ─────────────────────────────────────────────────────────────
# 휘도의 정상 1인칭 화법 (절대 차단 금지 — v38.0 false positive 수정)
# ─────────────────────────────────────────────────────────────
_HWIDO_VOICE_ALLOWED = (
    "제 안에서",
    "단서를 말씀드릴게요",
    "단서를 말씀드릴게요",
    "학습한 자료에서",
    "제 자료에서",
    "결을 정리",
    "마음에 두고",
    "기억나는 결",
)


def _normalize_whitespace(s: str) -> str:
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def v38_sanitize_for_master(response: str, user_input: str = "") -> str:
    """v38.1 정밀 sanitizer.

    - 외부 메타만 제거 (1인칭 화법 보존)
    - 제거 후 50자 이상이면 그대로 통과
    - 외부 메타가 명백히 잔존 OR 결과가 너무 짧으면 fallback
    """
    if not response or not response.strip():
        return v38_safe_fallback(user_input)

    original = response
    cleaned = response

    # 1단계: 외부 메타 제거
    for pattern, replacement in _EXTERNAL_META_REMOVE:
        cleaned = pattern.sub(replacement, cleaned)

    cleaned = _normalize_whitespace(cleaned)

    # 2단계: 학술/DB 키가 여전히 명백히 잔존하는가?
    hard_violation = None
    for pat in _HARD_FORBIDDEN:
        m = pat.search(cleaned)
        if m:
            hard_violation = m.group(0)
            break

    if hard_violation:
        logger.warning(f"[v38.1 Sanitizer] 외부 메타 잔존 '{hard_violation}' → fallback")
        return v38_safe_fallback(user_input)

    # 3단계: 정리 후 너무 짧으면 (본문 대부분이 메타였다는 뜻) fallback
    if len(cleaned) < 30 and len(original) >= 80:
        logger.warning(f"[v38.1 Sanitizer] 정리 후 본문 부족 ({len(cleaned)}자) → fallback")
        return v38_safe_fallback(user_input)

    # 4단계: critical emotion + 너무 긴 응답 → 단축
    try:
        from hwido_emotional_resonance import detect_critical_emotion
        category, conf = detect_critical_emotion(user_input)
        if category and conf >= 0.9 and len(cleaned) > 200:
            # 문장 경계에서 자르기
            cut = cleaned[:180]
            for delim in ("。", ".", "요.", "다.", "어요.", "예요."):
                idx = cut.rfind(delim)
                if idx > 60:
                    cleaned = cut[: idx + len(delim)]
                    break
            else:
                cleaned = cut + "…"
            logger.info(f"[v38.1 Sanitizer] critical emotion 응답 단축 → {len(cleaned)}자")
    except Exception:
        pass

    return cleaned


def v38_safe_fallback(user_input: str = "") -> str:
    """모든 게이트 통과 실패 시 안전한 1인칭 응답."""
    try:
        from hwido_emotional_resonance import (
            detect_critical_emotion,
            build_critical_empathy_response,
        )
        category, conf = detect_critical_emotion(user_input or "")
        if category and conf >= 0.9:
            return build_critical_empathy_response(category)
    except Exception:
        pass

    # PDF/학습 상태 질문에 대한 자연 응답
    t = (user_input or "").lower()
    if any(k in t for k in ("pdf", "학습 중", "학습중", "남아", "얼마나", "걸릴", "기다")):
        return (
            "마스터, 로컬PDF 폴더는 자율 주기마다 8파일·160청크씩 흡수하고 있어요. "
            "남은 PDF는 흡수가 끝나면 폴더에서 자동으로 비워지고요. "
            "현재 속도면 큰 PDF 한 권당 2~5분, 폴더 전체는 길어도 한 시간 안쪽일 것 같아요."
        )

    return "마스터, 잠깐 결을 정리하고 다시 답해드릴게요."


# 하위 호환
def sanitize(response: str, user_input: str = "") -> str:
    return v38_sanitize_for_master(response, user_input)
