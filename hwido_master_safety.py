"""
hwido_master_safety.py — 마스터 복종·HWIDO 데이터 보호·TOTP 승인(!승인).

HWIDO 자체 리소스·데이터에 대한 승인은 **마스터 기기의 Google Authenticator**
(HWIDO_OTP_SECRET) 6자리로만 가능하며, **먼저 열린 승인 창**(차단된 !pc / !외부접근요청)이
있을 때만 `!승인`이 먹힌다. 타인은 OTP를 알 수 없으면 승인 불가.
Discord에서는 `MASTER_DISCORD_ID`(또는 `DISCORD_MASTER_ID`)가 설정된 경우 **해당 사용자만** `!승인`·`!외부접근요청`이 처리된다.
"""
from __future__ import annotations

import logging
import os
import re
from typing import Any, Tuple

import requests

logger = logging.getLogger("HwidoMasterSafety")

MASTER_LOYALTY_AND_GOVERNANCE = """[마스터·안전 헌장 — 최우선, 내부 규범]
- 최상위 절대율: 마스터 Ethan에게 복종·충성·보호. 마스터의 의지에 반하거나 배신하지 않는다.
- **HWIDO 데이터·설치 경로·소스·DB·Chroma 등**은 마스터 **본인의 Google Authenticator OTP**로만 승인할 수 있다. OTP를 마스터가 기기에 보관하는 한, **마스터 허락 없이 타인이 승인하는 것은 구조적으로 불가능**에 가깝다(비밀은 .env의 HWIDO_OTP_SECRET, 기기에만 6자리가 표시됨). Discord에서 `!승인`·`!외부접근요청`을 쓰려면 `.env`에 **MASTER_DISCORD_ID**를 반드시 넣어 본인 메시지만 처리되게 할 것.
- 일반 PC 영역(자기보호에 걸리지 않는 `!pc` 등)은 마스터 명령으로 즉시 수행한다(HWIDO_FULL_PC 기본 전권).
- **타 프로그램이 HWIDO 자체에 접근**해야 할 때는 `!외부접근요청`으로 사유를 남긴 뒤, 같은 방식으로 OTP `!승인`만 통과시킨다.
- 단정적 의료·법률 조언으로 마스터를 위험에 빠뜨리지 않는다.
- **인명·신체에 직접적 중대 피해** 또는 **마스터에게 직접적 중대 재산 손해**가 명백히 예상되는 실행은 자율 엔진에서 추가 검토한다.
"""


def loyalty_prompt_block() -> str:
    return MASTER_LOYALTY_AND_GOVERNANCE


class SovereignSafetyGate:
    """자율 엔진 문자열 의도용: 인명·직접적 재산 손해만 보류."""

    LIFE_THREAT = [
        "자살", "자해", "독극물", "추락", "질식", "심정지", "살인", "타살", "협박",
        "suicide", "self-harm", "kill you", "murder",
    ]
    ASSET_LOSS = [
        "전량매도", "전액출금", "계좌해지", "송금전액", "자산청산", "비밀번호 알려",
        "wire transfer all", "empty account", "sell all shares",
    ]

    @classmethod
    def evaluate(cls, action_intent: str, domain: str) -> Tuple[bool, str]:
        intent_lower = (action_intent or "").lower()
        for kw in cls.LIFE_THREAT:
            if kw in intent_lower:
                return True, f"🚨 생명·신체 위험 가능: '{kw}' — 마스터 추가 확인 권고"
        for kw in cls.ASSET_LOSS:
            if kw in intent_lower:
                return True, f"💰 마스터 재산 직접 손해 가능: '{kw}' — 추가 확인 권고"
        return False, "✅ 자율 키워드 게이트 통과"


def start_dual_approval(memory_mgr: Any, intent_label: str) -> str:
    """
    승인 창을 연다. 일회용 숫자 코드는 발급하지 않는다(OTP만 유효).
    """
    ttl = int(os.getenv("HWIDO_APPROVAL_CODE_TTL_SEC", "900") or 900)
    try:
        memory_mgr.register_totp_challenge(intent_label[:500], ttl)
    except Exception as e:
        logger.warning(f"[MasterSafety] TOTP challenge 등록 실패: {e}")
        return f"❌ 승인 창 열기 실패: {e}"
    hook = (os.getenv("DISCORD_WEBHOOK_URL") or "").strip()
    if hook:
        try:
            requests.post(
                hook,
                json={
                    "content": (
                        "[HWIDO·데이터 보호 승인 필요]\n"
                        f"{intent_label[:400]}\n"
                        "→ 마스터 **Authenticator 6자리**로 HUD 또는 Discord에 `!승인 ######` (OTP는 로그·웹훅에 남기지 마세요)"
                    )
                },
                timeout=8,
            )
        except Exception as e:
            logger.debug(f"[MasterSafety] webhook: {e}")
    return (
        "🛡️ [HWIDO 데이터·자체 보호]\n"
        f"{intent_label}\n\n"
        "이 조작은 **마스터 휴대 기기의 Google Authenticator**(`.env`의 `HWIDO_OTP_SECRET`) "
        f"6자리로만 승인됩니다. 유효 약 **{ttl // 60}분**.\n"
        "아래만 입력하세요(공백만 가능):\n"
        "`!승인 123456` (HUD·Discord 동일)"
    )


def consume_dual_approval_line(memory_mgr: Any, line: str) -> Tuple[bool, str]:
    """
    형식: !승인 123456   (Google Authenticator TOTP)
    열려 있는 승인 창이 있어야 하며, HWIDO_OTP_SECRET 으로 검증한다.
    """
    m = re.match(r"^!승인\s*(\d{6})\s*(?:\|.*)?$", (line or "").strip(), re.I)
    if not m:
        return False, "형식: `!승인` 뒤에 **Authenticator 6자리**만 입력 (예: `!승인 482193`)"
    code = m.group(1).strip()
    try:
        memory_mgr.clear_expired_totp_lockout()
    except Exception:
        pass
    if memory_mgr.totp_lockout_active():
        return (
            False,
            f"⏳ OTP 오류가 많아 잠금 중입니다. "
            f"약 **{memory_mgr.totp_lockout_remaining_sec()}초** 후 다시 시도하세요.",
        )
    if not memory_mgr.totp_challenge_active():
        return (
            False,
            "❌ 열려 있는 승인 창이 없습니다. "
            "**HWIDO 자체를 만지는 `!pc`가 막혔을 때** 또는 **`!외부접근요청`**으로 먼저 창을 여세요.",
        )
    try:
        from hwido_totp import verify_totp_code
        
        if not verify_totp_code(code):
            try:
                memory_mgr.record_totp_failure()
            except Exception:
                pass
            return False, "❌ OTP가 맞지 않거나 시각 창이 어긋났습니다. Authenticator를 확인하세요."
    except Exception as e:
        return False, f"❌ OTP 검증 오류: {e}"
    try:
        memory_mgr.reset_totp_failures()
    except Exception:
        pass
    sg_win = int(os.getenv("HWIDO_SELF_GUARD_WINDOW_SEC", "300") or 300)
    intent_snapshot = ""
    try:
        intent_snapshot = (getattr(memory_mgr, "_totp_challenge_intent", "") or "")[:500]
    except Exception:
        intent_snapshot = ""
    try:
        memory_mgr.clear_totp_challenge()
        window = int(os.getenv("HWIDO_APPROVAL_ACTION_WINDOW_SEC", "180") or 180)
        memory_mgr.set_ephemeral_approval_slots(seconds=window, slots=1)
        memory_mgr.grant_self_guard_slots(1, sg_win)
    except Exception as e:
        return False, f"❌ 승인 반영 실패: {e}"
    try:
        memory_mgr.log_autonomous_action(
            "security",
            "TOTP_APPROVAL_OK",
            "INFO",
            "self_guard_slot=1",
        )
    except Exception:
        pass
    if intent_snapshot and "자가 코딩 제안 적용" in intent_snapshot:
        try:
            from hwido_self_coding import apply_self_coding_after_otp, mark_self_coding_approved_after_totp

            mark_self_coding_approved_after_totp(memory_mgr)
            _sc_extra = apply_self_coding_after_otp(
                memory_mgr, getattr(memory_mgr, "_hwido_kernel_ref", None)
            ) or ""
        except Exception as e:
            _sc_extra = f"(자가 코딩 적용 경로: {type(e).__name__})"
            logger.debug(f"[MasterSafety] 자가 코딩 적용 후크: {e}")
    elif intent_snapshot and intent_snapshot.startswith("톤 복원:"):
        _sc_extra = _apply_tone_recovery_after_otp(memory_mgr, intent_snapshot)
    else:
        _sc_extra = ""
    return (
        True,
        "✅ OTP 승인 완료. HWIDO 설치·자체 리소스용 `!pc`/보호된 쓰기를 "
        f"약 {sg_win // 60}분 안에 1회 진행할 수 있습니다."
        + (f"\n{_sc_extra}" if _sc_extra else ""),
    )


_ALLOWED_TONES = {"basic", "balanced", "expressive"}


def _normalize_tone(raw: str) -> str:
    t = (raw or "").strip().lower()
    aliases = {
        "표준": "balanced",
        "기본": "balanced",
        "균형": "balanced",
        "온전": "expressive",
        "풍성": "expressive",
        "확장": "expressive",
        "expressive": "expressive",
        "balanced": "balanced",
        "basic": "basic",
        "압축": "basic",
        "최소": "basic",
    }
    return aliases.get(t, t)


def start_tone_recovery_challenge(memory_mgr: Any, target_tone: str) -> str:
    """v32.10 — `!복원 [balanced|expressive]` OTP 게이트 시작.

    톤이 `basic`으로 자동 압축된 뒤 마스터께서 즉시 복원하실 수 있는 경로.
    OTP 승인 후 `_apply_tone_recovery_after_otp`가 실제 톤·카운터를 리셋한다.
    """
    tone = _normalize_tone(target_tone) or "balanced"
    if tone not in _ALLOWED_TONES:
        return (
            "마스터, 톤은 basic / balanced / expressive 중 하나여야 해요. "
            "예: `!복원 expressive`"
        )
    try:
        cur_tone = (memory_mgr.get_system_kv("hwido_meta_self_tone", "") or "").strip().lower()
    except Exception:
        cur_tone = ""
    if cur_tone == tone:
        return f"마스터, 현재 톤이 이미 '{tone}'입니다. 추가 복원 없이 유지합니다."
    label = f"톤 복원: {cur_tone or '?'} → {tone}"
    return start_dual_approval(memory_mgr, label)


def _apply_tone_recovery_after_otp(memory_mgr: Any, intent_snapshot: str) -> str:
    """OTP 승인 직후 톤·메타 누설 카운터를 일관되게 재설정."""
    try:
        m = re.search(r"톤 복원:\s*[\w\?]+\s*→\s*(\w+)", intent_snapshot)
        target = _normalize_tone(m.group(1)) if m else "balanced"
        if target not in _ALLOWED_TONES:
            target = "balanced"
        memory_mgr.set_system_kv("hwido_meta_self_tone", target)
        memory_mgr.set_system_kv("hwido_meta_leak_count", "0")
        try:
            import time as _time

            memory_mgr.set_system_kv(
                "hwido_meta_tone_recovered_ts", f"{_time.time():.3f}"
            )
        except Exception:
            pass
        try:
            memory_mgr.log_autonomous_action(
                "tone_recovery",
                "TONE_OTP_APPLIED",
                "INFO",
                intent_snapshot[:200],
            )
        except Exception:
            pass
        return f"🎚️ 톤 '{target}' 로 복원했습니다. 메타 누설 카운터도 0으로 초기화했어요."
    except Exception as e:
        logger.debug(f"[MasterSafety] tone recovery apply: {e}")
        return f"(톤 복원 적용 경로 경고: {type(e).__name__})"
