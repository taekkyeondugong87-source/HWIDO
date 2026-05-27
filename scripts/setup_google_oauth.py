"""Google OAuth 1회 브라우저 인증 — hwido_oauth_token.json 생성."""
from __future__ import annotations

import os
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    from dotenv import load_dotenv

    load_dotenv(os.path.join(ROOT, ".env"))
except ImportError:
    pass

os.environ.setdefault("HWIDO_MASTER_CONTEXT", "1")

_SCOPES = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/calendar.readonly",
)


def _run_flow_direct(client_path: str, token_path: str):
    from google_auth_oauthlib.flow import InstalledAppFlow

    from hwido_master_context import _oauth_run_local_server_kwargs
    kwargs = _oauth_run_local_server_kwargs()
    timeout = int(kwargs.get("timeout_seconds", 300))

    print(
        f"\n[WAIT] Keep this terminal OPEN ({timeout}s max).\n"
        "       After browser shows 'authentication flow has completed',\n"
        "       wait until you see 'OK: token saved' here.\n"
    )
    flow = InstalledAppFlow.from_client_secrets_file(client_path, list(_SCOPES))
    return flow.run_local_server(**kwargs)


def main() -> int:
    from hwido_master_context import (
        _client_secrets_path,
        _token_path,
        ensure_client_secrets_file,
        google_packages_available,
        MasterContextLoader,
    )

    if not google_packages_available():
        print("FAIL: pip install google-auth google-auth-oauthlib google-api-python-client")
        return 1

    force = "--refresh-client" in sys.argv
    client_path = ensure_client_secrets_file(force_refresh=force)
    token_path = _token_path()
    print(f"client: {client_path}")
    print(f"token:  {token_path}")

    if not os.path.isfile(client_path):
        print(
            "\n[GUIDE] OAuth client file missing.\n"
            "  A) Google Console > HWIDO_CAL > Download JSON\n"
            f"     -> {client_path}\n"
            "  B) Or set HWIDO_GOOGLE_CLIENT_ID + HWIDO_GOOGLE_CLIENT_SECRET in .env\n"
            "  C) Enable Gmail API + Google Calendar API\n"
        )
        return 1

    class _MM:
        db_path = os.path.join(ROOT, "hwido_agi_memory.db")

        def get_system_kv(self, k, d=""):
            return d

        def set_system_kv(self, k, v):
            pass

    if os.path.isfile(token_path):
        print("Existing token — validating...")
        loader = MasterContextLoader(_MM())
        creds = loader.load_credentials()
        if creds and (creds.valid or loader.refresh_if_needed(creds)):
            print("OK: token already valid")
            _smoke(loader)
            return 0
        print("Token invalid — starting new browser flow...")

    try:
        creds = _run_flow_direct(client_path, token_path)
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
        print(f"\nFAIL: {err}")
        traceback.print_exc()
        if "invalid_client" in err.lower():
            print(
                "\n[FIX invalid_client] Client secret mismatch.\n"
                "  1) Google Console > HWIDO_CAL > must be Desktop app type\n"
                "  2) Click 'Download JSON' -> save to Desktop\n"
                "  3) Run: py scripts\\setup_google_oauth.py --refresh-client\n"
                "  Or update HWIDO_GOOGLE_CLIENT_SECRET in .env from Console (+ Add secret)\n"
            )
        else:
            print(
                "\n[HINT] Keep terminal open until OK. If browser already completed,\n"
                "       run again and approve while this window waits.\n"
            )
        return 1

    os.makedirs(os.path.dirname(token_path) or ".", exist_ok=True)
    with open(token_path, "w", encoding="utf-8") as f:
        f.write(creds.to_json())
    print(f"OK: token saved -> {token_path}")

    loader = MasterContextLoader(_MM())
    loader._creds = creds
    loader._gmail_svc = None
    loader._cal_svc = None
    _smoke(loader)
    return 0


def _smoke(loader) -> None:
    emails = loader.fetch_unread_emails(max_n=3, force_refresh=True)
    events = loader.fetch_today_events(force_refresh=True)
    print(f"Gmail unread: {len(emails)}")
    print(f"Calendar today: {len(events)}")


if __name__ == "__main__":
    raise SystemExit(main())
