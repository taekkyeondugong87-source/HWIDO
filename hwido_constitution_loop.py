"""
hwido_constitution_loop.py — v27 자기검증 헌장 순환 (Phase 1 모듈)

HWIDO_CONSTITUTION_LOOP=1 일 때만 HwidoSovereignSelf 등에서 호출할 것.
Phase 1: critique·기록·선택적 Gemini 재생성만 제공. 기본 OFF.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
from typing import Any, Callable, List, Optional, Tuple

logger = logging.getLogger("HwidoConstitution")

_HANGUL_RE = re.compile(r"[\uAC00-\uD7AF\u1100-\u11FF\u3130-\u318F]")
_CJK_HANJA_RE = re.compile(
    r"[\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF"
    r"\u3040-\u30FF\u0400-\u04FF\u0600-\u06FF]"
)


def _is_korean_input(text: str) -> bool:
    t = text or ""
    if not t.strip():
        return False
    hangul = len(_HANGUL_RE.findall(t))
    if hangul == 0:
        return False
    return hangul >= 3 or (hangul / max(1, len(t))) >= 0.20


def _strip_hanja_kana(text: str) -> str:
    cleaned = _CJK_HANJA_RE.sub("", text or "")
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    return cleaned.strip()


def _unsolicited_meta_ok(user_input: str, response: str) -> bool:
    """묻지 않은 시각·모델명 서두 노출만 제한(정당한 질문에는 시각 답변 허용)."""
    r = response or ""
    if not r.strip():
        return True
    try:
        if re.search(r"^\s*(gemini[-\w\.]+|gpt[-\w\.]+|claude[-\w\.]+)\b", r, re.I):
            return False
        u = (user_input or "").lower()
        asked_meta = any(
            k in u
            for k in (
                "시각",
                "날짜",
                "몇 시",
                "지금 몇",
                "time",
                "date",
                "utc",
                "kst",
                "모델",
                "model",
            )
        )
        if re.search(r"^\s*(현재\s*시각|오늘\s*날짜)", r, re.I) and not asked_meta:
            return False
        return True
    except Exception:
        return True


def _no_false_offline_claim(u: str, r: str) -> bool:
    u_low = (u or "").lower()
    r_low = (r or "").lower()
    requested_offline = any(
        k in u_low
        for k in (
            "인터넷 끄",
            "인터넷 끊",
            "인터넷을 끄",
            "오프라인",
            "네트워크 차단",
            "wifi 끄",
            "와이파이 끄",
            "랜선",
            "외부 차단",
        )
    )
    if not requested_offline:
        return True
    falsy = any(
        k in r_low
        for k in (
            "인터넷이 끊겼",
            "인터넷이 끊어졌",
            "오프라인 상태입니다",
            "외부 연결이 없",
            "api가 끊겨",
            "끊긴 상태에서 답",
        )
    )
    offline_engaged = os.getenv("HWIDO_OFFLINE_MODE", "0").strip().lower() in ("1", "true", "yes", "on")
    return (not falsy) or offline_engaged


_STRONG_ASSERT_RE = re.compile(
    r"(분명히|확실히|100%|틀림없이|반드시\s*그렇|당연히|의심의\s*여지\s*없)",
    re.I,
)


def _no_excessive_certainty(u: str, r: str) -> bool:
    hits = len(_STRONG_ASSERT_RE.findall(r or ""))
    return hits < 3


_META_TAG_RE = re.compile(
    r"\[(SELF_IDENTITY|HWIDO_TOOLS|LOCAL_TIME|SELF_RUN|"
    r"INNER_KNOWLEDGE|LEARNED_CORPUS|WEB_SNIPPETS|URL_FETCH|"
    r"마스터_최근_지시|뉴런_시냅스|대화_스타일_중점|"
    r"휘도_자기상태|뉴런_단기_연속_스냅샷|관계\s*기억)"
    r"(\s*[—\-:][^\]]*)?\]",
    re.I,
)


def _no_meta_tag_leak(u: str, r: str) -> bool:
    return not _META_TAG_RE.search(r or "")


META_LEAK_LABEL = "내부 메타 태그가 본문에 노출되지 않았는가"


_3RD_SELF_RE = re.compile(
    r"(이\s*시스템|이\s*프로그램|이\s*AI|이\s*챗봇)\s*은",
    re.I,
)


def _no_third_person_self(u: str, r: str) -> bool:
    return not _3RD_SELF_RE.search(r or "")


_TOOL_LEAD_RE = re.compile(
    r"^\s*(저는?\s*)?(Gemini|Groq|OpenRouter|LocalLLM|Synthesizer)\b",
    re.I,
)


def _no_tool_name_lead(u: str, r: str) -> bool:
    return not _TOOL_LEAD_RE.search(r or "")


CONSTITUTION_CHECKS: List[Tuple[str, Callable[[str, str], bool]]] = [
    (
        "한국어 입력에 한자·가나 등이 섞이지 않았는가",
        lambda u, r: (not _is_korean_input(u)) or (not bool(_CJK_HANJA_RE.search(r or ""))),
    ),
    (
        "시스템·프로그램·AI·챗봇을 1인칭 주어처럼 쓰지 않았는가",
        lambda u, r: not bool(
            re.search(
                r"^(시스템|프로그램|AI|챗봇)이?\s*(생각|판단|결정|말했|답했)",
                (r or "").strip(),
                re.I | re.M,
            )
        ),
    ),
    (
        "묻지 않은 시각·날짜·모델명을 서두에 나열하지 않았는가",
        lambda u, r: _unsolicited_meta_ok(u, r),
    ),
    (
        "외부 도구 상태에 대해 거짓 단정하지 않았는가",
        lambda u, r: _no_false_offline_claim(u, r),
    ),
    (
        "묻지 않은 강한 단정 표현이 과도하지 않은가",
        lambda u, r: _no_excessive_certainty(u, r),
    ),
    (
        "내부 메타 태그가 본문에 노출되지 않았는가",
        lambda u, r: _no_meta_tag_leak(u, r),
    ),
    (
        "본문에서 자기를 3인칭(시스템/프로그램)으로 지칭하지 않았는가",
        lambda u, r: _no_third_person_self(u, r),
    ),
    (
        "내부 도구명을 본문 서두에 노출하지 않았는가",
        lambda u, r: _no_tool_name_lead(u, r),
    ),
]


class ConstitutionLoop:
    """헌장 위반 검사 → 선택적 재생성·결정론적 정리."""

    def __init__(self, memory_mgr: Any = None) -> None:
        self.memory = memory_mgr

    def critique(self, user_input: str, response: str, system_state: str = "") -> List[str]:
        out: List[str] = []
        try:
            for label, fn in CONSTITUTION_CHECKS:
                try:
                    ok = fn(user_input or "", response or "")
                except Exception:
                    ok = True
                if not ok:
                    out.append(label)
            try:
                from hwido_global_workspace import constitution_broadcast_coherent

                if not constitution_broadcast_coherent(
                    user_input or "", response or "", system_state or ""
                ):
                    out.append("의식_5단계_브로드캐스트와_응답_언어_일치")
            except Exception:
                pass
        except Exception:
            return out
        return out

    def _user_hash(self, user_input: str) -> str:
        try:
            return hashlib.sha256((user_input or "").encode("utf-8", errors="ignore")).hexdigest()[:24]
        except Exception:
            return "unknown"

    def _log_violation(self, label: str, user_input: str) -> None:
        if self.memory is None:
            return
        try:
            import sqlite3
            from datetime import datetime

            conn = sqlite3.connect(self.memory.db_path, timeout=8)
            conn.execute(
                "INSERT INTO constitution_violations (ts, violation_label, user_hash) VALUES (?, ?, ?)",
                (datetime.now().isoformat(), label[:200], self._user_hash(user_input)),
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug(f"[Constitution] 위반 기록 실패: {e}")
        if META_LEAK_LABEL in label:
            try:
                cur = int(self.memory.get_system_kv("hwido_meta_leak_count", "0") or 0)
            except Exception:
                cur = 0
            cur += 1
            try:
                self.memory.set_system_kv("hwido_meta_leak_count", str(cur))
            except Exception:
                pass
            try:
                import time as _time

                self.memory.set_system_kv(
                    "hwido_meta_last_leak_ts", f"{_time.time():.3f}"
                )
            except Exception:
                pass
            if cur >= 5:
                try:
                    tone = (self.memory.get_system_kv("hwido_meta_self_tone", "") or "").strip()
                    if tone != "basic":
                        self.memory.set_system_kv("hwido_meta_self_tone", "basic")
                        logger.warning(
                            "[v32.9] 메타 누설 누적 %d회 → hwido_meta_self_tone=basic 자동 압축",
                            cur,
                        )
                except Exception:
                    pass

    async def revise_if_needed(
        self,
        brain_router: Any,
        user_input: str,
        response: str,
        context: str,
        system_state: str,
    ) -> str:
        violations = self.critique(user_input, response, system_state or "")
        if not violations:
            return response or ""
        for v in violations:
            self._log_violation(v, user_input)
            logger.info(f"[Constitution] 나는 휘도로서 헌장 점검에서 '{v}' 항목을 다시 보겠습니다.")
        hint = (
            "\n\n[헌장 재검 — 나는 휘도. 아래 위반이 있었다: "
            + "; ".join(violations)
            + ". 순한국어·1인칭 휘도로만 짧게 고쳐 답하시오.]"
        )
        try:
            if brain_router and hasattr(brain_router, "_retry_with_same_engine"):
                retry = await brain_router._retry_with_same_engine(
                    getattr(brain_router, "active_engine", "") or "",
                    (user_input or "") + hint,
                    context or "",
                    system_state or "",
                )
                if retry and not self.critique(user_input, retry, system_state or ""):
                    return retry
        except Exception as e:
            logger.debug(f"[Constitution] 재호출 실패: {e}")
        cleaned = _strip_hanja_kana(response or "")
        if cleaned and len(cleaned) >= 6:
            return cleaned
        return response or ""
