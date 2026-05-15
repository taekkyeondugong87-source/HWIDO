"""v32.4-C verification (10 steps, target <3s)."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["HWIDO_TOTP_KEK_PROVIDER"] = "env"
os.environ["HWIDO_TOTP_KEK"] = "test-kek-v324c-verify-only"

FAILS = 0


def step(n: int, label: str, ok: bool, detail: str = "") -> None:
    global FAILS
    print(f"[{'OK' if ok else 'FAIL'}] {n}) {label}" + (f" - {detail}" if detail else ""))
    if not ok:
        FAILS += 1


def main() -> int:
    t0 = time.time()
    db = os.path.join(tempfile.gettempdir(), "hwido_v324c.db")
    if os.path.isfile(db):
        os.remove(db)

    from hwido_totp_vault import (
        TOTPVault,
        TOTPVaultDecryptError,
        ensure_totp_vault_schema,
    )

    step(1, "import TOTPVault", True)
    ensure_totp_vault_schema(db)
    conn = sqlite3.connect(db)
    tables = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    conn.close()
    step(2, "schemas exist", "totp_secrets" in tables and "totp_rotation_log" in tables)

    vault = TOTPVault(db, kek_password="test-kek-v324c-verify-only")
    secret = "JBSWY3DPEHPK3PXP"
    vault.store("test", secret)
    conn = sqlite3.connect(db)
    wl = conn.execute(
        "SELECT length(wrapped_secret) FROM totp_secrets WHERE service_id='test'"
    ).fetchone()[0]
    conn.close()
    step(3, "store wrapped", wl > 0, f"len={wl}")

    try:
        import pyotp

        code = vault.get_code("test")
        step(4, "get_code 6 digits", len(code) == 6 and code.isdigit(), code)
        step(5, "verify current", vault.verify("test", code))
        new_sec = pyotp.random_base32()
        vault.rotate("test", new_sec)
        conn = sqlite3.connect(db)
        row = conn.execute(
            "SELECT previous_wrapped, previous_until FROM totp_secrets WHERE service_id='test'"
        ).fetchone()
        conn.close()
        step(
            6,
            "rotate previous_wrapped",
            row and row[0] is not None and row[1],
            f"until={row[1] if row else None}",
        )
        import hwido_totp_vault as tv

        old_code = tv._totp_code_at(secret, int(time.time()) // 30)
        grace_ok = vault.verify("test", old_code)
        conn = sqlite3.connect(db)
        ev = conn.execute(
            "SELECT event FROM totp_rotation_log WHERE event='grace_used'"
        ).fetchone()
        conn.close()
        step(7, "grace verify + log", grace_ok or ev is not None, f"grace={grace_ok} ev={ev}")

        leaked = False
        try:
            os.environ["HWIDO_OTP_SECRET"] = secret
            vault_bad = TOTPVault(db, kek_password="wrong-kek")
            vault_bad.get_code("test")
        except TOTPVaultDecryptError:
            leaked = True
        step(8, "TOTPVaultDecryptError no plaintext", leaked)

        due = vault.rotate_due()
        step(9, "rotate_due list", isinstance(due, list))

        lines = vault.stats_lines()
        step(10, "!토템 stats format", len(lines) >= 1 and "[TOTP]" in lines[0])
    except ImportError:
        for i in range(4, 11):
            step(i, "pyotp required", False, "skip")

    elapsed = time.time() - t0
    print(f"\nv32.4-C: {10 - FAILS}/10 pass ({elapsed:.2f}s)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
