"""v32.3-H2: Self-healing resolver registry."""
from __future__ import annotations

import json
import logging
import os
import random
import sqlite3
import subprocess
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("hwido.self_healing")

_REGISTRY: Optional["ResolverRegistry"] = None


def _enabled() -> bool:
    return (os.getenv("HWIDO_SELF_HEALING", "1") or "1").strip().lower() not in (
        "0",
        "false",
        "off",
        "no",
    )


@dataclass
class ResolverResult:
    recovered: bool = False
    category: str = ""
    message: str = ""
    action_taken: str = ""
    retry: bool = False
    context: Dict[str, Any] = field(default_factory=dict)


class ResolverRegistry:
    def __init__(self, memory_mgr: Any = None, discord_dm: Optional[Callable[[str], None]] = None):
        self.memory_mgr = memory_mgr
        self.discord_dm = discord_dm
        self._entries: List[Dict[str, Any]] = []
        self._category_resolvers: Dict[str, Callable[[Dict], Dict]] = {}
        self._attempt_cache: Dict[str, Tuple[int, float]] = {}
        self._fail_streak: Dict[str, int] = defaultdict(int)
        self._events: deque = deque(maxlen=500)
        self._lock = threading.Lock()
        self.logger = logger

    def attach_memory(self, memory_mgr: Any) -> None:
        self.memory_mgr = memory_mgr
        self._ensure_tables()

    def _ensure_tables(self) -> None:
        if not self.memory_mgr:
            return
        try:
            conn = sqlite3.connect(self.memory_mgr.db_path, timeout=10)
            conn.execute(
                """CREATE TABLE IF NOT EXISTS self_healing_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL,
                category TEXT,
                status TEXT,
                detail TEXT,
                recovered INTEGER,
                context_json TEXT
            )"""
            )
            cols = {r[1] for r in conn.execute("PRAGMA table_info(self_healing_events)").fetchall()}
            if "status" not in cols:
                try:
                    conn.execute("ALTER TABLE self_healing_events ADD COLUMN status TEXT")
                except sqlite3.OperationalError:
                    pass
            if "detail" not in cols:
                try:
                    conn.execute("ALTER TABLE self_healing_events ADD COLUMN detail TEXT")
                except sqlite3.OperationalError:
                    pass
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_healing_ts ON self_healing_events(ts)"
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS self_healing_attempts (
                category TEXT PRIMARY KEY,
                attempt_count INTEGER NOT NULL DEFAULT 0,
                window_start REAL NOT NULL
            )"""
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug("[SelfHealing] schema: %s", e)

    def register_category(self, category: str, resolver: Callable[[Dict], Dict]) -> None:
        self._category_resolvers[category] = resolver

    def resolve_category(self, category: str, context: Optional[Dict] = None) -> Dict[str, Any]:
        """P4: category 직접 위임 (brain HTTP 코드 등)."""
        if not _enabled():
            return {"status": "disabled", "category": category}
        ctx = dict(context or {})
        streak_limit = int(os.getenv("HWIDO_HEALING_STREAK_ALERT", "3") or 3)
        with self._lock:
            ev: Dict[str, Any] = {"ts": time.time(), "category": category, "context": ctx}
            try:
                resolver = self._category_resolvers.get(category)
                if not resolver:
                    ev["status"] = "no_resolver"
                    return ev
                result = resolver(ctx)
                ok = bool(result.get("ok"))
                ev["status"] = "resolved" if ok else "failed"
                ev["detail"] = result
                if ok:
                    self._fail_streak[category] = 0
                else:
                    self._fail_streak[category] += 1
                    if self._fail_streak[category] >= streak_limit and self.discord_dm:
                        try:
                            self.discord_dm(f"HWIDO self-heal 3x fail: {category}")
                        except Exception:
                            pass
                return ev
            except Exception as e:
                ev["status"] = "exception"
                ev["error"] = str(e)
                return ev
            finally:
                self._events.append(ev)
                self._persist_event_v2(ev)

    def _persist_event_v2(self, ev: Dict[str, Any]) -> None:
        if not self.memory_mgr:
            return
        try:
            conn = sqlite3.connect(self.memory_mgr.db_path, timeout=8)
            detail = str(ev.get("detail") or ev.get("error") or "")[:4000]
            recovered = 1 if ev.get("status") == "resolved" else 0
            conn.execute(
                "INSERT INTO self_healing_events (ts, category, status, detail, recovered, context_json) "
                "VALUES (?,?,?,?,?,?)",
                (
                    ev.get("ts", time.time()),
                    ev.get("category", ""),
                    ev.get("status", ""),
                    detail,
                    recovered,
                    json.dumps(ev.get("context") or {}, ensure_ascii=False)[:2000],
                ),
            )
            conn.commit()
            conn.close()
        except Exception:
            pass

    def _fallback_swap_provider(
        self, ctx: Dict, reason: str = "gemini_401_no_refresh"
    ) -> ResolverResult:
        """Gemini 401 시 OpenRouter/로컬 임베딩 폴백 (refresh_oauth_token 없을 때)."""
        os.environ["HWIDO_LLM_FORCE_FALLBACK"] = "openrouter"
        os.environ.setdefault("HWIDO_LOCAL_EMBEDDINGS", "1")
        if self.memory_mgr:
            self.memory_mgr.set_system_kv("hwido_llm_force_fallback", "openrouter")
        return ResolverResult(
            recovered=True,
            category="gemini_401",
            action_taken="fallback_openrouter",
            message=f"Gemini 401 — {reason}",
            retry=True,
            context=dict(ctx or {}),
        )

    def _resolve_gemini_401(self, ctx: Optional[Dict] = None) -> ResolverResult:
        ctx = dict(ctx or {})
        try:
            import hwido_startup_sync as sync

            if hasattr(sync, "refresh_oauth_token"):
                ok = bool(sync.refresh_oauth_token())
                if ok:
                    return ResolverResult(
                        recovered=True,
                        category="gemini_401",
                        action_taken="oauth_refreshed",
                        retry=True,
                        context=ctx,
                    )
        except Exception as e:
            self.logger.warning("oauth_refresh_failed: %s", e)
        return self._fallback_swap_provider(ctx, reason="gemini_401_no_refresh")

    def daily_digest(self) -> str:
        cutoff = time.time() - 86400
        recent = [e for e in self._events if float(e.get("ts") or 0) >= cutoff]
        if not recent and self.memory_mgr:
            try:
                conn = sqlite3.connect(self.memory_mgr.db_path, timeout=8)
                rows = conn.execute(
                    "SELECT category, status FROM self_healing_events WHERE ts >= ?",
                    (cutoff,),
                ).fetchall()
                conn.close()
                for cat, st in rows:
                    recent.append(
                        {
                            "ts": cutoff,
                            "category": cat,
                            "status": st or "failed",
                        }
                    )
            except Exception:
                pass
        if not recent:
            return "[자가치유] 최근 24h 무장애"
        by_cat: Dict[str, Dict[str, int]] = defaultdict(lambda: {"ok": 0, "fail": 0})
        for e in recent:
            k = "ok" if e.get("status") == "resolved" else "fail"
            by_cat[e.get("category", "?")][k] += 1
        lines = [f"  {c}: ok={v['ok']} fail={v['fail']}" for c, v in by_cat.items()]
        return "[자가치유 24h]\n" + "\n".join(lines)

    def register(
        self,
        category: str,
        detector: Callable[[Exception], bool],
        resolver: Callable[[Exception, Dict], ResolverResult],
        max_attempts: int = 3,
        cooldown_sec: float = 60,
    ) -> None:
        self._entries.append(
            {
                "category": category,
                "detector": detector,
                "resolver": resolver,
                "max_attempts": max_attempts,
                "cooldown_sec": cooldown_sec,
            }
        )

    def _attempt_allowed(self, category: str, max_attempts: int, cooldown_sec: float) -> bool:
        now = time.time()
        if self.memory_mgr:
            try:
                conn = sqlite3.connect(self.memory_mgr.db_path, timeout=5)
                row = conn.execute(
                    "SELECT attempt_count, window_start FROM self_healing_attempts WHERE category=?",
                    (category,),
                ).fetchone()
                if row:
                    cnt, ws = int(row[0]), float(row[1])
                    if now - ws > cooldown_sec:
                        cnt, ws = 0, now
                    if cnt >= max_attempts:
                        conn.close()
                        return False
                    conn.execute(
                        "INSERT INTO self_healing_attempts (category, attempt_count, window_start) "
                        "VALUES (?,?,?) ON CONFLICT(category) DO UPDATE SET "
                        "attempt_count=excluded.attempt_count, window_start=excluded.window_start",
                        (category, cnt + 1, ws if cnt else now),
                    )
                    conn.commit()
                else:
                    conn.execute(
                        "INSERT INTO self_healing_attempts (category, attempt_count, window_start) "
                        "VALUES (?,?,?)",
                        (category, 1, now),
                    )
                    conn.commit()
                conn.close()
                return True
            except Exception:
                pass
        key = category
        cnt, ws = self._attempt_cache.get(key, (0, now))
        if now - ws > cooldown_sec:
            cnt, ws = 0, now
        if cnt >= max_attempts:
            return False
        self._attempt_cache[key] = (cnt + 1, ws if cnt else now)
        return True

    def _log_event(self, category: str, recovered: bool, context: Dict) -> None:
        if not self.memory_mgr:
            return
        try:
            conn = sqlite3.connect(self.memory_mgr.db_path, timeout=8)
            conn.execute(
                "INSERT INTO self_healing_events (category, recovered, ts, context_json) VALUES (?,?,?,?)",
                (category, 1 if recovered else 0, time.time(), json.dumps(context, ensure_ascii=False)[:4000]),
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug("[SelfHealing] log_event: %s", e)

    def resolve_exception(self, exception: Exception, context: Optional[Dict] = None) -> ResolverResult:
        if not _enabled():
            return ResolverResult(recovered=False, message="self_healing_disabled")
        ctx = dict(context or {})
        exc = exception
        for entry in self._entries:
            try:
                if not entry["detector"](exc):
                    continue
                cat = entry["category"]
                if not self._attempt_allowed(cat, entry["max_attempts"], entry["cooldown_sec"]):
                    return ResolverResult(
                        recovered=False,
                        category=cat,
                        message="max_attempts_in_cooldown",
                    )
                try:
                    result = entry["resolver"](exc, ctx)
                except Exception as re:
                    logger.debug("[SelfHealing] resolver %s: %s", cat, re)
                    result = ResolverResult(
                        recovered=False,
                        category=cat,
                        message=str(re),
                    )
                result.category = cat
                self._log_event(cat, result.recovered, ctx)
                if not result.recovered and self._should_discord_alert(cat):
                    self._discord_alert(cat, result.message)
                return result
            except Exception:
                continue
        return ResolverResult(recovered=False, message="no_matching_resolver")

    def _should_discord_alert(self, category: str) -> bool:
        if os.getenv("HWIDO_HEALING_DISCORD_ALERT", "0").strip().lower() not in (
            "1",
            "true",
            "yes",
            "on",
        ):
            return False
        try:
            conn = sqlite3.connect(self.memory_mgr.db_path, timeout=5)
            n = conn.execute(
                "SELECT COUNT(*) FROM self_healing_events WHERE category=? AND recovered=0 "
                "AND ts > ?",
                (category, time.time() - 3600),
            ).fetchone()[0]
            conn.close()
            return int(n or 0) >= 3
        except Exception:
            return False

    def _discord_alert(self, category: str, msg: str) -> None:
        logger.warning("[SelfHealing] Discord alert %s: %s", category, msg[:200])

    def daily_digest_line(self, memory_mgr: Any) -> str:
        if os.getenv("HWIDO_HEALING_DAILY_DIGEST", "1").strip().lower() in (
            "0",
            "false",
            "off",
            "no",
        ):
            return ""
        self.attach_memory(memory_mgr)
        line = self.daily_digest()
        if line.startswith("[자가치유] 최근 24h 무장애"):
            return ""
        return line

    def format_diagnose_report(self, memory_mgr: Any, hours: float = 24) -> str:
        since = time.time() - hours * 3600
        try:
            conn = sqlite3.connect(memory_mgr.db_path, timeout=10)
            rows = conn.execute(
                "SELECT category, recovered FROM self_healing_events WHERE ts >= ? ORDER BY ts DESC",
                (since,),
            ).fetchall()
            conn.close()
        except Exception as e:
            return f"[진단] DB 조회 실패: {e}"
        if not rows:
            return f"[DIAG] last {int(hours)}h: 0 events (OK)"
        from collections import Counter

        cats = Counter(c for c, _ in rows)
        ok = sum(1 for _, r in rows if r)
        lines = [
            f"[DIAG v32.3] last {int(hours)}h events={len(rows)} recovered={ok}",
            "Top categories:",
        ]
        for cat, n in cats.most_common(5):
            sub = [r for c, r in rows if c == cat]
            rate = 100.0 * sum(sub) / len(sub) if sub else 0
            lines.append(f"  - {cat}: {n}x (success {rate:.0f}%)")
        if hours <= 25:
            lines.append("Hint: !diag 7d for weekly stats")
        return "\n".join(lines)


def _register_defaults(reg: ResolverRegistry) -> None:
    def _det_gemini401(exc: Exception) -> bool:
        s = str(exc)
        return "401" in s or "API_KEY_INVALID" in s

    def _res_gemini401(exc: Exception, ctx: Dict) -> ResolverResult:
        return reg._resolve_gemini_401(ctx)

    reg.register("gemini_401", _det_gemini401, _res_gemini401)

    def _det_ollama(exc: Exception) -> bool:
        s = str(exc)
        return "ConnectionRefused" in s and "11434" in s

    def _res_ollama(exc: Exception, ctx: Dict) -> ResolverResult:
        for delay in (5, 15, 45):
            try:
                subprocess.Popen(
                    ["ollama", "serve"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except Exception:
                pass
            time.sleep(min(delay, 8))
            try:
                import urllib.request

                with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=2):
                    return ResolverResult(
                        recovered=True,
                        action_taken="ollama_serve_started",
                        retry=True,
                    )
            except Exception:
                continue
        return ResolverResult(recovered=False, message="ollama still down")

    reg.register("ollama_down", _det_ollama, _res_ollama, max_attempts=3, cooldown_sec=120)

    def _det_chroma(exc: Exception) -> bool:
        s = str(exc).lower()
        return "database is locked" in s and "chroma" in s

    def _res_chroma(exc: Exception, ctx: Dict) -> ResolverResult:
        for _ in range(3):
            time.sleep(5)
        os.environ["HWIDO_CHROMA_SQLITE_FALLBACK"] = "1"
        return ResolverResult(
            recovered=True,
            action_taken="chroma_fallback_axiom_sqlite",
            message="Chroma locked — SQLite axiom fallback",
        )

    reg.register("chroma_locked", _det_chroma, _res_chroma)

    def _det_discord401(exc: Exception) -> bool:
        s = str(exc).lower()
        return "401" in str(exc) and "discord" in s

    def _res_discord401(exc: Exception, ctx: Dict) -> ResolverResult:
        butler = ctx.get("butler")
        if butler is not None:
            butler._discord_ready = False
        return ResolverResult(
            recovered=True,
            action_taken="discord_disabled",
            message=".env DISCORD_BOT_TOKEN 재발급 필요",
        )

    reg.register("discord_token_invalid", _det_discord401, _res_discord401)

    def _det_sqlite_busy(exc: Exception) -> bool:
        return isinstance(exc, sqlite3.OperationalError) and "locked" in str(exc).lower()

    def _res_sqlite_busy(exc: Exception, ctx: Dict) -> ResolverResult:
        for i in range(5):
            time.sleep(random.uniform(0.5, 1.5) * (1.4 ** i))
        return ResolverResult(
            recovered=True,
            action_taken="sqlite_backoff_wait",
            retry=True,
            message="sqlite busy backoff",
        )

    reg.register("sqlite_busy", _det_sqlite_busy, _res_sqlite_busy, max_attempts=8, cooldown_sec=30)

    def _det_or429(exc: Exception) -> bool:
        s = str(exc).lower()
        return "429" in str(exc) and "openrouter" in s

    def _res_or429(exc: Exception, ctx: Dict) -> ResolverResult:
        os.environ["HWIDO_OPENROUTER_COOLDOWN_UNTIL"] = str(time.time() + 60)
        return ResolverResult(
            recovered=True,
            action_taken="openrouter_60s_cooldown",
            retry=True,
        )

    reg.register("openrouter_rate_limit", _det_or429, _res_or429)

    def _det_groq429(exc: Exception) -> bool:
        s = str(exc).lower()
        return "429" in str(exc) and "groq" in s

    def _res_groq429(exc: Exception, ctx: Dict) -> ResolverResult:
        os.environ["HWIDO_GROQ_COOLDOWN_UNTIL"] = str(time.time() + 30)
        return ResolverResult(recovered=True, action_taken="groq_30s_cooldown", retry=True)

    reg.register("groq_rate_limit", _det_groq429, _res_groq429)

    def _det_embed_quota(exc: Exception) -> bool:
        s = str(exc).lower()
        return "resource_exhausted" in s and "embed" in s

    def _res_embed_quota(exc: Exception, ctx: Dict) -> ResolverResult:
        os.environ["HWIDO_LOCAL_EMBEDDINGS"] = "1"
        return ResolverResult(
            recovered=True,
            action_taken="local_embeddings_fallback",
            message="Gemini embed quota — local embeddings",
            retry=True,
        )

    reg.register("embedding_quota_exhausted", _det_embed_quota, _res_embed_quota)

    def _det_vector_pruner(exc: Exception) -> bool:
        s = str(exc).lower()
        return "vector_pruner" in s or "vector_pruner_chroma" in s

    def _res_vector_pruner(exc: Exception, ctx: Dict) -> ResolverResult:
        defer = time.time() + 3600
        if reg.memory_mgr:
            reg.memory_mgr.set_system_kv("vector_pruner_defer_until", str(defer))
        return ResolverResult(
            recovered=False,
            action_taken="defer_next_cycle",
            message="vector pruner deferred 1h",
            retry=True,
        )

    def _det_totp_decrypt(exc: Exception) -> bool:
        return type(exc).__name__ == "TOTPVaultDecryptError" or "TOTPVaultDecrypt" in type(
            exc
        ).__name__

    def _res_totp_decrypt(exc: Exception, ctx: Dict) -> ResolverResult:
        if reg.memory_mgr:
            reg.memory_mgr.set_system_kv("totp_kek_alert", "1")
        return ResolverResult(
            recovered=False,
            action_taken="master_kek_required",
            message="TOTP KEK lost — P0 master alert",
            retry=False,
        )

    reg.register("vector_pruner_failed", _det_vector_pruner, _res_vector_pruner)
    reg.register("totp_decrypt_failed", _det_totp_decrypt, _res_totp_decrypt)

    def _r_gemini_ctx(ctx: Dict) -> Dict:
        r = reg._resolve_gemini_401(ctx)
        return {
            "ok": r.recovered,
            "action": r.action_taken,
            "err": r.message,
        }

    def _r_ollama_ctx(ctx: Dict) -> Dict:
        try:
            subprocess.Popen(
                ["ollama", "serve"],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            time.sleep(2.0)
            return {"ok": True, "action": "ollama_serve_restart"}
        except Exception as e:
            return {"ok": False, "err": str(e)}

    def _r_chroma_ctx(ctx: Dict) -> Dict:
        for i in range(3):
            time.sleep(0.5 * (2**i))
        os.environ["HWIDO_CHROMA_SQLITE_FALLBACK"] = "1"
        return {"ok": True, "action": "chroma_backoff"}

    def _r_dc_ctx(ctx: Dict) -> Dict:
        if reg.memory_mgr:
            reg.memory_mgr.set_system_kv("hwido_discord_disabled", "1")
        return {"ok": False, "action": "discord_disabled_until_master"}

    def _r_sqlite_ctx(ctx: Dict) -> Dict:
        db_path = ctx.get("db_path") or (reg.memory_mgr.db_path if reg.memory_mgr else "")
        for i in range(3):
            time.sleep(0.3 * (2**i))
            try:
                with sqlite3.connect(db_path, timeout=5.0) as c:
                    c.execute("SELECT 1")
                return {"ok": True, "attempts": i + 1}
            except Exception:
                continue
        return {"ok": False}

    def _r_or_ctx(ctx: Dict) -> Dict:
        wait = 60
        if reg.memory_mgr:
            reg.memory_mgr.set_system_kv(
                "hwido_openrouter_cooldown_until", str(time.time() + wait)
            )
        return {"ok": True, "action": f"backoff_{wait}s"}

    def _r_groq_ctx(ctx: Dict) -> Dict:
        wait = 30
        if reg.memory_mgr:
            reg.memory_mgr.set_system_kv(
                "hwido_groq_cooldown_until", str(time.time() + wait)
            )
        return {"ok": True, "action": f"backoff_{wait}s"}

    def _r_emb_ctx(ctx: Dict) -> Dict:
        os.environ["HWIDO_LOCAL_EMBEDDINGS"] = "1"
        if reg.memory_mgr:
            reg.memory_mgr.set_system_kv("hwido_embedding_fallback", "local_sbert")
        return {"ok": True, "action": "local_sbert_fallback"}

    reg.register_category("gemini_401", _r_gemini_ctx)
    reg.register_category("ollama_down", _r_ollama_ctx)
    reg.register_category("chroma_locked", _r_chroma_ctx)
    reg.register_category("discord_token_invalid", _r_dc_ctx)
    reg.register_category("sqlite_busy", _r_sqlite_ctx)
    reg.register_category("openrouter_rate_limit", _r_or_ctx)
    reg.register_category("groq_rate_limit", _r_groq_ctx)
    reg.register_category("embedding_quota_exhausted", _r_emb_ctx)

    def _r_vp_ctx(ctx: Dict) -> Dict:
        if reg.memory_mgr:
            reg.memory_mgr.set_system_kv(
                "vector_pruner_defer_until", str(time.time() + 3600)
            )
        return {"ok": False, "action": "defer_next_cycle"}

    def _r_totp_ctx(ctx: Dict) -> Dict:
        if reg.memory_mgr:
            reg.memory_mgr.set_system_kv("totp_kek_alert", "1")
        return {"ok": False, "action": "master_kek_required", "p0": True}

    reg.register_category("vector_pruner_failed", _r_vp_ctx)
    reg.register_category("totp_decrypt_failed", _r_totp_ctx)


def get_global_registry(memory_mgr: Any = None) -> ResolverRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = ResolverRegistry(memory_mgr)
        _register_defaults(_REGISTRY)
    if memory_mgr is not None:
        _REGISTRY.attach_memory(memory_mgr)
    return _REGISTRY


def heal_exception(
    exc: Exception,
    context: Optional[Dict] = None,
    memory_mgr: Any = None,
) -> ResolverResult:
    """Brain/kernel 공통 — resolver 자체 예외는 삼킴."""
    if not _enabled():
        return ResolverResult(recovered=False)
    try:
        reg = get_global_registry(memory_mgr)
        return reg.resolve_exception(exc, context)
    except Exception as e:
        logger.debug("[SelfHealing] heal_exception: %s", e)
        return ResolverResult(recovered=False, message=str(e))


def heal_http_status(
    status_code: int,
    engine: str,
    err: str = "",
    memory_mgr: Any = None,
    extra: Optional[Dict] = None,
) -> None:
    """P5: HTTP 상태 → category resolve_category."""
    if not _enabled():
        return
    mapping = {
        401: {
            "gemini": "gemini_401",
            "openrouter": "gemini_401",
            "groq": "gemini_401",
        },
        429: {
            "openrouter": "openrouter_rate_limit",
            "groq": "groq_rate_limit",
        },
    }
    cat = mapping.get(status_code, {}).get(engine)
    if not cat:
        return
    try:
        ctx = {"http_status": status_code, "err": err, "engine": engine}
        if extra:
            ctx.update(extra)
        reg = get_global_registry(memory_mgr)
        if cat == "sqlite_busy" and memory_mgr:
            ctx["db_path"] = memory_mgr.db_path
        reg.resolve_category(cat, ctx)
    except Exception:
        pass
