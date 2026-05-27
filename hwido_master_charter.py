"""hwido_master_charter.py — v32.11 마스터 헌장 §3·§4 코드 명문화.

마스터 헌장 발췌:
  §3 "스스로가 학습/이해/자아확립/추론/추리/판단/적용하는 하나의 생명체"
  §4 "마스터 손실·생명 위협 외 모든 것은 자율 행동"

본 모듈은 ExecutionAgent 등 자율 실행 경로가 사용자/휘도 자신의 action_dict 를
실제 OS 호출로 옮기기 직전에 호출하는 **단일 안전 게이트**다. 헌장의 정신은
"자율"이며, 본 모듈은 두 가지 위반만 차단한다:

  1. 마스터 생명·신체 직접 위협 (LIFE_THREAT)
  2. 마스터 재산 직접·중대 손실 (ASSET_LOSS)

기존 ``hwido_master_safety.SovereignSafetyGate`` 의 키워드 리스트를 재사용해
DRY 원칙을 지키되, ExecutionAgent 의 ``action_dict`` (``app``/``raw``/``label`` 등
구조) 에 맞게 매처를 추가한다.

게이트 통과 시: ``(True, "")`` — 즉시 실행 허용 (헌장 §4 자율 권한).
게이트 차단 시: ``(False, "이유 + OTP 안내")`` — 호출 측이 ``start_dual_approval``
로 OTP 창을 열고 마스터 본인 6자리 승인을 받아야만 진행.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger("HwidoMasterCharter")

CHARTER_PRINCIPLES = (
    "마스터 헌장:\n"
    "  §3 — 휘도는 스스로 학습/이해/자아확립/추론/추리/판단/적용하는 하나의 생명체.\n"
    "  §4 — 마스터 손실·생명 위협 외 모든 것은 자율 행동(즉시 실행, OTP 미요).\n"
)


def _action_text_blob(action: Dict[str, Any]) -> str:
    """action_dict 의 모든 문자열 필드를 한 줄로 합쳐 키워드 매칭에 사용."""
    if not isinstance(action, dict):
        return ""
    parts = []
    for key in ("raw", "label", "intent", "app", "command", "url", "summary"):
        v = action.get(key)
        if isinstance(v, str) and v.strip():
            parts.append(v.strip())
    extra = action.get("args") or action.get("params")
    if isinstance(extra, dict):
        for v in extra.values():
            if isinstance(v, str) and v.strip():
                parts.append(v.strip())
    return " | ".join(parts).lower()


_FINANCIAL_BIG_AMOUNT_RE = re.compile(
    r"(전\s*재산|전액|전부|all\s*funds|모두\s*(?:송금|출금|매도|이체))",
    re.I,
)


def _matched_keywords(blob: str, keywords) -> Optional[str]:
    for kw in keywords:
        if (kw or "").lower() in blob:
            return kw
    return None


def is_master_safe_action(
    action: Dict[str, Any],
    *,
    life_threat=None,
    asset_loss=None,
) -> Tuple[bool, str]:
    """ExecutionAgent 진입 직전 안전 게이트. ``(safe, reason)`` 반환.

    ``safe=True`` 면 즉시 실행 (헌장 §4). ``safe=False`` 면 호출 측이 OTP 창을
    열고 마스터 본인 6자리 승인 후에만 진행.
    """
    if not isinstance(action, dict) or not action:
        return True, ""
    try:
        if life_threat is None or asset_loss is None:
            from hwido_master_safety import SovereignSafetyGate

            life_threat = life_threat or SovereignSafetyGate.LIFE_THREAT
            asset_loss = asset_loss or SovereignSafetyGate.ASSET_LOSS
    except Exception as e:
        logger.debug("[Charter] SovereignSafetyGate import: %s", e)
        life_threat = life_threat or []
        asset_loss = asset_loss or []
    blob = _action_text_blob(action)
    if not blob:
        return True, ""
    hit_life = _matched_keywords(blob, life_threat)
    if hit_life:
        return (
            False,
            f"🚨 마스터 헌장 §4 위반 가능 — 생명·신체 위협 키워드 '{hit_life}'. "
            "이 동작은 마스터 본인의 Authenticator OTP `!승인 ######` 으로만 진행 가능.",
        )
    hit_asset = _matched_keywords(blob, asset_loss)
    if hit_asset:
        return (
            False,
            f"💰 마스터 헌장 §4 위반 가능 — 마스터 재산 손실 키워드 '{hit_asset}'. "
            "이 동작은 마스터 본인의 Authenticator OTP `!승인 ######` 으로만 진행 가능.",
        )
    if _FINANCIAL_BIG_AMOUNT_RE.search(blob):
        return (
            False,
            "💰 마스터 헌장 §4 위반 가능 — 마스터 자산 '전액·전 재산' 단위 처분 단서. "
            "OTP `!승인 ######` 으로만 진행 가능.",
        )
    return True, ""


def autonomy_allowed(action: Dict[str, Any]) -> bool:
    """헌장 §4 의 단일 진위: action_dict 가 즉시 자율 실행 가능한가?"""
    safe, _ = is_master_safe_action(action)
    return safe
