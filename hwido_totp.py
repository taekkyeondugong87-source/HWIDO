"""
hwido_totp.py — Google Authenticator(TOTP) 검증.
v40.1: OS keyring 우선, .env 평문은 폴백 + 경고.
"""
from __future__ import annotations

import logging
import os
from typing import Optional

logger = logging.getLogger("HwidoTOTP")


def get_totp_secret_secure() -> Optional[str]:
    """v40.1 — keyring 우선, .env 평문은 폴백 + 경고."""
    try:
        import keyring

        secret = keyring.get_password("hwido", "totp_secret")
        if secret:
            return secret.strip()
    except Exception:
        pass

    env_secret = (os.getenv("HWIDO_OTP_SECRET") or "").strip()
    if env_secret:
        if (env_secret.startswith('"') and env_secret.endswith('"')) or (
            env_secret.startswith("'") and env_secret.endswith("'")
        ):
            env_secret = env_secret[1:-1].strip()
        logger.warning(
            "[v40.1 보안] HWIDO_OTP_SECRET이 .env에 평문으로 존재. "
            "py tools/migrate_totp_to_keyring.py 실행 권장."
        )
        return env_secret
    return None


def migrate_to_keyring(secret: str) -> bool:
    """1회 실행: .env에서 keyring으로 옮기고 .env 라인 삭제."""
    try:
        import keyring

        keyring.set_password("hwido", "totp_secret", secret.strip())
        logger.info("[v40.1] TOTP secret keyring 이전 완료")
        return True
    except Exception as e:
        logger.error(f"[v40.1] keyring 저장 실패: {e}")
        return False


def _otp_secret_raw() -> str:
    s = get_totp_secret_secure() or ""
    return s


def verify_totp_code(code: str) -> bool:
    """6자리 TOTP — vault dual-key 우선, env 평문 폴백."""
    c = (code or "").strip().replace(" ", "")
    if not c.isdigit() or len(c) != 6:
        return False
    w = int(os.getenv("HWIDO_OTP_VALID_WINDOW", "1") or 1)
    if os.getenv("HWIDO_TOTP_VAULT", "1").strip().lower() not in ("0", "false", "off", "no"):
        try:
            from hwido_totp_vault import TOTPVaultDecryptError, verify_code_dual

            if verify_code_dual(c, valid_window=w):
                return True
        except TOTPVaultDecryptError:
            raise
        except Exception as e:
            logger.debug(f"[TOTP] vault path: {e}")
    raw = _otp_secret_raw()
    if not raw:
        logger.warning("[TOTP] HWIDO_OTP_SECRET 미설정")
        return False
    try:
        import pyotp

        return bool(pyotp.TOTP(raw).verify(c, valid_window=max(0, min(w, 4))))
    except Exception as e:
        logger.warning(f"[TOTP] 검증 실패: {e}")
        return False
