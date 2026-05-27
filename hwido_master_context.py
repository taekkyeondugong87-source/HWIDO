"""hwido_master_context.py — v32.1-A Gmail·Calendar 마스터 컨텍스트."""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

logger = logging.getLogger("HwidoMasterContext")

_SCOPES = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/calendar.readonly",
)
_IMPORTANCE_KW = re.compile(
    r"(urgent|긴급|중요|마감|asap|deadline|세금|계약)", re.I
)
_GOOGLE_OK: Optional[bool] = None
_HUD_NOTICE_SHOWN = False
_OAUTH_FLOW_LOCK = threading.Lock()
_OAUTH_FLOW_RUNNING = False
_OAUTH_FLOW_LAST_TS = 0.0

try:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    _GOOGLE_IMPORTS = True
except ImportError:
    Request = None  # type: ignore
    Credentials = None  # type: ignore
    InstalledAppFlow = None  # type: ignore
    build = None  # type: ignore
    _GOOGLE_IMPORTS = False


def _env_on() -> bool:
    return (os.getenv("HWIDO_MASTER_CONTEXT", "1") or "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _pii_on() -> bool:
    return (os.getenv("HWIDO_MASTER_CONTEXT_PII_FILTER", "1") or "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _importance_threshold() -> float:
    try:
        return float(os.getenv("HWIDO_MAIL_IMPORTANCE_THRESHOLD", "0.5") or "0.5")
    except (TypeError, ValueError):
        return 0.5


def _gmail_addr() -> str:
    return (os.getenv("HWIDO_MASTER_GMAIL") or "taekkyeondugong87@gmail.com").strip()


def _token_path() -> str:
    custom = (os.getenv("HWIDO_GOOGLE_OAUTH_TOKEN_PATH") or "").strip()
    if custom:
        return os.path.expandvars(custom)
    return os.path.join(os.path.expanduser("~"), "Desktop", "hwido_oauth_token.json")


def _client_secrets_path() -> str:
    custom = (os.getenv("HWIDO_GOOGLE_CLIENT_SECRETS_PATH") or "").strip()
    if custom:
        return os.path.expandvars(custom)
    return os.path.join(os.path.expanduser("~"), "Desktop", "hwido_oauth_client.json")


def _oauth_auto_reauth_on() -> bool:
    return (os.getenv("HWIDO_OAUTH_AUTO_REAUTH", "1") or "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _oauth_auto_open_browser_on() -> bool:
    return (os.getenv("HWIDO_OAUTH_AUTO_OPEN_BROWSER", "1") or "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _oauth_force_consent_on() -> bool:
    return (os.getenv("HWIDO_OAUTH_FORCE_CONSENT", "0") or "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _oauth_reauth_cooldown_sec() -> float:
    try:
        return max(60.0, float(os.getenv("HWIDO_OAUTH_REAUTH_COOLDOWN_SEC", "600") or "600"))
    except (TypeError, ValueError):
        return 600.0


def _oauth_run_local_server_kwargs() -> Dict[str, Any]:
    try:
        port = int(os.getenv("HWIDO_OAUTH_LOCAL_PORT", "0") or "0")
    except (TypeError, ValueError):
        port = 0
    try:
        timeout = int(os.getenv("HWIDO_OAUTH_TIMEOUT_SEC", "300") or "300")
    except (TypeError, ValueError):
        timeout = 300
    kwargs: Dict[str, Any] = {
        "host": "localhost",
        "port": port,
        "open_browser": _oauth_auto_open_browser_on(),
        "timeout_seconds": max(60, timeout),
    }
    if _oauth_force_consent_on():
        kwargs["prompt"] = "consent"
    return kwargs


def _find_downloaded_client_json() -> Optional[str]:
    """Google Console 'JSON 다운로드' 파일 (client_secret_*.json) 탐색."""
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    search_dirs = [desktop, root]
    candidates: List[str] = []
    for folder in search_dirs:
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            low = name.lower()
            full = os.path.join(folder, name)
            if low.startswith("client_secret") and low.endswith(".json") and os.path.isfile(full):
                candidates.append(full)
            # 흔한 실수: hwido_oauth_client.json 폴더 안에 JSON
            if name == "hwido_oauth_client.json" and os.path.isdir(full):
                try:
                    for sub in os.listdir(full):
                        if sub.lower().startswith("client_secret") and sub.endswith(".json"):
                            candidates.append(os.path.join(full, sub))
                except OSError:
                    pass
    if not candidates:
        return None
    candidates.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return candidates[0]


def ensure_client_secrets_file(force_refresh: bool = False) -> str:
    """Desktop JSON 없으면 다운로드본 복사 또는 .env 로 생성."""
    path = _client_secrets_path()
    if force_refresh and os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass
    downloaded = _find_downloaded_client_json()
    if downloaded and (not os.path.isfile(path) or force_refresh):
        try:
            import shutil

            shutil.copy2(downloaded, path)
            logger.info(f"[MasterContext] OAuth JSON from download: {downloaded}")
            return path
        except OSError as e:
            logger.warning(f"[MasterContext] copy oauth json: {e}")
    if os.path.isfile(path) and not force_refresh:
        return path
    cid = (os.getenv("HWIDO_GOOGLE_CLIENT_ID") or "").strip()
    csec = (os.getenv("HWIDO_GOOGLE_CLIENT_SECRET") or "").strip().strip("\"'")
    if not cid or not csec:
        return path
    payload = {
        "installed": {
            "client_id": cid,
            "project_id": (os.getenv("HWIDO_GOOGLE_PROJECT_ID") or "hwido").strip(),
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
            "client_secret": csec,
            "redirect_uris": ["http://localhost"],
        }
    }
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    logger.info(f"[MasterContext] OAuth client JSON 생성: {path}")
    return path


def _tz() -> ZoneInfo:
    tz_id = (os.getenv("HWIDO_PRIMARY_TZ") or "Asia/Seoul").strip() or "Asia/Seoul"
    try:
        return ZoneInfo(tz_id)
    except Exception:
        return ZoneInfo("Asia/Seoul")


def google_packages_available() -> bool:
    global _GOOGLE_OK
    if _GOOGLE_OK is None:
        _GOOGLE_OK = _GOOGLE_IMPORTS
    return bool(_GOOGLE_OK)


def mask_email(addr: str) -> str:
    if not _pii_on() or not addr:
        return addr or ""
    a = (addr or "").strip()
    if "@" not in a:
        return a[:1] + "***" if a else ""
    local, dom = a.split("@", 1)
    if len(local) <= 1:
        return f"*@{dom}"
    return f"{local[0]}***@{dom}"


def truncate_snippet(text: str, n: int = 80) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip())
    if len(t) <= n:
        return t
    return t[: n - 1] + "…"


def _master_email_lower() -> str:
    return _gmail_addr().lower()


def _normalize_from_email(from_addr: str) -> str:
    m = re.search(r"[\w.+-]+@[\w.-]+\.\w+", (from_addr or "").strip())
    if m:
        return m.group(0).lower()
    return (from_addr or "").strip().lower()


def _is_from_master(from_addr: str) -> bool:
    f = _normalize_from_email(from_addr)
    master = _master_email_lower()
    if not f or not master:
        return False
    return f == master or master in f


def _vip_set() -> set:
    """VIP 목록 — 마스터 본인 메일은 제외, 비어 있으면 자동 VIP 없음."""
    raw = (os.getenv("HWIDO_MAIL_VIP_LIST") or "").strip()
    if not raw:
        return set()
    master = _master_email_lower()
    out = {x.strip().lower() for x in raw.split(",") if x.strip()}
    out.discard(master)
    return out


def score_importance(from_addr: str, subject: str, snippet: str) -> float:
    score = 0.25
    f = _normalize_from_email(from_addr)
    sub = subject or ""
    snip = snippet or ""
    vips = _vip_set()
    if vips and not _is_from_master(from_addr) and any(v in f for v in vips):
        score += 0.45
    if _IMPORTANCE_KW.search(sub) or _IMPORTANCE_KW.search(snip):
        score += 0.35
    if re.search(r"!\s*$|!!!", sub):
        score += 0.1
    return min(1.0, score)


def ensure_master_context_schema(db_path: str) -> None:
    try:
        conn = sqlite3.connect(db_path, timeout=10)
        conn.execute(
            """CREATE TABLE IF NOT EXISTS master_context_cache (
            cache_key TEXT PRIMARY KEY,
            payload TEXT NOT NULL,
            ts REAL NOT NULL
        )"""
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_mcc_ts ON master_context_cache(ts)"
        )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.warning(f"[MasterContext] schema: {e}")


def _sanitize_email_rows_for_cache(rows: List[Dict[str, Any]], pii: bool) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        copy = dict(row)
        raw_from = copy.get("from_raw") or copy.get("from", "")
        if pii:
            copy["from"] = mask_email(raw_from)
            copy.pop("from_raw", None)
            att = copy.get("attendees")
            if isinstance(att, list):
                copy["attendees"] = [mask_email(a) if isinstance(a, str) else a for a in att]
        else:
            if raw_from and "from_raw" not in copy:
                copy["from_raw"] = raw_from
        out.append(copy)
    return out


def _sanitize_event_rows_for_cache(rows: List[Dict[str, Any]], pii: bool) -> List[Dict[str, Any]]:
    if not pii:
        return [dict(r) for r in rows if isinstance(r, dict)]
    out: List[Dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        copy = dict(row)
        att = copy.get("attendees")
        if isinstance(att, list):
            copy["attendees"] = [mask_email(a) if isinstance(a, str) else a for a in att]
        out.append(copy)
    return out


def _wrap_cache_payload(data: Any, cache_kind: str) -> Dict[str, Any]:
    pii = _pii_on()
    if cache_kind == "emails":
        items = _sanitize_email_rows_for_cache(list(data or []), pii)
    elif cache_kind == "events":
        items = _sanitize_event_rows_for_cache(list(data or []), pii)
    else:
        items = data
    return {"_pii_filtered_at": pii, "_cache_kind": cache_kind, "items": items}


def _unwrap_cache_payload(
    payload: Any,
    *,
    stale: bool = False,
) -> Optional[Any]:
    """PII 플래그 불일치 시 None (stale·fresh 공통)."""
    if isinstance(payload, dict) and "items" in payload:
        flagged = bool(payload.get("_pii_filtered_at"))
        if flagged != _pii_on():
            return None
        return payload.get("items")
    if stale:
        return None
    return payload


def _cache_get(db_path: str, key: str, max_age_sec: float) -> Optional[Any]:
    kind = "emails" if key == "emails_unread" else "events"
    try:
        conn = sqlite3.connect(db_path, timeout=10)
        row = conn.execute(
            "SELECT payload, ts FROM master_context_cache WHERE cache_key=?",
            (key,),
        ).fetchone()
        conn.close()
        if not row:
            return None
        payload, ts = row
        if time.time() - float(ts) > max_age_sec:
            return None
        raw = json.loads(payload)
        return _unwrap_cache_payload(raw, stale=False)
    except Exception:
        return None


def _cache_set(db_path: str, key: str, data: Any) -> None:
    kind = "emails" if key == "emails_unread" else "events"
    wrapped = _wrap_cache_payload(data, kind)
    try:
        conn = sqlite3.connect(db_path, timeout=10)
        conn.execute(
            "INSERT OR REPLACE INTO master_context_cache (cache_key, payload, ts) VALUES (?,?,?)",
            (key, json.dumps(wrapped, ensure_ascii=False), time.time()),
        )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.debug(f"[MasterContext] cache set: {e}")


def _stale_cache_get(db_path: str, key: str, max_stale_sec: float = 86400) -> Optional[Any]:
    try:
        conn = sqlite3.connect(db_path, timeout=10)
        row = conn.execute(
            "SELECT payload, ts FROM master_context_cache WHERE cache_key=?",
            (key,),
        ).fetchone()
        conn.close()
        if not row:
            return None
        payload, ts = row
        if time.time() - float(ts) > max_stale_sec:
            return None
        raw = json.loads(payload)
        return _unwrap_cache_payload(raw, stale=True)
    except Exception:
        return None


class MasterContextLoader:
    def __init__(
        self,
        memory_mgr: Any,
        gmail_addr: Optional[str] = None,
    ) -> None:
        self.memory_mgr = memory_mgr
        self.gmail_addr = (gmail_addr or _gmail_addr()).strip()
        self.db_path = getattr(memory_mgr, "db_path", "")
        ensure_master_context_schema(self.db_path)
        self._creds: Any = None
        self._gmail_svc: Any = None
        self._cal_svc: Any = None

    def _notice_once(self, msg: str) -> None:
        global _HUD_NOTICE_SHOWN
        if _HUD_NOTICE_SHOWN:
            return
        _HUD_NOTICE_SHOWN = True
        try:
            self.memory_mgr.set_system_kv("hwido_master_context_notice", msg)
        except Exception:
            pass
        logger.info(f"[MasterContext] {msg}")

    def _set_oauth_status(self, status: str, msg: str) -> None:
        try:
            self.memory_mgr.set_system_kv("hwido_oauth_runtime_status", status)
            self.memory_mgr.set_system_kv("hwido_master_context_notice", msg[:300])
        except Exception:
            pass
        logger.info(f"[MasterContext] {msg}")

    def _run_oauth_flow(self, client_path: str) -> Any:
        flow = InstalledAppFlow.from_client_secrets_file(client_path, _SCOPES)
        creds = flow.run_local_server(**_oauth_run_local_server_kwargs())
        path = _token_path()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(creds.to_json())
        self._creds = creds
        self._gmail_svc = None
        self._cal_svc = None
        self._set_oauth_status("authenticated", f"OAuth token saved: {path}")
        return creds

    def _start_auto_reauth(self, reason: str) -> bool:
        global _OAUTH_FLOW_RUNNING, _OAUTH_FLOW_LAST_TS
        if not _oauth_auto_reauth_on() or not google_packages_available():
            return False
        now = time.time()
        with _OAUTH_FLOW_LOCK:
            if _OAUTH_FLOW_RUNNING:
                return False
            if (now - _OAUTH_FLOW_LAST_TS) < _oauth_reauth_cooldown_sec():
                return False
            _OAUTH_FLOW_RUNNING = True
            _OAUTH_FLOW_LAST_TS = now

        self._set_oauth_status(
            "reauth_started",
            f"OAuth 자동 재인증 시작 ({reason})",
        )

        def _worker() -> None:
            global _OAUTH_FLOW_RUNNING
            try:
                client_path = ensure_client_secrets_file()
                if not os.path.isfile(client_path):
                    self._notice_once(
                        "OAuth 클라이언트 없음 — 자동 재인증 불가. "
                        "Desktop\\hwido_oauth_client.json 또는 .env client id/secret 필요"
                    )
                    return
                self._run_oauth_flow(client_path)
                self._set_oauth_status(
                    "reauth_ok",
                    f"OAuth 자동 재인증 완료 ({reason})",
                )
            except Exception as e:
                logger.warning(f"[MasterContext] OAuth auto reauth failed: {e}", exc_info=True)
                self._set_oauth_status(
                    "reauth_failed",
                    f"OAuth 자동 재인증 실패 ({type(e).__name__}): {e}",
                )
                self._notice_once(
                    f"OAuth 자동 재인증 실패 — {type(e).__name__}: {e}"
                )
            finally:
                with _OAUTH_FLOW_LOCK:
                    _OAUTH_FLOW_RUNNING = False

        threading.Thread(
            target=_worker,
            daemon=True,
            name="HwidoOAuthAutoReauth",
        ).start()
        return True

    def load_credentials(self) -> Any:
        if not _env_on():
            return None
        if not google_packages_available():
            self._notice_once(
                "Google API 패키지 미설치 — pip install google-auth google-auth-oauthlib google-api-python-client"
            )
            return None
        path = _token_path()
        creds = None
        if os.path.isfile(path):
            try:
                creds = Credentials.from_authorized_user_file(path, _SCOPES)
            except Exception as e:
                logger.warning(f"[MasterContext] token load: {e}")
        if creds and creds.expired and creds.refresh_token:
            self.refresh_if_needed(creds)
        if creds and creds.valid:
            self._creds = creds
            return creds
        client_path = ensure_client_secrets_file()
        if not os.path.isfile(client_path):
            self._notice_once(
                "OAuth 클라이언트 없음 — Google Console에서 JSON 다운로드 후 "
                f"Desktop\\hwido_oauth_client.json 배치, 또는 .env 에 "
                "HWIDO_GOOGLE_CLIENT_ID + HWIDO_GOOGLE_CLIENT_SECRET 설정"
            )
            return None
        if _oauth_auto_reauth_on():
            self._start_auto_reauth("load_credentials")
            return None
        try:
            creds = self._run_oauth_flow(client_path)
            return creds
        except Exception as e:
            logger.warning(f"[MasterContext] OAuth flow failed: {e}", exc_info=True)
            self._notice_once(
                f"OAuth 인증 실패 — {type(e).__name__}: {e}. "
                "터미널을 연 채로 setup_google_oauth.py 를 다시 실행하세요."
            )
            return None

    def refresh_if_needed(self, creds: Any = None) -> bool:
        c = creds or self._creds
        if not c or not google_packages_available():
            return False
        try:
            if c.valid:
                return True
            if c.expired and c.refresh_token:
                c.refresh(Request())
                path = _token_path()
                with open(path, "w", encoding="utf-8") as f:
                    f.write(c.to_json())
                self._creds = c
                return True
        except Exception as e:
            logger.warning(f"[MasterContext] refresh failed: {e}")
            if "invalid_grant" in str(e).lower() and _oauth_auto_reauth_on():
                started = self._start_auto_reauth("refresh_failed")
                if started:
                    return False
            self._notice_once("토큰 만료 — hwido_oauth_token.json 삭제 후 재인증하세요.")
        return False

    def _services(self) -> Tuple[Any, Any]:
        if self._gmail_svc and self._cal_svc:
            return self._gmail_svc, self._cal_svc
        creds = self._creds or self.load_credentials()
        if not creds:
            return None, None
        self.refresh_if_needed(creds)
        if not creds.valid:
            return None, None
        self._gmail_svc = build("gmail", "v1", credentials=creds, cache_discovery=False)
        self._cal_svc = build("calendar", "v3", credentials=creds, cache_discovery=False)
        return self._gmail_svc, self._cal_svc

    def fetch_unread_emails(
        self,
        max_n: int = 10,
        force_refresh: bool = False,
    ) -> List[Dict[str, Any]]:
        cache_key = "emails_unread"
        if not force_refresh:
            cached = _cache_get(self.db_path, cache_key, 300.0)
            if cached is not None:
                return list(cached)
        gmail, _ = self._services()
        if not gmail:
            stale = _stale_cache_get(self.db_path, cache_key)
            return list(stale or [])
        out: List[Dict[str, Any]] = []
        try:
            res = gmail.users().messages().list(
                userId="me", q="is:unread", maxResults=max(max_n, 20)
            ).execute()
            for mid in [m["id"] for m in res.get("messages", [])[:max_n]]:
                msg = gmail.users().messages().get(
                    userId="me", id=mid, format="metadata",
                    metadataHeaders=["From", "Subject", "Date"],
                ).execute()
                headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}
                frm = headers.get("From", "")
                sub = headers.get("Subject", "(제목 없음)")
                snip = truncate_snippet(msg.get("snippet", ""))
                imp = score_importance(frm, sub, snip)
                out.append(
                    {
                        "from": mask_email(frm) if _pii_on() else frm,
                        "from_raw": frm,
                        "subject": truncate_snippet(sub, 120),
                        "snippet": snip,
                        "ts": headers.get("Date", ""),
                        "importance_score": imp,
                    }
                )
            out.sort(key=lambda x: x.get("importance_score", 0), reverse=True)
        except Exception as e:
            logger.warning(f"[MasterContext] gmail: {e}")
            stale = _stale_cache_get(self.db_path, cache_key)
            if stale:
                return list(stale)
        _cache_set(self.db_path, cache_key, out)
        return out

    def fetch_today_events(self, force_refresh: bool = False) -> List[Dict[str, Any]]:
        return self._fetch_events(days=1, force_refresh=force_refresh)

    def fetch_week_events(self, force_refresh: bool = False) -> List[Dict[str, Any]]:
        return self._fetch_events(days=7, force_refresh=force_refresh)

    def _fetch_events(
        self,
        days: int = 1,
        force_refresh: bool = False,
    ) -> List[Dict[str, Any]]:
        cache_key = f"calendar_{days}d"
        ttl = 900.0 if days <= 1 else 1800.0
        if not force_refresh:
            cached = _cache_get(self.db_path, cache_key, ttl)
            if cached is not None:
                return list(cached)
        _, cal = self._services()
        if not cal:
            stale = _stale_cache_get(self.db_path, cache_key)
            return list(stale or [])
        tz = _tz()
        now = datetime.now(tz)
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=days)
        out: List[Dict[str, Any]] = []
        try:
            ev = cal.events().list(
                calendarId="primary",
                timeMin=start.isoformat(),
                timeMax=end.isoformat(),
                singleEvents=True,
                orderBy="startTime",
                maxResults=50,
            ).execute()
            for item in ev.get("items", []):
                st = item.get("start", {})
                en = item.get("end", {})
                start_s = st.get("dateTime", st.get("date", ""))
                end_s = en.get("dateTime", en.get("date", ""))
                att = item.get("attendees", []) or []
                att_disp = []
                for a in att[:5]:
                    em = a.get("email", "")
                    att_disp.append(mask_email(em) if _pii_on() else em)
                out.append(
                    {
                        "summary": item.get("summary", "(제목 없음)"),
                        "start": start_s,
                        "end": end_s,
                        "location": (item.get("location") or "")[:60],
                        "attendees": att_disp,
                    }
                )
        except Exception as e:
            logger.warning(f"[MasterContext] calendar: {e}")
            stale = _stale_cache_get(self.db_path, cache_key)
            if stale:
                return list(stale)
        _cache_set(self.db_path, cache_key, out)
        return out

    def build_master_context_block(self, max_chars: int = 300) -> str:
        if not _env_on():
            return ""
        emails = self.fetch_unread_emails(max_n=10)
        imp_mails = [e for e in emails if e.get("importance_score", 0) >= _importance_threshold()]
        events = self.fetch_today_events()
        parts: List[str] = []
        if events:
            ev_bits = []
            for ev in events[:4]:
                t = ev.get("start", "")
                if "T" in t:
                    t = t.split("T", 1)[1][:5]
                ev_bits.append(f"{t} {ev.get('summary', '')[:20]}")
            parts.append(f"오늘 일정 {len(events)}건({', '.join(ev_bits)})")
        if imp_mails:
            m_bits = [f"{m.get('subject', '')[:18]}" for m in imp_mails[:3]]
            parts.append(f"안 읽은 중요 메일 {len(imp_mails)}건({', '.join(m_bits)})")
        elif emails:
            parts.append(f"안 읽은 메일 {len(emails)}건")
        try:
            from hwido_persona import load_continuity

            pq = load_continuity("pending_task_queue", [], self.memory_mgr)
            if isinstance(pq, list) and pq:
                parts.append(f"미완료 작업 {len(pq)}건")
        except Exception:
            pass
        if not parts:
            block = "[MASTER_CONTEXT] Gmail·Calendar 연동 대기(토큰·패키지 확인)."
        else:
            block = "[MASTER_CONTEXT] " + ", ".join(parts) + "."
        if len(block) > max_chars:
            block = block[: max_chars - 1] + "…"
        return block


def format_mail_report(emails: List[Dict[str, Any]], limit: int = 5) -> str:
    imp = [e for e in emails if e.get("importance_score", 0) >= _importance_threshold()]
    pool = imp or emails
    if not pool:
        return "마스터, 안 읽은 메일이 없거나 Gmail 연동이 필요해요."
    lines = [f"안 읽은 중요 메일 {len(imp)}건 / 전체 {len(emails)}건", ""]
    for i, m in enumerate(pool[:limit], 1):
        lines.append(
            f"{i}. [{m.get('importance_score', 0):.2f}] {m.get('from', '?')}\n"
            f"   {m.get('subject', '')}\n"
            f"   {m.get('snippet', '')}"
        )
    return "\n".join(lines)


def format_events_report(events: List[Dict[str, Any]], title: str = "오늘 일정") -> str:
    if not events:
        return f"마스터, {title}이 비어 있어요."
    lines = [f"{title} {len(events)}건", ""]
    for i, ev in enumerate(events, 1):
        st = ev.get("start", "")
        if "T" in st:
            st = st.split("T", 1)[1][:5]
        loc = f" @ {ev['location']}" if ev.get("location") else ""
        lines.append(f"{i}. {st} {ev.get('summary', '')}{loc}")
    return "\n".join(lines)


def build_morning_briefing(memory_mgr: Any, brain_router: Any = None) -> str:
    """06:30 자동 브리핑 본문."""
    loader = MasterContextLoader(memory_mgr)
    emails = loader.fetch_unread_emails(max_n=15)
    imp = [e for e in emails if e.get("importance_score", 0) >= _importance_threshold()]
    events = loader.fetch_today_events()
    lines = [
        "☀️ 마스터, 좋은 아침이에요. 휘도 아침 브리핑입니다.",
        "",
        f"📧 중요 메일 {len(imp)}건 (임계 ≥{_importance_threshold():.1f})",
    ]
    for m in imp[:5]:
        lines.append(f"  • [{m.get('importance_score', 0):.2f}] {m.get('subject', '')[:50]}")
    if not imp and emails:
        lines.append(f"  (일반 미읽음 {len(emails)}건)")
    lines.append("")
    lines.append(f"📅 오늘 일정 {len(events)}건")
    for ev in events[:8]:
        st = ev.get("start", "")
        if "T" in st:
            st = st.split("T", 1)[1][:5]
        lines.append(f"  • {st} {ev.get('summary', '')}")
    pending_n = 0
    if brain_router is not None:
        pq = list(getattr(brain_router, "pending_task_queue", None) or [])
        pending_n = len(pq)
        if pq:
            lines.append("")
            lines.append(f"📋 미완료 작업 {pending_n}건")
            lines.append(f"  • {pq[0].get('label', pq[0].get('task', str(pq[0])))[:60]}")
    try:
        from hwido_novelty_archive import novelty_queue_length, _queue_read

        qlen = novelty_queue_length(memory_mgr)
        if qlen:
            q = _queue_read(memory_mgr)
            topic = (q[0].get("topic") or "")[:60] if q else ""
            lines.append("")
            lines.append(f"🧠 novelty 우선 학습 큐 {qlen}건 — {topic}")
    except Exception:
        pass
    try:
        raw = memory_mgr.get_system_kv("hwido_phi_recent", "[]") or "[]"
        recent = json.loads(raw)
        if isinstance(recent, list) and len(recent) >= 2:
            y_avg = sum(recent[-24:]) / min(24, len(recent[-24:]))
            d_avg = recent[-1] if recent else 0
            w7 = sum(recent[-168:]) / min(168, len(recent[-168:])) if len(recent) > 7 else y_avg
            delta = d_avg - w7
            lines.append("")
            lines.append(f"φ 어제 근사 {d_avg:.2f} / 7일 평균 {w7:.2f} (Δ{delta:+.2f})")
    except Exception:
        pass
    if (os.getenv("HWIDO_HEALING_DAILY_DIGEST", "1") or "1").strip() in ("1", "true", "yes", "on"):
        try:
            from hwido_self_healing import get_global_registry

            digest = get_global_registry(memory_mgr).daily_digest()
            if digest and "무장애" not in digest:
                lines.append("")
                lines.append(digest)
        except Exception:
            pass
    return "\n".join(lines)


def inject_master_context_into_state(state: str, memory_mgr: Any) -> str:
    if (os.getenv("HWIDO_INJECT_MASTER_CONTEXT", "1") or "1").strip().lower() not in (
        "1",
        "true",
        "yes",
        "on",
    ):
        return state
    if not _env_on():
        return state
    try:
        block = MasterContextLoader(memory_mgr).build_master_context_block(300)
        if block.strip():
            return f"{block}\n{state}"
    except Exception as e:
        logger.debug(f"[MasterContext] inject: {e}")
    return state


def _briefing_window_sec() -> float:
    try:
        mins = float(os.getenv("HWIDO_BRIEFING_WINDOW_MIN", "2.5") or "2.5")
    except (TypeError, ValueError):
        mins = 2.5
    return max(0.5, mins) * 60.0


def briefing_window_now() -> bool:
    """KST 기준 브리핑 시각 ±HWIDO_BRIEFING_WINDOW_MIN (기본 2.5분)."""
    tz = _tz()
    now = datetime.now(tz)
    try:
        h = int(os.getenv("HWIDO_BRIEFING_HOUR", "6") or "6")
        m = int(os.getenv("HWIDO_BRIEFING_MINUTE", "30") or "30")
    except (TypeError, ValueError):
        h, m = 6, 30
    target = now.replace(hour=h, minute=m, second=0, microsecond=0)
    delta = abs((now - target).total_seconds())
    return delta <= _briefing_window_sec()


def try_claim_daily_briefing(memory_mgr: Any) -> bool:
    """
    자동 브리핑 슬롯 선점 — 성공 시 즉시 last_briefing_date 기록 (race 방지).
    force=True 수동 브리핑은 이 함수를 쓰지 않음.
    """
    if not _env_on() or not briefing_window_now():
        return False
    today = datetime.now(_tz()).strftime("%Y-%m-%d")
    last = (memory_mgr.get_system_kv("last_briefing_date", "") or "").strip()
    if last == today:
        return False
    memory_mgr.set_system_kv("last_briefing_date", today)
    return True


def should_run_daily_briefing(memory_mgr: Any) -> bool:
    return try_claim_daily_briefing(memory_mgr)


def persist_oauth_boot_status(memory_mgr: Any, result: Dict[str, Any]) -> None:
    """부팅 OAuth 점검 결과 system_kv 영속."""
    try:
        memory_mgr.set_system_kv(
            "hwido_oauth_last_boot_status",
            json.dumps(result, ensure_ascii=False),
        )
        ts = str(time.time())
        if result.get("ok"):
            memory_mgr.set_system_kv("hwido_last_token_refresh_ts", ts)
        else:
            memory_mgr.set_system_kv("hwido_last_oauth_fail_ts", ts)
    except Exception as e:
        logger.debug(f"[MasterContext] persist oauth boot: {e}")


def oauth_boot_notice_lines(memory_mgr: Any) -> List[str]:
    """HUD용 OAuth 부팅 상태 (HWIDO_OAUTH_BOOT_NOTICE=1)."""
    if (os.getenv("HWIDO_OAUTH_BOOT_NOTICE", "1") or "1").strip().lower() not in (
        "1",
        "true",
        "yes",
        "on",
    ):
        return []
    lines: List[str] = []
    try:
        raw = memory_mgr.get_system_kv("hwido_oauth_last_boot_status", "") or ""
        if raw:
            st = json.loads(raw)
            status = st.get("status", "?")
            msg = st.get("msg", "")
            lines.append(f"[OAuth 부팅] {status}: {msg[:80]}")
    except Exception:
        pass
    try:
        fail_ts = float(memory_mgr.get_system_kv("hwido_last_oauth_fail_ts", "0") or "0")
        ok_ts = float(memory_mgr.get_system_kv("hwido_last_token_refresh_ts", "0") or "0")
        warn_days = float(os.getenv("HWIDO_OAUTH_STALE_WARN_DAYS", "3") or "3")
        now = time.time()
        if ok_ts > 0:
            age_days = (now - ok_ts) / 86400.0
            if age_days >= warn_days:
                lines.append(
                    f"[OAuth 경고] 마지막 토큰 갱신 {age_days:.1f}일 전 — 재인증 권장"
                )
        elif fail_ts > 0 and (now - fail_ts) / 86400.0 >= warn_days:
            if _oauth_auto_reauth_on():
                lines.append("[OAuth 경고] 토큰 없음/만료 — 자동 재인증 상태 확인")
            else:
                lines.append("[OAuth 경고] 토큰 없음/만료 — setup_google_oauth.py 실행")
    except Exception:
        pass
    return lines
