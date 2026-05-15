"""v32.4-C: TOTP vault — Argon2id KEK, AES-GCM, 30d rotation, 24h dual grace."""
from __future__ import annotations

import logging
import os
import secrets
import sqlite3
import time
from typing import List, Optional

logger = logging.getLogger("hwido.totp_vault")

DEFAULT_SERVICE = "hwido"


class TOTPVaultDecryptError(Exception):
    """KEK 복호화 실패 — 평문 secret 노출 금지."""


def _rotation_days() -> int:
    return int(os.getenv("HWIDO_TOTP_ROTATION_DAYS", "30") or 30)


def _grace_hours() -> int:
    return int(os.getenv("HWIDO_TOTP_GRACE_HOURS", "24") or 24)


def _argon2_time() -> int:
    return int(os.getenv("HWIDO_TOTP_KEK_ARGON2_TIME", "3") or 3)


def _argon2_memory_kb() -> int:
    mb = int(os.getenv("HWIDO_TOTP_KEK_ARGON2_MEMORY_MB", "64") or 64)
    return mb * 1024


def ensure_totp_vault_schema(db_path: str) -> None:
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(totp_secrets)").fetchall()]
        if cols and "service_id" not in cols:
            conn.execute("DROP TABLE IF EXISTS totp_secrets")
            conn.execute("DROP TABLE IF EXISTS totp_rotation_log")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS totp_secrets (
            service_id       TEXT PRIMARY KEY,
            wrapped_secret   BLOB NOT NULL,
            kek_salt         BLOB NOT NULL,
            nonce            BLOB NOT NULL,
            rotation_due     INTEGER NOT NULL,
            previous_wrapped BLOB,
            previous_until   INTEGER,
            created_at       INTEGER NOT NULL,
            rotated_at       INTEGER NOT NULL)"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS totp_rotation_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            service_id TEXT NOT NULL,
            event TEXT NOT NULL,
            ts INTEGER NOT NULL,
            detail TEXT)"""
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_trl_ts ON totp_rotation_log(ts)"
        )
        conn.commit()
    finally:
        conn.close()


def _resolve_kek_password(kek_password: Optional[str] = None) -> bytes:
    if kek_password:
        return kek_password.encode("utf-8")
    provider = (os.getenv("HWIDO_TOTP_KEK_PROVIDER") or "keyring").strip().lower()
    if provider == "env":
        raw = (
            os.getenv("HWIDO_TOTP_KEK")
            or os.getenv("HWIDO_TOTP_VAULT_PASSPHRASE")
            or ""
        ).strip()
        if not raw:
            raise TOTPVaultDecryptError("HWIDO_TOTP_KEK not set (env provider)")
        return raw.encode("utf-8")
    if provider == "file":
        path = os.getenv("HWIDO_TOTP_KEK_FILE", "")
        if not path or not os.path.isfile(path):
            raise TOTPVaultDecryptError("HWIDO_TOTP_KEK_FILE missing")
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip().encode("utf-8")
    if provider == "keyring":
        try:
            import keyring

            val = keyring.get_password("hwido", "totp_kek")
            if val:
                return val.encode("utf-8")
        except Exception as e:
            logger.debug("[TOTPVault] keyring: %s", e)
        raw = (os.getenv("HWIDO_TOTP_KEK") or "").strip()
        if raw:
            return raw.encode("utf-8")
        raise TOTPVaultDecryptError("keyring KEK missing; set HWIDO_TOTP_KEK or keyring hwido/totp_kek")
    raise TOTPVaultDecryptError(f"unknown KEK provider: {provider}")


def _derive_key(kek: bytes, salt: bytes) -> bytes:
    try:
        from argon2.low_level import Type, hash_secret_raw

        return hash_secret_raw(
            secret=kek,
            salt=salt,
            time_cost=_argon2_time(),
            memory_cost=_argon2_memory_kb(),
            parallelism=1,
            hash_len=32,
            type=Type.ID,
        )
    except ImportError:
        import hashlib

        return hashlib.scrypt(kek, salt=salt, n=2**14, r=8, p=1, dklen=32)


def _wrap_secret(secret_b32: str, kek: bytes) -> tuple[bytes, bytes, bytes]:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt = secrets.token_bytes(16)
    key = _derive_key(kek, salt)
    nonce = secrets.token_bytes(12)
    wrapped = AESGCM(key).encrypt(nonce, secret_b32.encode("utf-8"), None)
    return wrapped, salt, nonce


def _unwrap_secret(wrapped: bytes, salt: bytes, nonce: bytes, kek: bytes) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    try:
        key = _derive_key(kek, salt)
        return AESGCM(key).decrypt(nonce, wrapped, None).decode("utf-8")
    except Exception as e:
        raise TOTPVaultDecryptError(str(e)) from e


class TOTPVault:
    def __init__(self, db_path: str, kek_password: Optional[str] = None):
        self.db_path = db_path
        self._kek_password = kek_password
        ensure_totp_vault_schema(db_path)

    def _kek(self) -> bytes:
        return _resolve_kek_password(self._kek_password)

    def _log(self, service_id: str, event: str, detail: str = "") -> None:
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            conn.execute(
                """INSERT INTO totp_rotation_log (service_id, event, ts, detail)
                   VALUES (?,?,?,?)""",
                (service_id, event[:64], int(time.time()), detail[:500]),
            )
            conn.commit()
        finally:
            conn.close()

    def store(self, service_id: str, secret_b32: str) -> None:
        kek = self._kek()
        wrapped, salt, nonce = _wrap_secret(secret_b32.strip(), kek)
        now = int(time.time())
        due = now + _rotation_days() * 86400
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            conn.execute(
                """INSERT OR REPLACE INTO totp_secrets
                   (service_id, wrapped_secret, kek_salt, nonce, rotation_due,
                    previous_wrapped, previous_until, created_at, rotated_at)
                   VALUES (?,?,?,?,?,NULL,NULL,?,?)""",
                (service_id, wrapped, salt, nonce, due, now, now),
            )
            conn.commit()
        finally:
            conn.close()
        self._log(service_id, "store", "initial")

    def _decrypt_row(
        self, wrapped: bytes, salt: bytes, nonce: bytes
    ) -> str:
        return _unwrap_secret(wrapped, salt, nonce, self._kek())

    def get_code(self, service_id: str, at_ts: Optional[int] = None) -> str:
        import pyotp

        secret = self._load_active_secret(service_id)
        return pyotp.TOTP(secret).at(at_ts or int(time.time()))

    def _load_active_secret(self, service_id: str) -> str:
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            row = conn.execute(
                """SELECT wrapped_secret, kek_salt, nonce FROM totp_secrets
                   WHERE service_id=?""",
                (service_id,),
            ).fetchone()
        finally:
            conn.close()
        if not row:
            raise TOTPVaultDecryptError(f"no secret for {service_id}")
        return self._decrypt_row(row[0], row[1], row[2])

    def verify(self, service_id: str, code: str) -> bool:
        import pyotp

        c = (code or "").strip().replace(" ", "")
        if not c.isdigit() or len(c) != 6:
            return False
        w = int(os.getenv("HWIDO_OTP_VALID_WINDOW", "1") or 1)
        w = max(0, min(w, 4))
        now = int(time.time())

        def _try_secret(secret: str, grace: bool = False) -> bool:
            try:
                ok = bool(pyotp.TOTP(secret).verify(c, valid_window=w))
                if ok and grace:
                    self._log(service_id, "grace_used", "previous_wrapped")
                return ok
            except Exception:
                return False

        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            row = conn.execute(
                """SELECT wrapped_secret, kek_salt, nonce,
                          previous_wrapped, previous_until
                   FROM totp_secrets WHERE service_id=?""",
                (service_id,),
            ).fetchone()
            conn.close()
        except Exception as e:
            self._log(service_id, "verify_fail", str(e)[:200])
            return False

        if not row:
            return False

        try:
            cur_sec = self._decrypt_row(row[0], row[1], row[2])
            if _try_secret(cur_sec):
                return True
        except TOTPVaultDecryptError:
            self._log(service_id, "verify_fail", "decrypt_current")
            raise

        prev, until = row[3], row[4]
        if prev and until and now <= int(until):
            try:
                prev_sec = self._decrypt_previous(service_id, prev, row[1], row[2])
                return _try_secret(prev_sec, grace=True)
            except TOTPVaultDecryptError:
                self._log(service_id, "verify_fail", "decrypt_previous")
                raise
        self._log(service_id, "verify_fail", "no_match")
        return False

    def _decrypt_previous(
        self, service_id: str, prev_blob: bytes, cur_salt: bytes, cur_nonce: bytes
    ) -> str:
        if prev_blob and len(prev_blob) > 28:
            salt, nonce, ct = prev_blob[:16], prev_blob[16:28], prev_blob[28:]
            return _unwrap_secret(ct, salt, nonce, self._kek())
        if prev_blob and len(prev_blob) > 12:
            return _unwrap_secret(prev_blob[12:], cur_salt, prev_blob[:12], self._kek())
        return self._decrypt_row(prev_blob, cur_salt, cur_nonce)

    def rotate(self, service_id: str, new_secret_b32: str) -> None:
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            row = conn.execute(
                """SELECT wrapped_secret, kek_salt, nonce, rotation_due
                   FROM totp_secrets WHERE service_id=?""",
                (service_id,),
            ).fetchone()
        finally:
            conn.close()

        kek = self._kek()
        wrapped, salt, nonce = _wrap_secret(new_secret_b32.strip(), kek)
        now = int(time.time())
        prev_until = now + _grace_hours() * 3600
        due = now + _rotation_days() * 86400
        prev_pack = None
        created_at = now
        if row:
            prev_pack = row[1] + row[2] + row[0]
            conn2 = sqlite3.connect(self.db_path, timeout=10)
            cr = conn2.execute(
                "SELECT created_at FROM totp_secrets WHERE service_id=?",
                (service_id,),
            ).fetchone()
            conn2.close()
            if cr:
                created_at = int(cr[0])

        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            conn.execute(
                """INSERT OR REPLACE INTO totp_secrets
                   (service_id, wrapped_secret, kek_salt, nonce, rotation_due,
                    previous_wrapped, previous_until, created_at, rotated_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    service_id,
                    wrapped,
                    salt,
                    nonce,
                    due,
                    prev_pack,
                    prev_until,
                    created_at,
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        self._log(service_id, "rotate", f"due={due}")

    def rotate_due(self) -> List[str]:
        now = int(time.time())
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            rows = conn.execute(
                "SELECT service_id FROM totp_secrets WHERE rotation_due <= ?",
                (now + 86400 * 3,),
            ).fetchall()
        finally:
            conn.close()
        return [r[0] for r in rows]

    def stats(self) -> dict:
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            rows = conn.execute(
                """SELECT service_id, rotation_due, previous_until
                   FROM totp_secrets"""
            ).fetchall()
        finally:
            conn.close()
        now = int(time.time())
        services = []
        for sid, due, prev_until in rows:
            services.append(
                {
                    "service_id": sid,
                    "rotation_due_in_h": max(0, (int(due) - now) // 3600),
                    "grace_active": prev_until and now <= int(prev_until),
                }
            )
        return {"services": services, "count": len(services)}

    def stats_lines(self) -> List[str]:
        s = self.stats()
        lines = [f"[TOTP] services={s['count']}"]
        for svc in s["services"][:5]:
            lines.append(
                f"  {svc['service_id']}: rotate_in {svc['rotation_due_in_h']}h "
                f"grace={svc['grace_active']}"
            )
        if not s["services"]:
            lines.append("  (vault empty — store via migrate or !토템 회전)")
        return lines[:4]

    def migrate_plaintext_from_env(self, secret_b32: str, service_id: str = DEFAULT_SERVICE) -> bool:
        if not secret_b32.strip():
            return False
        try:
            self.store(service_id, secret_b32)
            return True
        except TOTPVaultDecryptError as e:
            logger.warning("[TOTPVault] migrate failed: %s", e)
            return False


# Back-compat aliases
TotpVault = TOTPVault


def verify_code_dual(code: str, valid_window: int = 1) -> bool:
    if os.getenv("HWIDO_TOTP_VAULT", "1").strip().lower() in ("0", "false", "off", "no"):
        return _legacy_verify(code, valid_window)
    db = os.getenv("HWIDO_DB_PATH") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "hwido_agi_memory.db"
    )
    try:
        vault = TOTPVault(db)
        return vault.verify(DEFAULT_SERVICE, code)
    except TOTPVaultDecryptError:
        raise
    except Exception as e:
        logger.debug("[TOTPVault] verify_code_dual: %s", e)
        return _legacy_verify(code, valid_window)


def _legacy_verify(code: str, valid_window: int) -> bool:
    raw = (
        os.getenv("HWIDO_TOTP_SECRET") or os.getenv("HWIDO_OTP_SECRET") or ""
    ).strip().strip("\"'")
    if not raw:
        return False
    try:
        import pyotp

        return bool(pyotp.TOTP(raw).verify(code, valid_window=max(0, min(valid_window, 4))))
    except Exception:
        return False
