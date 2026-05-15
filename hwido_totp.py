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
    """6자리 TOTP가 현재 창에서 유효한지."""
    raw = _otp_secret_raw()
    if not raw:
        logger.warning("[TOTP] HWIDO_OTP_SECRET 미설정")
        return False
    c = (code or "").strip().replace(" ", "")
    if not c.isdigit() or len(c) != 6:
        return False
    try:
        import pyotp
        
        totp = pyotp.TOTP(raw)
        w = int(os.getenv("HWIDO_OTP_VALID_WINDOW", "1") or 1)
        return bool(totp.verify(c, valid_window=max(0, min(w, 4))))
    except Exception as e:
        logger.warning(f"[TOTP] 검증 실패: {e}")
        return False
