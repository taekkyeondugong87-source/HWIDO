"""hwido_response_policy.py — v32.14+ 응답·학습 언어 정책 (한국인 마스터 기준).

원칙: 영어·기타 외국어 자료도 **그대로 학습(수집·저장)** 한다.
마스터에게 전달·내부 회수 시에는 **한국어로 번역·자기화한 내용**을 우선한다.
「한국어 자료만 학습」이 아니다.
"""
from __future__ import annotations

import os
import re

_SOURCE_REQUEST_RE = re.compile(
    r"(원문|영문\s*원문|원래\s*문장|original\s*text|source\s*text|"
    r"영어\s*그대로|영문\s*인용|verbatim|as\s*written)",
    re.I,
)


def korean_first_enabled() -> bool:
    """기본: 마스터에게 한국어로만 답변. 원문은 명시 요청 시만."""
    v = (os.getenv("HWIDO_RESPONSE_KOREAN_FIRST", "1") or "1").strip().lower()
    return v in ("1", "true", "yes", "on")


def learning_localize_to_korean_enabled() -> bool:
    """외국어 학습 수집은 유지, 습득·회수는 한국어 자기화(translation|*) 우선."""
    for key in ("HWIDO_LEARNING_LOCALIZE_KOREAN", "HWIDO_LEARNING_KOREAN_ONLY"):
        raw = os.getenv(key, "")
        if raw != "":
            return raw.strip().lower() in ("1", "true", "yes", "on")
    return True


def learning_korean_only_enabled() -> bool:
    """하위 호환 별칭 — 이름은 legacy, 의미는 localize(번역·자기화)."""
    return learning_localize_to_korean_enabled()


def master_wants_source_text(user_input: str) -> bool:
    """마스터가 원문·영문 그대로를 요청했는지."""
    t = (user_input or "").strip()
    if not t:
        return False
    if t.startswith("!원문") or t.startswith("!original"):
        return True
    return bool(_SOURCE_REQUEST_RE.search(t))


def is_korean_dominant(text: str) -> bool:
    """한글 비중이 충분한 텍스트 (이미 한국어화된 행·답변)."""
    if not text:
        return False
    han = sum(1 for c in text if "\uac00" <= c <= "\ud7a3")
    return han * 2 >= len(text.strip())


def should_use_for_korean_response(content: str, source: str = "") -> bool:
    """RAG·추론에 쓸 스니펫 — 한국어 자기화본·대화·이미 한국어 본문."""
    src = source or ""
    if src.startswith("translation|"):
        return True
    if src.startswith("synapse") or "_dialogue" in src:
        return True
    return is_korean_dominant(content)


def master_korean_persona_hint() -> str:
    """마스터·휘도 공통 언어 프레임."""
    if not korean_first_enabled():
        return ""
    loc = ""
    if learning_localize_to_korean_enabled():
        loc = (
            " 영어·일본어·중국어 등 **모든 언어의 정보를 학습**하되, "
            "이해·기억·전달은 한국어로 번역·재서술한 형태로 통합한다. "
            "외국어 원문은 내부 학습용으로 보관하고, "
        )
    return (
        "\n[마스터·언어] 마스터는 한국인이다."
        f"{loc}"
        "마스터에게 하는 해석·설명·판단은 한국어로만 전달한다."
    )


def korean_response_system_hint(user_input: str) -> str:
    """LLM system_state에 붙일 한 줄 힌트."""
    base = master_korean_persona_hint()
    if not korean_first_enabled():
        return base
    if master_wants_source_text(user_input):
        return base + (
            "\n[응답언어] 마스터가 원문을 요청함 — 필요한 최소 인용만 "
            '`"원문" — 한국어 풀이` 형식으로 제시.'
        )
    return base + (
        "\n[응답언어] 마스터에게 **100% 한국어**로만 답할 것. "
        "영문·외국어 문장 통째 인용·붙여넣기 금지. 개념은 한국어로 재서술. "
        "원문·영문 원문은 마스터가 명시적으로 요청할 때만."
    )
