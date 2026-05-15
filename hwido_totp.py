"""
hwido_totp.py — Google Authenticator(TOTP) 검증. HWIDO_OTP_SECRET(Base32) 사용.
"""
from __future__ import annotations

import logging
import os

logger = logging.getLogger("HwidoTOTP")


def _otp_secret_raw() -> str:
    s = (os.getenv("HWIDO_OTP_SECRET") or "").strip()
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        s = s[1:-1].strip()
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
