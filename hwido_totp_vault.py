"""v32.4-C: TOTP secret vault — Argon2id wrap, 30d rotation, 24h dual validity."""
from __future__ import annotations

import base64
import json
import logging
import os
import secrets
import sqlite3
import time
from typing import List, Optional, Tuple

logger = logging.getLogger("hwido.totp_vault")

_ROTATE_DAYS = float(os.getenv("HWIDO_TOTP_ROTATE_DAYS", "30") or 30)
_DUAL_HOURS = float(os.getenv("HWIDO_TOTP_DUAL_HOURS", "24") or 24)


def ensure_totp_vault_schema(db_path: str) -> None:
    """Sprint 1-C1: totp_secrets + totp_rotation_log."""
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS totp_secrets (
            slot TEXT PRIMARY KEY,
            secret_enc BLOB NOT NULL,
            salt BLOB NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            created_ts REAL NOT NULL,
            expires_ts REAL)"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS totp_rotation_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rotated_at REAL NOT NULL,
            from_version INTEGER,
            to_version INTEGER,
            reason TEXT)"""
        )
        conn.commit()
    finally:
        conn.close()


def _kek_bytes() -> Optional[bytes]:
    """Key-encryption key from env passphrase or machine-bound fallback."""
    raw = (
        os.getenv("HWIDO_TOTP_KEK")
        or os.getenv("HWIDO_TOTP_VAULT_PASSPHRASE")
        or ""
    ).strip()
    if not raw:
        return None
    return raw.encode("utf-8")


def _derive_key(kek: bytes, salt: bytes) -> bytes:
    try:
        from argon2.low_level import Type, hash_secret_raw

        return hash_secret_raw(
            secret=kek,
            salt=salt,
            time_cost=2,
            memory_cost=65536,
            parallelism=1,
            hash_len=32,
            type=Type.ID,
        )
    except ImportError:
        import hashlib

        return hashlib.scrypt(kek, salt=salt, n=2**14, r=8, p=1, dklen=32)


def _encrypt_plain(secret_b32: str, kek: bytes) -> Tuple[bytes, bytes]:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt = secrets.token_bytes(16)
    key = _derive_key(kek, salt)
    nonce = secrets.token_bytes(12)
    ct = AESGCM(key).encrypt(nonce, secret_b32.encode("utf-8"), None)
    blob = nonce + ct
    return blob, salt


def _decrypt_blob(blob: bytes, salt: bytes, kek: bytes) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = _derive_key(kek, salt)
    nonce, ct = blob[:12], blob[12:]
    return AESGCM(key).decrypt(nonce, ct, None).decode("utf-8")


class TotpVault:
    def __init__(self, db_path: str):
        self.db_path = db_path
        ensure_totp_vault_schema(db_path)

    def store_slot(self, slot: str, secret_b32: str, version: int, expires_ts: Optional[float]) -> bool:
        kek = _kek_bytes()
        if not kek or not secret_b32.strip():
            return False
        enc, salt = _encrypt_plain(secret_b32.strip(), kek)
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            conn.execute(
                """INSERT OR REPLACE INTO totp_secrets
                   (slot, secret_enc, salt, version, created_ts, expires_ts)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (slot, enc, salt, version, time.time(), expires_ts),
            )
            conn.commit()
            return True
        finally:
            conn.close()

    def load_secrets_for_verify(self) -> List[str]:
        """Current + previous (within dual window) decrypted secrets."""
        kek = _kek_bytes()
        if not kek:
            return []
        now = time.time()
        dual_cutoff = now - _DUAL_HOURS * 3600.0
        out: List[str] = []
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            rows = conn.execute(
                "SELECT slot, secret_enc, salt, expires_ts FROM totp_secrets ORDER BY slot"
            ).fetchall()
            for slot, enc, salt, expires_ts in rows:
                if slot == "previous" and expires_ts and expires_ts < dual_cutoff:
                    continue
                if expires_ts and expires_ts < now and slot == "previous":
                    continue
                try:
                    out.append(_decrypt_blob(enc, salt, kek))
                except Exception as e:
                    logger.debug("[totp_vault] decrypt %s: %s", slot, e)
        finally:
            conn.close()
        return out

    def migrate_plaintext_from_env(self, secret_b32: str) -> bool:
        """One-shot wrap current env secret into vault slot=current."""
        if not secret_b32.strip():
            return False
        ver = 1
        ok = self.store_slot("current", secret_b32, ver, None)
        if ok:
            conn = sqlite3.connect(self.db_path, timeout=10)
            conn.execute(
                """INSERT INTO totp_rotation_log (rotated_at, from_version, to_version, reason)
                   VALUES (?, 0, 1, 'env_migrate')""",
                (time.time(),),
            )
            conn.commit()
            conn.close()
        return ok

    def rotate(self, new_secret_b32: str, reason: str = "scheduled") -> bool:
        """Move current→previous (24h expiry), store new current."""
        if not new_secret_b32.strip():
            return False
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            cur = conn.execute(
                "SELECT secret_enc, salt, version FROM totp_secrets WHERE slot='current'"
            ).fetchone()
            prev_ver = int(cur[2]) if cur else 0
            new_ver = prev_ver + 1
            expires_prev = time.time() + _DUAL_HOURS * 3600.0
            if cur:
                conn.execute(
                    """INSERT OR REPLACE INTO totp_secrets
                       (slot, secret_enc, salt, version, created_ts, expires_ts)
                       VALUES ('previous', ?, ?, ?, ?, ?)""",
                    (cur[0], cur[1], prev_ver, time.time(), expires_prev),
                )
        finally:
            conn.close()
        if not self.store_slot("current", new_secret_b32, new_ver, None):
            return False
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.execute(
            """INSERT INTO totp_rotation_log (rotated_at, from_version, to_version, reason)
               VALUES (?, ?, ?, ?)""",
            (time.time(), prev_ver, new_ver, reason[:200]),
        )
        conn.commit()
        conn.close()
        return True

    def needs_rotation(self) -> bool:
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            row = conn.execute(
                "SELECT created_ts FROM totp_secrets WHERE slot='current' LIMIT 1"
            ).fetchone()
        finally:
            conn.close()
        if not row:
            return False
        return (time.time() - float(row[0])) > _ROTATE_DAYS * 86400.0


def verify_code_dual(code: str, valid_window: int = 1) -> bool:
    """Vault-first TOTP verify; falls back to env plaintext."""
    c = (code or "").strip().replace(" ", "")
    if not c.isdigit() or len(c) != 6:
        return False
    try:
        import pyotp
    except ImportError:
        return False

    db = os.getenv("HWIDO_DB_PATH") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "hwido_agi_memory.db"
    )
    vault = TotpVault(db)
    secrets_list = vault.load_secrets_for_verify()
    w = max(0, min(valid_window, 4))
    for raw in secrets_list:
        try:
            if pyotp.TOTP(raw).verify(c, valid_window=w):
                return True
        except Exception:
            continue
    legacy = (
        os.getenv("HWIDO_TOTP_SECRET") or os.getenv("HWIDO_OTP_SECRET") or ""
    ).strip().strip("\"'")
    if legacy:
        try:
            return bool(pyotp.TOTP(legacy).verify(c, valid_window=w))
        except Exception:
            pass
    return False
