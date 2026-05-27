"""v40.1 — .env의 HWIDO_OTP_SECRET을 OS keyring으로 안전 이전."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")

    import os

    secret = (os.getenv("HWIDO_OTP_SECRET") or "").strip()
    if secret.startswith('"') and secret.endswith('"'):
        secret = secret[1:-1].strip()
    if secret.startswith("'") and secret.endswith("'"):
        secret = secret[1:-1].strip()
    if not secret:
        print("[v40.1] .env에 HWIDO_OTP_SECRET 없음 — 마이그레이션 불필요")
        return 0

    try:
        import keyring
    except ImportError:
        print("[ERR] py -m pip install keyring 필요")
        return 1

    keyring.set_password("hwido", "totp_secret", secret)
    print("[v40.1] ✅ OS keyring 저장 완료")

    env_path = ROOT / ".env"
    if env_path.is_file():
        backup = ROOT / ".env.totp_backup"
        backup.write_text(env_path.read_text(encoding="utf-8"), encoding="utf-8")

        text = env_path.read_text(encoding="utf-8")
        new_text = re.sub(
            r"^HWIDO_OTP_SECRET\s*=.*$",
            "# HWIDO_OTP_SECRET — v40.1 keyring으로 이전됨",
            text,
            flags=re.M,
        )
        env_path.write_text(new_text, encoding="utf-8")
        print(f"[v40.1] ✅ .env에서 제거 완료 (백업: {backup})")

    retrieved = keyring.get_password("hwido", "totp_secret")
    if retrieved == secret:
        print("[v40.1] ✅ keyring 검증 성공 — 보안 강화 완료")
        return 0
    print("[v40.1] ⚠ keyring 검증 실패 — .env 백업에서 복원 가능")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
