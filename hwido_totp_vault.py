"""v32.4-C: TOTP vault — Argon2id KEK, AES-GCM, rotation, 24h grace (Hardening-α)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets
import sqlite3
import struct
import time
from typing import List, Optional, Tuple

logger = logging.getLogger("hwido.totp_vault")

DEFAULT_SERVICE = "hwido"
_KEYRING_SERVICE = "hwido_totp"
_KEYRING_USER = "master_kek"
_LEGACY_KEYRING_SERVICE = "hwido"
_LEGACY_KEYRING_USER = "totp_kek"


class TOTPVaultError(Exception):
    pass


class TOTPVaultDecryptError(TOTPVaultError):
    """평문/길이 정보 절대 노출 금지."""

    def __init__(self) -> None:
        super().__init__("totp_decrypt_failed")


def _rotation_days() -> int:
    return int(os.getenv("HWIDO_TOTP_ROTATION_DAYS", "30") or 30)


def _grace_hours() -> int:
    return int(os.getenv("HWIDO_TOTP_GRACE_HOURS", "24") or 24)


def _argon2_time() -> int:
    return int(os.getenv("HWIDO_TOTP_KEK_ARGON2_TIME", "3") or 3)


def _argon2_memory_kb() -> int:
    mb = int(os.getenv("HWIDO_TOTP_KEK_ARGON2_MEMORY_MB", "64") or 64)
    return mb * 1024


def _connect(db_path: str) -> sqlite3.Connection:
    return sqlite3.connect(db_path, timeout=5.0, isolation_level=None)


def migrate_keyring_v32_4(log: Optional[logging.Logger] = None) -> None:
    """C-10: hwido/totp_kek → hwido_totp/master_kek."""
    lg = log or logger
    try:
        import keyring

        if keyring.get_password(_KEYRING_SERVICE, _KEYRING_USER):
            return
        old = keyring.get_password(_LEGACY_KEYRING_SERVICE, _LEGACY_KEYRING_USER)
        if old:
            keyring.set_password(_KEYRING_SERVICE, _KEYRING_USER, old)
            lg.info("keyring_migrated: hwido/totp_kek -> hwido_totp/master_kek")
    except Exception as e:
        lg.warning("keyring_migration_skipped: %s", type(e).__name__)


def ensure_totp_vault_schema(db_path: str) -> None:
    conn = _connect(db_path)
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
        conn.execute("CREATE INDEX IF NOT EXISTS idx_trl_ts ON totp_rotation_log(ts)")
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
            raise TOTPVaultDecryptError()
        return raw.encode("utf-8")
    if provider == "file":
        path = os.getenv("HWIDO_TOTP_KEK_FILE", "")
        if not path or not os.path.isfile(path):
            raise TOTPVaultDecryptError()
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip().encode("utf-8")
    if provider == "keyring":
        migrate_keyring_v32_4()
        try:
            import keyring

            val = keyring.get_password(_KEYRING_SERVICE, _KEYRING_USER)
            if val:
                return val.encode("utf-8")
        except Exception as e:
            logger.debug("[TOTPVault] keyring: %s", type(e).__name__)
        raw = (os.getenv("HWIDO_TOTP_KEK") or "").strip()
        if raw:
            return raw.encode("utf-8")
        raise TOTPVaultDecryptError()
    raise TOTPVaultDecryptError()


def _derive_key(kek: bytes, salt: bytes) -> bytes:
    try:
        from argon2.low_level import Type, hash_secret_raw

        return hash_secret_raw(
            secret=kek,
            salt=salt,
            time_cost=_argon2_time(),
            memory_cost=_argon2_memory_kb(),
            parallelism=2,
            hash_len=32,
            type=Type.ID,
        )
    except ImportError:
        return hashlib.scrypt(kek, salt=salt, n=2**14, r=8, p=1, dklen=32)


def _wrap_secret(secret_b32: str, kek: bytes) -> Tuple[bytes, bytes, bytes]:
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
    except Exception:
        raise TOTPVaultDecryptError()


def _totp_code_at(secret_b32: str, counter: int) -> str:
    try:
        key = base64.b32decode(secret_b32.upper().replace(" ", ""), casefold=True)
    except Exception:
        return ""
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    o = digest[-1] & 0x0F
    truncated = (
        (digest[o] & 0x7F) << 24
        | (digest[o + 1] & 0xFF) << 16
        | (digest[o + 2] & 0xFF) << 8
        | (digest[o + 3] & 0xFF)
    )
    return str(truncated % 1_000_000).zfill(6)


def verify_secret_constant_time(
    secret_b32: str, code: str, now: int, window: int = 1
) -> bool:
    """HMAC-SHA1 TOTP + hmac.compare_digest (±window steps)."""
    target = str(code).zfill(6)
    if len(target) != 6 or not target.isdigit():
        return False
    for offset in range(-window, window + 1):
        counter = (now // 30) + offset
        candidate = _totp_code_at(secret_b32, counter)
        if candidate and hmac.compare_digest(candidate, target):
            return True
    return False


class TOTPVault:
    def __init__(self, db_path: str, kek_password: Optional[str] = None):
        self.db_path = db_path
        self._kek_password = kek_password
        ensure_totp_vault_schema(db_path)

    def _kek(self) -> bytes:
        return _resolve_kek_password(self._kek_password)

    def _heal_forward(self, category: str, **detail: object) -> None:
        try:
            from hwido_self_healing import heal_exception

            heal_exception(
                RuntimeError(f"{category}: {detail}"),
                {"category_hint": category, **{k: str(v) for k, v in detail.items()}},
            )
        except Exception:
            pass

    def _log(self, service_id: str, event: str, detail: str = "") -> None:
        conn = _connect(self.db_path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """INSERT INTO totp_rotation_log (service_id, event, ts, detail)
                   VALUES (?,?,?,?)""",
                (service_id, event[:64], int(time.time()), detail[:500]),
            )
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
        finally:
            conn.close()

    def store(self, service_id: str, secret_b32: str) -> None:
        kek = self._kek()
        wrapped, salt, nonce = _wrap_secret(secret_b32.strip(), kek)
        now = int(time.time())
        due = now + _rotation_days() * 86400
        conn = _connect(self.db_path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """INSERT OR REPLACE INTO totp_secrets
                   (service_id, wrapped_secret, kek_salt, nonce, rotation_due,
                    previous_wrapped, previous_until, created_at, rotated_at)
                   VALUES (?,?,?,?,?,NULL,NULL,?,?)""",
                (service_id, wrapped, salt, nonce, due, now, now),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
        self._log(service_id, "store", "initial")

    def _unwrap_current(self, service_id: str) -> str:
        conn = _connect(self.db_path)
        try:
            row = conn.execute(
                """SELECT wrapped_secret, kek_salt, nonce FROM totp_secrets
                   WHERE service_id=?""",
                (service_id,),
            ).fetchone()
        finally:
            conn.close()
        if not row:
            raise TOTPVaultDecryptError()
        return _unwrap_secret(row[0], row[1], row[2], self._kek())

    def _unwrap_pack(self, pack: bytes) -> str:
        if not pack or len(pack) <= 28:
            raise TOTPVaultDecryptError()
        salt, nonce, ct = pack[:16], pack[16:28], pack[28:]
        return _unwrap_secret(ct, salt, nonce, self._kek())

    def _unwrap_previous_if_valid(
        self, service_id: str, now: int
    ) -> Tuple[Optional[str], Optional[int]]:
        conn = _connect(self.db_path)
        try:
            row = conn.execute(
                """SELECT previous_wrapped, previous_until FROM totp_secrets
                   WHERE service_id=?""",
                (service_id,),
            ).fetchone()
            if not row or row[0] is None:
                return None, None
            prev_wrapped, prev_until = row[0], row[1]
            if prev_until is None or int(prev_until) <= now:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    """UPDATE totp_secrets SET previous_wrapped=NULL, previous_until=NULL
                       WHERE service_id=?""",
                    (service_id,),
                )
                conn.execute("COMMIT")
                self._log(
                    service_id,
                    "grace_expired_cleared",
                    f"until_was={prev_until}",
                )
                return None, None
            secret_b32 = self._unwrap_pack(prev_wrapped)
            return secret_b32, int(prev_until)
        except TOTPVaultDecryptError:
            self._heal_forward("totp_decrypt_failed", service_id=service_id, phase="previous")
            return None, None
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            return None, None
        finally:
            conn.close()

    def get_code(self, service_id: str, at_ts: Optional[int] = None) -> str:
        secret = self._unwrap_current(service_id)
        counter = int((at_ts or time.time())) // 30
        return _totp_code_at(secret, counter)

    def verify(self, service_id: str, code: str) -> bool:
        valid_window = 1
        now = int(time.time())
        target = str(code).strip().replace(" ", "").zfill(6)
        if len(target) != 6 or not target.isdigit():
            return False
        try:
            current_secret = self._unwrap_current(service_id)
        except TOTPVaultDecryptError:
            self._heal_forward("totp_decrypt_failed", service_id=service_id)
            return False

        if verify_secret_constant_time(current_secret, target, now, valid_window):
            return True

        prev_secret, prev_until = self._unwrap_previous_if_valid(service_id, now)
        if not prev_secret:
            self._log(service_id, "verify_fail", "no_match")
            return False
        if verify_secret_constant_time(prev_secret, target, now, valid_window):
            self._log(service_id, "grace_used", f"until={prev_until}")
            return True
        self._log(service_id, "verify_fail", "no_match")
        return False

    def rotate(self, service_id: str, new_secret_b32: str) -> None:
        conn = _connect(self.db_path)
        try:
            row = conn.execute(
                """SELECT wrapped_secret, kek_salt, nonce, created_at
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
            created_at = int(row[3])

        conn = _connect(self.db_path)
        try:
            conn.execute("BEGIN IMMEDIATE")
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
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
        self._log(service_id, "rotate", f"due={due}")

    def rotate_due(self, within_days: int = 3) -> List[str]:
        now = int(time.time())
        conn = _connect(self.db_path)
        try:
            rows = conn.execute(
                "SELECT service_id FROM totp_secrets WHERE rotation_due <= ?",
                (now + within_days * 86400,),
            ).fetchall()
        finally:
            conn.close()
        return [r[0] for r in rows]

    def stats(self) -> dict:
        conn = _connect(self.db_path)
        try:
            rows = conn.execute(
                "SELECT service_id, rotation_due, previous_until FROM totp_secrets"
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
        except TOTPVaultDecryptError:
            logger.warning("[TOTPVault] migrate failed")
            return False


TotpVault = TOTPVault


def verify_code_dual(code: str, valid_window: int = 1) -> bool:
    del valid_window
    if os.getenv("HWIDO_TOTP_VAULT", "1").strip().lower() in ("0", "false", "off", "no"):
        return _legacy_verify(code)
    db = os.getenv("HWIDO_DB_PATH") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "hwido_agi_memory.db"
    )
    try:
        vault = TOTPVault(db)
        return vault.verify(DEFAULT_SERVICE, code)
    except TOTPVaultDecryptError:
        raise
    except Exception as e:
        logger.debug("[TOTPVault] verify_code_dual: %s", type(e).__name__)
        return _legacy_verify(code)


def _legacy_verify(code: str) -> bool:
    try:
        from hwido_totp import get_totp_secret_secure

        raw = (get_totp_secret_secure() or "").strip()
    except Exception:
        raw = (
            os.getenv("HWIDO_TOTP_SECRET") or os.getenv("HWIDO_OTP_SECRET") or ""
        ).strip().strip("\"'")
    if not raw:
        return False
    return verify_secret_constant_time(raw, code, int(time.time()), window=1)


if __name__ == "__main__":
    import tempfile

    db = os.path.join(tempfile.gettempdir(), "totp_vault_smoke.db")
    v = TOTPVault(db, kek_password="smoke-test-kek")
    sec = "JBSWY3DPEHPK3PXP"
    v.store("smoke", sec)
    c = v.get_code("smoke")
    assert v.verify("smoke", c)
    print("totp_vault smoke OK", c)
