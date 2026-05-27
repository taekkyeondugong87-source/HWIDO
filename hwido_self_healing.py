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
from pathlib import Path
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
        self._discord_alert_last_ts: Dict[str, float] = defaultdict(float)
        self._discord_alert_last_streak: Dict[str, int] = defaultdict(int)
        self._events: deque = deque(maxlen=500)
        self._lock = threading.Lock()
        self.logger = logger

    def attach_memory(self, memory_mgr: Any) -> None:
        self.memory_mgr = memory_mgr
        self._ensure_tables()

    def set_discord_dm(self, fn: Optional[Callable[[str], None]]) -> None:
        """C-4 / DEBT-02: healing streak → 마스터 DM (동기 콜백)."""
        self.discord_dm = fn

    def _discord_alert_cooldown_sec(self) -> float:
        try:
            return max(
                300.0,
                float(os.getenv("HWIDO_HEALING_STREAK_ALERT_COOLDOWN_SEC", "1800") or 1800),
            )
        except (TypeError, ValueError):
            return 1800.0

    def _discord_alert_repeat_failures(self) -> int:
        try:
            return max(
                1,
                int(os.getenv("HWIDO_HEALING_STREAK_ALERT_REPEAT_EVERY", "10") or 10),
            )
        except (TypeError, ValueError):
            return 10

    def _alert_key(self, category: str, suffix: str) -> str:
        safe = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in (category or "unknown"))
        return f"hwido_heal_alert_{suffix}_{safe[:48]}"

    def _get_last_alert_meta(self, category: str) -> Tuple[float, int]:
        last_ts = float(self._discord_alert_last_ts.get(category, 0.0) or 0.0)
        last_streak = int(self._discord_alert_last_streak.get(category, 0) or 0)
        if self.memory_mgr is not None:
            try:
                last_ts = float(
                    self.memory_mgr.get_system_kv(self._alert_key(category, "ts"), str(last_ts))
                    or last_ts
                )
            except (TypeError, ValueError):
                pass
            try:
                last_streak = int(
                    self.memory_mgr.get_system_kv(
                        self._alert_key(category, "streak"), str(last_streak)
                    )
                    or last_streak
                )
            except (TypeError, ValueError):
                pass
        return last_ts, last_streak

    def _mark_alert_sent(self, category: str, streak: int, now: float) -> None:
        self._discord_alert_last_ts[category] = now
        self._discord_alert_last_streak[category] = streak
        if self.memory_mgr is not None:
            try:
                self.memory_mgr.set_system_kv(self._alert_key(category, "ts"), f"{now:.3f}")
                self.memory_mgr.set_system_kv(
                    self._alert_key(category, "streak"), str(int(streak))
                )
            except Exception:
                pass

    def _should_send_streak_alert(self, category: str, streak: int, streak_limit: int) -> bool:
        if not self.discord_dm or streak < streak_limit:
            return False
        now = time.time()
        cooldown = self._discord_alert_cooldown_sec()
        repeat_every = self._discord_alert_repeat_failures()
        last_ts, last_streak = self._get_last_alert_meta(category)
        if streak == streak_limit and last_streak < streak_limit:
            self._mark_alert_sent(category, streak, now)
            return True
        if (now - last_ts) < cooldown:
            return False
        if streak < (last_streak + repeat_every):
            return False
        self._mark_alert_sent(category, streak, now)
        return True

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
                    self._discord_alert_last_streak[category] = 0
                    if self.memory_mgr is not None:
                        try:
                            self.memory_mgr.set_system_kv(
                                self._alert_key(category, "streak"), "0"
                            )
                        except Exception:
                            pass
                else:
                    self._fail_streak[category] += 1
                    streak = self._fail_streak[category]
                    if self._should_send_streak_alert(category, streak, streak_limit):
                        try:
                            self.discord_dm(
                                f"HWIDO self-heal fail streak: {category} "
                                f"(streak={streak}, cooldown={int(self._discord_alert_cooldown_sec())}s)"
                            )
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


_PROACTIVE_REGISTERED = False


def auto_recovery_enabled() -> bool:
    """오류·지연·정체 시 휘도가 스스로 복구 시도."""
    if not _enabled():
        return False
    return (os.getenv("HWIDO_AUTO_RECOVERY", "1") or "1").strip().lower() not in (
        "0",
        "false",
        "off",
        "no",
    )


def _heal_cooldown_ok(memory_mgr: Any, kv_key: str, cooldown_sec: float) -> bool:
    if memory_mgr is None:
        return True
    try:
        last = float(memory_mgr.get_system_kv(kv_key, "0") or 0)
        return (time.time() - last) >= max(30.0, cooldown_sec)
    except (TypeError, ValueError):
        return True


def _register_proactive_resolvers(reg: ResolverRegistry) -> None:
    """주기·상태 기반 선제 복구 (예외 없이도 resolve_category 호출)."""
    global _PROACTIVE_REGISTERED
    if _PROACTIVE_REGISTERED:
        return
    _PROACTIVE_REGISTERED = True

    def _r_pdf_stalled(ctx: Dict) -> Dict:
        mm = reg.memory_mgr
        if not mm:
            return {"ok": False, "err": "no_memory"}
        try:
            from hwido_system_load import defer_heavy_learning, set_defer_heavy_learning

            if defer_heavy_learning(mm):
                return {"ok": True, "action": "pdf_deferred_under_load"}
            sched = ctx.get("schedule_pdf_ingest")
            if callable(sched):
                sched(True)
                mm.set_system_kv("hwido_heal_pdf_last_ts", str(time.time()))
                return {"ok": True, "action": "pdf_ingest_scheduled"}
            mm.set_system_kv("hwido_heal_pdf_ingest_pending", "1")
            return {"ok": True, "action": "pdf_ingest_pending"}
        except Exception as e:
            return {"ok": False, "err": str(e)}

    def _r_pdf_path_sync(ctx: Dict) -> Dict:
        mm = reg.memory_mgr
        if not mm:
            return {"ok": False}
        try:
            from hwido_local_pdf_corpus import (
                describe_pdf_corpus_state,
                format_pdf_status_line,
                resolve_pdf_dir,
            )

            d = resolve_pdf_dir()
            st = describe_pdf_corpus_state(mm)
            mm.set_system_kv("hwido_pdf_resolved_dir", str(d))
            mm.set_system_kv("hwido_pdf_active_count", str(st["active"]))
            mm.set_system_kv("hwido_heal_path_sync_ts", str(time.time()))
            line = format_pdf_status_line(mm)
            hud = ctx.get("hud_log")
            if hud and line:
                try:
                    hud(line)
                except Exception:
                    pass
            return {"ok": True, "action": "pdf_path_resync", "line": line[:120]}
        except Exception as e:
            return {"ok": False, "err": str(e)}

    def _r_embed_recover(ctx: Dict) -> Dict:
        mm = reg.memory_mgr
        try:
            from hwido_runtime_env import is_py314_stable_profile

            if is_py314_stable_profile():
                if mm:
                    mm.set_system_kv("hwido_embedding_py314_stable", "1")
                return {"ok": True, "action": "py314_hashing_accept"}
        except Exception:
            pass
        try:
            from hwido_local_embeddings import force_reload_backend, get_status

            force_reload_backend(mm)
            be = (get_status() or {}).get("backend", "")
            if mm:
                mm.set_system_kv("hwido_heal_embed_last_ts", str(time.time()))
            ok = be not in ("", "(none)", "unknown", "failed")
            return {"ok": ok, "action": "embed_force_reload", "backend": be}
        except Exception as e:
            os.environ["HWIDO_LOCAL_EMBEDDINGS"] = "1"
            if mm:
                mm.set_system_kv("hwido_embedding_fallback", "local")
            return {"ok": True, "action": "embed_env_fallback", "err": str(e)[:80]}

    def _r_worker_stall(ctx: Dict) -> Dict:
        mm = reg.memory_mgr
        os.environ.setdefault("HWIDO_LLM_FORCE_FALLBACK", "groq")
        if mm:
            mm.set_system_kv("hwido_llm_force_fallback", "groq")
            mm.set_system_kv("hwido_heal_worker_stall_ts", str(time.time()))
        return {"ok": True, "action": "llm_groq_fallback", "retry": True}

    def _r_db_checkpoint(ctx: Dict) -> Dict:
        maint = ctx.get("db_maint")
        if maint is not None:
            try:
                r = maint.checkpoint_wal(force=False)
                return {"ok": bool((r or {}).get("ok")), "action": "wal_checkpoint"}
            except Exception as e:
                return {"ok": False, "err": str(e)[:80]}
        if reg.memory_mgr:
            reg.memory_mgr.set_system_kv("hwido_heal_db_checkpoint_pending", "1")
        return {"ok": True, "action": "checkpoint_pending"}

    def _r_fail_streak(ctx: Dict) -> Dict:
        if reg.memory_mgr:
            reg.memory_mgr.set_system_kv("hwido_meta_deepen_once", "1")
            reg.memory_mgr.set_system_kv("hwido_rag_boost_topk", "8")
        return {"ok": True, "action": "cognition_soft_recovery"}

    def _r_main_thread_lag(ctx: Dict) -> Dict:
        if reg.memory_mgr:
            reg.memory_mgr.set_system_kv("hwido_heal_main_lag_ts", str(time.time()))
            try:
                from hwido_system_load import set_defer_heavy_learning

                set_defer_heavy_learning(
                    reg.memory_mgr,
                    reason="main_thread_lag",
                )
            except Exception:
                pass
        return {"ok": True, "action": "lag_noted_defer_heavy"}

    reg.register_category("pdf_ingest_stalled", _r_pdf_stalled)
    reg.register_category("pdf_path_sync", _r_pdf_path_sync)
    reg.register_category("embed_backend_recover", _r_embed_recover)
    reg.register_category("worker_stall", _r_worker_stall)
    reg.register_category("db_wal_pressure", _r_db_checkpoint)
    reg.register_category("heal_fail_streak", _r_fail_streak)
    reg.register_category("main_thread_lag", _r_main_thread_lag)


def _probe_recovery_needs(memory_mgr: Any, controller: Any = None) -> List[Dict[str, Any]]:
    """휘도 판단: 지금 복구가 필요한지 신호 수집."""
    needs: List[Dict[str, Any]] = []
    if not auto_recovery_enabled() or memory_mgr is None:
        return needs

    hud_log = None
    if controller is not None:
        try:
            hud = getattr(controller, "hud", None)
            if hud is not None:
                hud_log = hud.append_learning_log
        except Exception:
            pass

    if (os.getenv("HWIDO_AUTO_RECOVERY_PDF", "1") or "1").strip().lower() not in (
        "0",
        "false",
        "off",
        "no",
    ):
        try:
            from hwido_local_pdf_corpus import describe_pdf_corpus_state

            st = describe_pdf_corpus_state(memory_mgr)
            active = int(st.get("active", 0))
            pct = float(st.get("progress_pct", 0) or 0)
            if active > 0 and pct < 0.98:
                defer_pdf = False
                try:
                    from hwido_system_load import defer_heavy_learning

                    defer_pdf = defer_heavy_learning(memory_mgr)
                except Exception:
                    defer_pdf = False
                if not defer_pdf and _heal_cooldown_ok(
                    memory_mgr, "hwido_heal_pdf_last_ts", 900
                ):
                    needs.append(
                        {
                            "category": "pdf_ingest_stalled",
                            "reason": f"PDF {active}권·진행 {int(pct * 100)}%",
                            "context": {
                                "schedule_pdf_ingest": getattr(
                                    controller, "_schedule_local_pdf_ingest", None
                                )
                                if controller
                                else None,
                            },
                        }
                    )
            if _heal_cooldown_ok(memory_mgr, "hwido_heal_path_sync_ts", 1800):
                needs.append(
                    {
                        "category": "pdf_path_sync",
                        "reason": "PDF 경로·활성 권수 동기화",
                        "context": {"hud_log": hud_log},
                    }
                )
        except Exception as e:
            logger.debug("[SelfHealing] pdf probe: %s", e)

    if (os.getenv("HWIDO_AUTO_RECOVERY_EMBED", "1") or "1").strip().lower() not in (
        "0",
        "false",
        "off",
        "no",
    ):
        try:
            from hwido_local_embeddings import get_status as _gs

            be = ((_gs() or {}).get("backend") or "").strip().lower()
            py314_ok = False
            try:
                from hwido_runtime_env import is_py314_stable_profile

                py314_ok = is_py314_stable_profile() and be == "hashing"
            except Exception:
                pass
            if not py314_ok and be in ("", "(none)", "unknown", "failed", "error"):
                if _heal_cooldown_ok(memory_mgr, "hwido_heal_embed_last_ts", 600):
                    needs.append(
                        {
                            "category": "embed_backend_recover",
                            "reason": f"임베딩 백엔드 비정상({be or 'none'})",
                            "context": {},
                        }
                    )
        except Exception as e:
            logger.debug("[SelfHealing] embed probe: %s", e)

    if controller is not None and getattr(controller, "_worker_watchdog_fired", False):
        if _heal_cooldown_ok(memory_mgr, "hwido_heal_worker_stall_ts", 300):
            needs.append(
                {
                    "category": "worker_stall",
                    "reason": "응답 워커 타임아웃",
                    "context": {},
                }
            )

    try:
        lag_ms = float(memory_mgr.get_system_kv("hwido_last_main_lag_ms", "0") or 0)
        lag_thr = float(os.getenv("HWIDO_HEAL_MAIN_LAG_MS", "1800") or 1800)
        lag_cd = int(os.getenv("HWIDO_HEAL_MAIN_LAG_COOLDOWN_SEC", "600") or 600)
        if (
            lag_ms >= lag_thr
            and _heal_cooldown_ok(memory_mgr, "hwido_heal_main_lag_ts", max(120, lag_cd))
        ):
            needs.append(
                {
                    "category": "main_thread_lag",
                    "reason": f"메인 스레드 지연 {lag_ms:.0f}ms",
                    "context": {},
                }
            )
    except (TypeError, ValueError):
        pass

    try:
        cutoff = time.time() - 3600
        conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
        fails = conn.execute(
            "SELECT COUNT(*) FROM self_healing_events WHERE ts >= ? AND recovered = 0",
            (cutoff,),
        ).fetchone()[0]
        conn.close()
        if int(fails or 0) >= 5 and _heal_cooldown_ok(
            memory_mgr, "hwido_heal_fail_streak_ts", 1800
        ):
            needs.append(
                {
                    "category": "heal_fail_streak",
                    "reason": f"1h 내 복구 실패 {int(fails)}건",
                    "context": {},
                }
            )
    except Exception:
        pass

    if controller is not None and getattr(controller, "db_maint", None) is not None:
        try:
            db_path = Path(memory_mgr.db_path)
            wal = db_path.parent / f"{db_path.name}-wal"
            if wal.is_file() and wal.stat().st_size > 80 * 1024 * 1024:
                if _heal_cooldown_ok(memory_mgr, "hwido_heal_db_ckpt_ts", 3600):
                    needs.append(
                        {
                            "category": "db_wal_pressure",
                            "reason": f"WAL {wal.stat().st_size // (1024*1024)}MB",
                            "context": {"db_maint": controller.db_maint},
                        }
                    )
        except Exception:
            pass

    return needs


def judge_and_recover(
    memory_mgr: Any,
    hud_log: Optional[Callable[[str], None]] = None,
    controller: Any = None,
) -> Dict[str, Any]:
    """
    휘도 자가 판단 → 필요 시 category 복구 → 인지 건강(φ/surprise) 점검.
    HWIDO_AUTO_RECOVERY=1 (기본) 일 때 주기 타이머·HUD heavy 에서 호출.
    """
    out: Dict[str, Any] = {
        "signals": [],
        "recovered": [],
        "failed": [],
        "cognition": {},
        "enabled": _enabled(),
        "auto_recovery": auto_recovery_enabled(),
    }
    if not _enabled() or memory_mgr is None:
        return out

    reg = get_global_registry(memory_mgr)
    _register_proactive_resolvers(reg)

    for sig in _probe_recovery_needs(memory_mgr, controller):
        cat = sig["category"]
        ctx = dict(sig.get("context") or {})
        if controller is not None:
            ctx["db_maint"] = getattr(controller, "db_maint", None)
        out["signals"].append({"category": cat, "reason": sig.get("reason", "")})
        try:
            ev = reg.resolve_category(cat, ctx)
            detail = ev.get("detail")
            ok = ev.get("status") == "resolved"
            if isinstance(detail, dict):
                ok = bool(detail.get("ok"))
            if ok:
                out["recovered"].append(cat)
                memory_mgr.set_system_kv(f"hwido_heal_ok_{cat}_ts", str(time.time()))
                action = (
                    detail.get("action") if isinstance(detail, dict) else detail
                )
                msg = (
                    f"[자가치유·판단복구] {cat} — {sig.get('reason', '')} "
                    f"→ {action}"
                )
                if cat == "main_thread_lag" and action == "lag_noted_defer_heavy":
                    logger.debug(msg)
                else:
                    logger.info(msg)
                if hud_log and not (
                    cat == "main_thread_lag" and action == "lag_noted_defer_heavy"
                ):
                    try:
                        hud_log(str(msg)[:220])
                    except Exception:
                        pass
            else:
                out["failed"].append(cat)
        except Exception as e:
            out["failed"].append(cat)
            logger.debug("[SelfHealing] judge %s: %s", cat, e)

    try:
        if (
            memory_mgr.get_system_kv("hwido_heal_pdf_ingest_pending", "") == "1"
            and controller is not None
        ):
            memory_mgr.set_system_kv("hwido_heal_pdf_ingest_pending", "0")
            sched = getattr(controller, "_schedule_local_pdf_ingest", None)
            if callable(sched):
                sched(True)
                out["recovered"].append("pdf_ingest_pending_flush")
    except Exception:
        pass

    try:
        n_ok = int(memory_mgr.get_system_kv("hwido_healing_success_count", "0") or 0)
        memory_mgr.set_system_kv(
            "hwido_healing_success_count", str(n_ok + len(out["recovered"]))
        )
    except Exception:
        pass

    out["cognition"] = check_cognition_health(memory_mgr, hud_log)
    try:
        memory_mgr.set_system_kv("hwido_auto_recovery_last_ts", str(time.time()))
        if out["recovered"]:
            memory_mgr.set_system_kv(
                "hwido_self_healing_last_actions",
                ",".join(out["recovered"][:8]),
            )
    except Exception:
        pass
    return out


def get_global_registry(memory_mgr: Any = None) -> ResolverRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = ResolverRegistry(memory_mgr)
        _register_defaults(_REGISTRY)
        _register_proactive_resolvers(_REGISTRY)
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


_COGNITION_HEALTH_STATE: Dict[str, Any] = {
    "bad_since": 0.0,
    "stage": 0,
    "hashing_alert_ts": 0.0,
    "self_coding_alert_ts": 0.0,
}

def _stage_threshold_table() -> List[Tuple[float, int, str]]:
    """v32.10 — stage1~5 임계(초)를 env 로 조정. Stage5 기본 600→300으로 단축."""
    def _f(name: str, default: float) -> float:
        try:
            return float(os.getenv(name, str(default)) or default)
        except (TypeError, ValueError):
            return default

    return [
        (_f("HWIDO_SELF_HEALING_STAGE1_SEC", 10.0), 1, "stage1_meta_deepen"),
        (_f("HWIDO_SELF_HEALING_STAGE2_SEC", 30.0), 2, "stage2_rag_topk_12"),
        (_f("HWIDO_SELF_HEALING_STAGE3_SEC", 60.0), 3, "stage3_axiom_12"),
        (_f("HWIDO_SELF_HEALING_STAGE4_SEC", 180.0), 4, "stage4_persona_full"),
        (_f("HWIDO_SELF_HEALING_STAGE5_SEC", 300.0), 5, "stage5_self_coding_suggest"),
    ]


_STAGE_THRESH = _stage_threshold_table()


def _self_coding_enabled() -> bool:
    return (os.getenv("HWIDO_SELF_CODING", "0") or "0").strip().lower() in (
        "1", "true", "yes", "on",
    )


def _read_recent_cognition_avg(window: int = 10) -> Optional[float]:
    """v32.11 — logs/v328_cognition.json 누적 평균(가장 최근 N회 시도)을 읽어 0~1 점수 반환.

    파일이 없거나 파싱 실패 시 None — 호출 측이 안전 폴백.
    v32.11-R3: 기본 window 5 → 10 (안정성 우선).
    """
    try:
        log_path = os.path.join("logs", "v328_cognition.json")
        if not os.path.exists(log_path):
            return None
        with open(log_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        return None
    runs = []
    if isinstance(data, dict):
        runs = data.get("runs") or data.get("history") or []
        # 단일 run 객체도 list 처럼 처리
        if not runs and ("avg" in data or "overall" in data or "score" in data):
            runs = [data]
    elif isinstance(data, list):
        runs = data
    scores: List[float] = []
    for r in runs[-max(1, window):]:
        try:
            if isinstance(r, dict):
                s = r.get("overall") or r.get("score") or r.get("composite") or r.get("avg")
                if s is None:
                    continue
                scores.append(float(s))
        except Exception:
            continue
    if not scores:
        return None
    return sum(scores) / len(scores)


def _count_turns_since_ts(memory_mgr: Any, since_ts: float) -> int:
    """v32.11-R3 — `synapse_dialogue` 행 수 카운트(since_ts 이후, ISO ts 비교).

    스키마 변경 0 — 기존 ``quantum_vector_docs.ts`` (ISO string) 인덱스 활용.
    """
    if memory_mgr is None or since_ts <= 0:
        return 0
    try:
        import datetime as _dt
        import sqlite3 as _sq

        iso = _dt.datetime.fromtimestamp(since_ts).isoformat()
        conn = _sq.connect(memory_mgr.db_path, timeout=8)
        row = conn.execute(
            "SELECT COUNT(*) FROM quantum_vector_docs "
            "WHERE source = 'synapse_dialogue' AND ts >= ?",
            (iso,),
        ).fetchone()
        conn.close()
        return int(row[0] or 0) if row else 0
    except Exception as e:
        logger.debug("[Healing] count_turns_since_ts: %s", e)
        return 0


def _meta_tone_auto_recover(memory_mgr: Any, hud_log: Optional[Callable[[str], None]] = None) -> Optional[str]:
    """v32.10/v32.11 — 메타 톤 단계별 자동 복귀.

    v32.10: ``basic`` 톤이 N시간(default 24h) 메타 누설 없이 지속되면 ``balanced`` 복귀.
    v32.11: ``balanced`` 톤이 M일(default 7d) 누설 0건 + 인지 점수 평균 ≥ 임계
    (default 0.8) 면 ``expressive`` 까지 자동 복귀. 둘 다 만족하지 못하면 OTP 전용.

    OTP 명시 복원(`!복원 expressive`)은 여전히 우회 가능. 자동 경로는 안전 한 단계만.
    """
    try:
        tone = (memory_mgr.get_system_kv("hwido_meta_self_tone", "") or "").strip().lower()
    except Exception:
        tone = ""
    if tone not in {"basic", "balanced"}:
        return None
    now = time.time()
    try:
        last_leak_ts = float(memory_mgr.get_system_kv("hwido_meta_last_leak_ts", "0") or 0)
    except (TypeError, ValueError):
        last_leak_ts = 0.0
    if last_leak_ts <= 0:
        try:
            memory_mgr.set_system_kv("hwido_meta_last_leak_ts", f"{now:.3f}")
        except Exception:
            pass
        return None
    elapsed_h = (now - last_leak_ts) / 3600.0

    if tone == "basic":
        try:
            cooloff_h = float(os.getenv("HWIDO_TONE_AUTO_RECOVER_HOURS", "24") or 24)
        except (TypeError, ValueError):
            cooloff_h = 24.0
        if cooloff_h <= 0 or elapsed_h < cooloff_h:
            return None
        try:
            memory_mgr.set_system_kv("hwido_meta_self_tone", "balanced")
            memory_mgr.set_system_kv("hwido_meta_leak_count", "0")
            memory_mgr.set_system_kv("hwido_meta_tone_recovered_ts", f"{now:.3f}")
        except Exception:
            return None
        msg = (
            f"[v32.10 자가치유] {elapsed_h:.1f}h 메타 누설 0건 — "
            "hwido_meta_self_tone basic → balanced 자동 복귀."
        )
        logger.info(msg)
        if hud_log:
            try:
                hud_log(msg)
            except Exception:
                pass
        return msg

    try:
        cooloff_d = float(
            os.getenv("HWIDO_TONE_EXPRESSIVE_AUTO_RECOVER_DAYS", "7") or 7
        )
    except (TypeError, ValueError):
        cooloff_d = 7.0
    try:
        score_min = float(
            os.getenv("HWIDO_TONE_EXPRESSIVE_AUTO_MIN_SCORE", "0.8") or 0.8
        )
    except (TypeError, ValueError):
        score_min = 0.8
    try:
        min_turns = int(
            os.getenv("HWIDO_TONE_EXPRESSIVE_MIN_TURNS", "100") or 100
        )
    except (TypeError, ValueError):
        min_turns = 100
    if cooloff_d <= 0:
        return None
    if elapsed_h < cooloff_d * 24.0:
        return None
    avg_score = _read_recent_cognition_avg(window=10)
    if avg_score is None:
        return None
    if avg_score < score_min:
        return None
    # v32.11-R3: 7일 + window=10 평균 ≥ score_min + 누적 응답 ≥ min_turns 셋 다 만족해야 활성.
    try:
        recovered_ts = float(
            memory_mgr.get_system_kv("hwido_meta_tone_recovered_ts", "0") or 0
        )
    except (TypeError, ValueError):
        recovered_ts = 0.0
    since_ts = recovered_ts if recovered_ts > 0 else last_leak_ts
    turns_since = _count_turns_since_ts(memory_mgr, since_ts)
    if turns_since < min_turns:
        return None
    try:
        memory_mgr.set_system_kv("hwido_meta_self_tone", "expressive")
        memory_mgr.set_system_kv("hwido_meta_leak_count", "0")
        memory_mgr.set_system_kv("hwido_meta_tone_recovered_ts", f"{now:.3f}")
    except Exception:
        return None
    msg = (
        f"[v32.11 자가치유] {elapsed_h / 24.0:.1f}d 메타 누설 0건 + "
        f"인지점수 {avg_score:.2f} ≥ {score_min:.2f} + "
        f"누적 응답 {turns_since} ≥ {min_turns} — "
        "hwido_meta_self_tone balanced → expressive 자동 복귀."
    )
    logger.info(msg)
    if hud_log:
        try:
            hud_log(msg)
        except Exception:
            pass
    return msg


def check_cognition_health(
    memory_mgr: Any,
    hud_log: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """v32.10 — φ/surprise + 임베딩 백엔드 건강 점검, 5단계 적응형 자가치유.

    지속 시간별 조치 (φ<0.4 또는 surprise>1.5, 기본값; env 로 조정 가능):
      10s → meta_deepen_once 1회                  (HWIDO_SELF_HEALING_STAGE1_SEC)
      30s → RAG top_k 12 부스트 + meta_deepen     (HWIDO_SELF_HEALING_STAGE2_SEC)
      1m  → axiom 회수 12건 (기본 8 → 12)         (HWIDO_SELF_HEALING_STAGE3_SEC)
      3m  → 페르소나 모드 full 강제               (HWIDO_SELF_HEALING_STAGE4_SEC)
      5m  → 자가 코딩 제안 (HWIDO_SELF_CODING=1)  (HWIDO_SELF_HEALING_STAGE5_SEC, 기본 300s)

    v32.10 추가: 메타 톤 자동 복귀 — `basic`이 N시간(default 24) 누설 0이면
    `balanced`로 자동 복원. `expressive`는 마스터 OTP `!복원 expressive` 만 허용.

    임베딩 백엔드 hashing 시 24h 쿨다운 알림.
    부작용: system_kv 만 사용. DB 스키마 변경 없음.
    """
    out: Dict[str, Any] = {
        "actions": [], "phi": 0.0, "surprise": 0.0, "backend": "", "stage": 0,
    }
    if memory_mgr is None:
        return out
    try:
        try:
            phi = float(memory_mgr.get_system_kv("hwido_last_integration_phi", "0") or 0)
        except (TypeError, ValueError):
            phi = 0.0
        try:
            surp = float(memory_mgr.get_system_kv("hwido_last_fep_surprise", "0") or 0)
        except (TypeError, ValueError):
            surp = 0.0
        out["phi"] = phi
        out["surprise"] = surp

        backend = ""
        try:
            from hwido_local_embeddings import get_status as _embed_status

            backend = (_embed_status() or {}).get("backend") or ""
        except Exception:
            backend = ""
        out["backend"] = backend

        now = time.time()
        bad = (0.0 < phi < 0.4) or (surp > 1.5)
        try:
            recover_msg = _meta_tone_auto_recover(memory_mgr, hud_log)
            if recover_msg:
                out["actions"].append("meta_tone_auto_recover")
        except Exception as e:
            logger.debug("[Healing] tone auto-recover: %s", e)
        stage_thresh = _stage_threshold_table()
        if bad:
            if _COGNITION_HEALTH_STATE["bad_since"] <= 0:
                _COGNITION_HEALTH_STATE["bad_since"] = now
            elapsed = now - _COGNITION_HEALTH_STATE["bad_since"]
            prev_stage = int(_COGNITION_HEALTH_STATE["stage"])
            for sec, stage_idx, action in stage_thresh:
                if elapsed >= sec and stage_idx > prev_stage:
                    if stage_idx == 1:
                        memory_mgr.set_system_kv("hwido_meta_deepen_once", "1")
                    elif stage_idx == 2:
                        memory_mgr.set_system_kv("hwido_rag_boost_topk", "12")
                        memory_mgr.set_system_kv("hwido_meta_deepen_once", "1")
                    elif stage_idx == 3:
                        memory_mgr.set_system_kv("hwido_axiom_boost_count", "12")
                    elif stage_idx == 4:
                        memory_mgr.set_system_kv("hwido_persona_mode_override", "full")
                    elif stage_idx == 5:
                        last_sc = _COGNITION_HEALTH_STATE.get(
                            "self_coding_alert_ts", 0.0
                        ) or 0.0
                        if _self_coding_enabled() and (now - last_sc >= 6 * 3600):
                            _COGNITION_HEALTH_STATE["self_coding_alert_ts"] = now
                            memory_mgr.set_system_kv(
                                "hwido_self_coding_suggest_pending", "1"
                            )
                    _COGNITION_HEALTH_STATE["stage"] = stage_idx
                    msg = (
                        f"[v32.10 자가치유 {stage_idx}/5] {int(elapsed)}초 지속 "
                        f"(φ={phi:.2f} surprise={surp:.2f}) → {action}"
                    )
                    logger.info(msg)
                    out["actions"].append(action)
                    out["stage"] = stage_idx
                    if hud_log:
                        try:
                            hud_log(msg)
                        except Exception:
                            pass
        else:
            if _COGNITION_HEALTH_STATE["stage"] > 0:
                memory_mgr.set_system_kv("hwido_rag_boost_topk", "")
                memory_mgr.set_system_kv("hwido_axiom_boost_count", "")
                memory_mgr.set_system_kv("hwido_persona_mode_override", "")
                _COGNITION_HEALTH_STATE["stage"] = 0
                out["actions"].append("stage_reset")
            _COGNITION_HEALTH_STATE["bad_since"] = 0.0

        if backend == "hashing":
            py314_stable = False
            try:
                from hwido_runtime_env import is_py314_stable_profile

                py314_stable = is_py314_stable_profile()
            except Exception:
                pass
            last = _COGNITION_HEALTH_STATE.get("hashing_alert_ts", 0.0) or 0.0
            if now - last >= 24 * 3600:
                _COGNITION_HEALTH_STATE["hashing_alert_ts"] = now
                if py314_stable:
                    try:
                        memory_mgr.set_system_kv(
                            "hwido_embedding_py314_stable", "1"
                        )
                        memory_mgr.set_system_kv(
                            "hwido_self_healing_embed_mode", "py314_hashing_ok"
                        )
                    except Exception:
                        pass
                    msg = (
                        "[v32.10 자가치유] py314 안정 모드 — hashing(384) RAG 정상. "
                        "torch 복구는 Python 3.12 venv(setup_py312_venv.bat) 시 가능."
                    )
                    logger.info(msg)
                    out["actions"].append("py314_hashing_stable")
                else:
                    msg = (
                        "[v32.10 자가치유] 임베딩 hashing 폴백 — RAG 품질 저하. "
                        "py tools/v328_runtime_doctor.py 또는 3.12 venv 권장."
                    )
                    logger.warning(msg)
                    out["actions"].append("hashing_fallback_alert")
                if hud_log:
                    try:
                        hud_log(msg)
                    except Exception:
                        pass

        try:
            memory_mgr.set_system_kv(
                "hwido_self_healing_last_ts", f"{now:.3f}"
            )
            memory_mgr.set_system_kv(
                "hwido_self_healing_stage", str(int(_COGNITION_HEALTH_STATE["stage"]))
            )
            if out.get("actions"):
                memory_mgr.set_system_kv(
                    "hwido_self_healing_last_actions",
                    ",".join(out["actions"][:6]),
                )
        except Exception:
            pass
    except Exception as e:
        logger.debug("[Healing] cognition health check: %s", e)
    return out
