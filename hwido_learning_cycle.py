"""
hwido_learning_cycle.py — 대화·자율 학습과 메모리/자아(EGO)를 잇는 보조 파이프라인.

1) 마스터 지시 추출 → SQLite 저장 → 다음 턴부터 system_state에 주입 (즉시 반영 체감).
2) 턴별 휴리스틱으로 EGO 델타를 내용에 따라 달리 적용 (고정 소량만이 아님).
3) 주기적으로 최근 VDB 줄을 한 덩어리로 묶어 consolidated_slice 도메인에 재저장 (연결·복습 힌트).
"""
from __future__ import annotations

import logging
import os
import re
import threading
from typing import Any, List, Optional, Tuple

logger = logging.getLogger("HwidoLearningCycle")

_TRIGGER_PATTERNS = (
    "앞으로",
    "이후에는",
    "항상",
    "절대",
    "금지",
    "하지 마",
    "하지말",
    "말지 마",
    "줄여서",
    "간결",
    "짧게",
    "한국어로만",
    "영어로만",
    "always",
    "never",
    "don't",
    "do not ",
    "설정:",
    "지시:",
    "preference:",
    "remember:",
)
_TECH_MARKERS = ("def ", "class ", "import ", "error", "exception", "traceback", "```", "npm ", "pip ")
_FRUSTRATION = ("실망", "화가", "짜증", "답답", "틀렸", "잘못", "안 돼", "안돼", "broken", "wrong", "frustrated")


def _lines(text: str) -> List[str]:
    return [ln.strip() for ln in (text or "").splitlines() if ln.strip()]


def extract_directive_candidates(user_text: str) -> List[str]:
    """마스터가 습관·응답 방식을 바꾸라는 문장만 좁게 추출."""
    out: List[str] = []
    low = (user_text or "").lower()
    for line in _lines(user_text):
        if len(line) < 6 or len(line) > 420:
            continue
        if not any(p in line or p in low for p in _TRIGGER_PATTERNS):
            continue
        if line in out:
            continue
        out.append(line[:400])
        if len(out) >= 4:
            break
    return out


def compute_ego_deltas(user_text: str, assistant_text: str) -> Tuple[float, float, float]:
    """대화 내용에 따른 EGO 가산분(턴당). 기본은 작게, 신호가 있으면 가중."""
    cu, re_, op = 0.02, 0.01, 0.015
    u = user_text or ""
    a = assistant_text or ""
    ul = u.lower()
    if "?" in u or "？" in u or "뭐" in u or "어떻게" in u or "why " in ul or "how " in ul:
        cu += 0.025
    if len(u) > 160:
        cu += 0.02
    if any(m in ul or m in u for m in _FRUSTRATION):
        re_ += 0.045
        op += 0.012
    if any(m in u for m in _TECH_MARKERS):
        op += 0.035
    if len(a) > 900:
        op += 0.018
    return cu, re_, op


def build_integration_note(user_text: str, assistant_text: str) -> str:
    """벡터 검색을 보조할 짧은 통합 힌트(키워드 스냅샷, LLM 없음)."""
    blob = f"{user_text}\n{assistant_text}"
    words = re.findall(r"[\w가-힣]{3,}", blob.lower())
    freq: dict[str, int] = {}
    for w in words:
        if len(w) < 3 or w.isdigit():
            continue
        freq[w] = freq.get(w, 0) + 1
    top = sorted(freq.items(), key=lambda x: -x[1])[:8]
    if not top:
        return ""
    parts = [f"{k}×{v}" for k, v in top]
    note = "최근 대화 키워드: " + ", ".join(parts)
    return note[:280]


def prelude_from_user_message(memory_mgr: Any, user_text: str) -> int:
    """
    Brain 호출 직전에 실행: 같은 턴의 get_current_state()에 지시가 실리도록 저장.
    반환: 새로 저장한 지시 개수.
    """
    if memory_mgr is None:
        return 0
    saved = 0
    for d in extract_directive_candidates(user_text):
        try:
            if memory_mgr.save_user_directive_if_new(d):
                saved += 1
        except Exception as e:
            logger.debug(f"[LearningCycle] directive save: {e}")
    return saved


def integrate_turn_after_response(
    memory_mgr: Any, user_text: str, assistant_text: str, _channel: str = "hud"
) -> None:
    """응답 직후: 통합 노트 + (선택) 짧은 조각 추가 저장."""
    if memory_mgr is None:
        return
    note = build_integration_note(user_text, assistant_text)
    if note:
        try:
            memory_mgr.save_integration_note(note, "synapse_dialogue")
        except Exception as e:
            logger.debug(f"[LearningCycle] integration note: {e}")
    if os.getenv("HWIDO_SHARD_USER_LINES", "0").strip().lower() in ("1", "true", "yes", "on"):
        try:
            for i, line in enumerate(_lines(user_text)[:3]):
                if len(line) < 20:
                    continue
                memory_mgr.add_vector_memory(
                    f"[마스터 발화 조각]\n{line[:900]}",
                    source=f"synapse_shard_{i}",
                    domain="identity_shard",
                )
        except Exception as e:
            logger.debug(f"[LearningCycle] shard: {e}")
    
    def _deep_worker():
        try:
            from hwido_deep_interpret import run_gemini_digest
            
            digest = run_gemini_digest(user_text, assistant_text)
            if digest:
                memory_mgr.save_integration_note(digest, "deep_interpret")
        except Exception:
            pass
    
    try:
        threading.Thread(target=_deep_worker, daemon=True).start()
    except Exception as e:
        logger.debug(f"[LearningCycle] deep thread: {e}")


def run_periodic_memory_integration(memory_mgr: Any, iteration: int) -> Optional[str]:
    """
    자율 루프에서 N턴마다: 최근 quantum_vector_docs 줄을 묶어 consolidated_slice로 한 번 더 넣음.
    """
    if memory_mgr is None:
        return None
    try:
        n = int(os.getenv("HWIDO_INTEGRATION_EVERY_N", "4") or 4)
    except ValueError:
        n = 6
    if n <= 0 or iteration % n != 0:
        return None
    try:
        from hwido_learning_policy import holistic_self_formation_enabled

        holistic = holistic_self_formation_enabled()
    except ImportError:
        holistic = False
    if holistic:
        rows = memory_mgr.fetch_diverse_vector_summaries(18)
    else:
        rows = memory_mgr.fetch_recent_vector_summaries(14)
    if len(rows) < 4:
        return None
    label = (
        "전 채널 통합(PDF·웹·뉴스·학술·번역·자기분석)"
        if holistic
        else "최근 저장 줄 묶음"
    )
    blob = f"[자동 통합 슬라이스 — {label}]\n" + "\n\n".join(rows)
    memory_mgr.add_vector_memory(
        blob[:1950],
        source=f"periodic_integration_i{iteration}",
        domain="consolidated_slice",
    )
    return f"통합 슬라이스 저장 ({len(rows)}줄)"
