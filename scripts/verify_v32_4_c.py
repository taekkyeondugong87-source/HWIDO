"""v32.4-C TOTP vault verification (10 steps)."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILS = 0


def step(n: int, label: str, ok: bool, detail: str = "") -> None:
    global FAILS
    print(f"[{'OK' if ok else 'FAIL'}] {n}) {label}" + (f" - {detail}" if detail else ""))
    if not ok:
        FAILS += 1


def main() -> int:
    db = os.path.join(tempfile.gettempdir(), "hwido_v324c_totp.db")
    if os.path.isfile(db):
        os.remove(db)

    os.environ["HWIDO_TOTP_KEK"] = "test-kek-v324c-only"
    os.environ.pop("HWIDO_OTP_SECRET", None)

    from hwido_totp_vault import TotpVault, ensure_totp_vault_schema, verify_code_dual

    step(1, "import hwido_totp_vault", True)
    ensure_totp_vault_schema(db)
    conn = sqlite3.connect(db)
    tables = {
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    conn.close()
    step(2, "totp_secrets table", "totp_secrets" in tables)
    step(3, "totp_rotation_log table", "totp_rotation_log" in tables)

    vault = TotpVault(db)
    try:
        import pyotp

        secret = pyotp.random_base32()
        code = pyotp.TOTP(secret).now()
    except ImportError:
        step(4, "pyotp available", False, "skip")
        print(f"\nv32.4-C: skipped (no pyotp)")
        return 1

    step(4, "pyotp available", True)
    ok_store = vault.store_slot("current", secret, 1, None)
    step(5, "store_slot current", ok_store)

    os.environ["HWIDO_DB_PATH"] = db
    step(6, "verify_code_dual valid", verify_code_dual(code))

    ok_rot = vault.rotate(pyotp.random_base32(), reason="test_rotate")
    step(7, "rotate", ok_rot)

    dual = vault.load_secrets_for_verify()
    step(8, "dual secrets loaded", len(dual) >= 1, f"n={len(dual)}")

    conn = sqlite3.connect(db)
    log_n = conn.execute("SELECT COUNT(*) FROM totp_rotation_log").fetchone()[0]
    conn.close()
    step(9, "rotation log entry", log_n >= 1, f"rows={log_n}")

    try:
        import hwido_totp

        step(10, "hwido_totp vault hook import", hasattr(hwido_totp, "verify_totp_code"))
    except Exception as e:
        step(10, "hwido_totp vault hook import", False, str(e))

    print(f"\nv32.4-C: {10 - FAILS}/10 pass")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
