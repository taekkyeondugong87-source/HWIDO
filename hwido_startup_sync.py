"""hwido_startup_sync.py — 부팅 시 토큰·유지보수 자동 점검 (v32.1-B+)."""
from __future__ import annotations

import json
import logging
import os
import time
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger("HwidoStartupSync")

HudLog = Optional[Callable[[str], None]]


def _boot_sync_on() -> bool:
    return (os.getenv("HWIDO_BOOT_STARTUP_SYNC", "0") or "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _oauth_boot_notice_on() -> bool:
    return (os.getenv("HWIDO_OAUTH_BOOT_NOTICE", "1") or "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _oauth_auto_boot_auth_on() -> bool:
    return (os.getenv("HWIDO_OAUTH_AUTO_REAUTH", "1") or "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _persist_oauth_boot(memory_mgr: Any, result: Dict[str, Any]) -> None:
    try:
        from hwido_master_context import persist_oauth_boot_status

        persist_oauth_boot_status(memory_mgr, result)
    except Exception as e:
        logger.debug(f"[StartupSync] persist oauth: {e}")
        try:
            memory_mgr.set_system_kv(
                "hwido_oauth_last_boot_status",
                json.dumps(result, ensure_ascii=False),
            )
        except Exception:
            pass


def _emit_oauth_boot_hud(memory_mgr: Any, result: Dict[str, Any], hud_log: HudLog) -> None:
    if not hud_log or not _oauth_boot_notice_on():
        return
    status = result.get("status", "unknown")
    if result.get("ok"):
        hud_log(f"[OAuth 부팅] {status}: {result.get('msg', '')[:72]}")
        return
    if status == "reauth_started":
        hud_log("[OAuth 부팅] 토큰 재인증 자동 진행 중")
    elif status in ("needs_auth", "no_client_json", "no_google_pkg"):
        hud_log("[OAuth 부팅] 토큰 없음/만료 — 자동 재인증 대기")
    else:
        hud_log(f"[OAuth 부팅] {status}: {result.get('msg', '')[:72]}")
    try:
        from hwido_master_context import oauth_boot_notice_lines

        for line in oauth_boot_notice_lines(memory_mgr):
            if line and line not in (result.get("msg") or ""):
                hud_log(line[:120])
    except Exception:
        pass


def sync_oauth_token(
    memory_mgr: Any,
    *,
    allow_browser_auth: bool = False,
    hud_log: HudLog = None,
) -> Dict[str, Any]:
    """
    OAuth client JSON 정리 + 기존 토큰 refresh.
    토큰 없을 때는 HUD 안내만 (기본: 브라우저 자동 실행 안 함).
    """
    out: Dict[str, Any] = {"ok": False, "status": "skip", "msg": ""}
    try:
        from hwido_master_context import (
            MasterContextLoader,
            _client_secrets_path,
            _token_path,
            _env_on,
            _oauth_auto_reauth_on,
            ensure_client_secrets_file,
            google_packages_available,
        )
    except ImportError as e:
        out["status"] = "import_error"
        out["msg"] = str(e)
        return out

    if not _env_on():
        out["status"] = "disabled"
        out["msg"] = "HWIDO_MASTER_CONTEXT=0"
        return out
    if not google_packages_available():
        out["status"] = "no_google_pkg"
        out["msg"] = "pip install google-auth google-auth-oauthlib google-api-python-client"
        if hud_log:
            hud_log(f"[부팅] Google API 패키지 없음 — OAuth 스킵")
        return out

    ensure_client_secrets_file()
    if not os.path.isfile(_client_secrets_path()):
        out["status"] = "no_client_json"
        out["msg"] = "Desktop hwido_oauth_client.json 또는 client_secret_*.json 필요"
        if hud_log:
            hud_log("[부팅] OAuth 클라이언트 JSON 없음 — setup_google_oauth.py 실행")
        return out

    token_path = _token_path()
    loader = MasterContextLoader(memory_mgr)

    if os.path.isfile(token_path):
        try:
            from google.oauth2.credentials import Credentials
            from hwido_master_context import _SCOPES

            creds = Credentials.from_authorized_user_file(token_path, _SCOPES)
            if loader.refresh_if_needed(creds):
                out["ok"] = True
                out["status"] = "refreshed"
                out["msg"] = "OAuth token refreshed"
                if hud_log:
                    hud_log("[부팅] Gmail/Calendar 토큰 갱신 완료")
                return out
            if creds.valid:
                out["ok"] = True
                out["status"] = "valid"
                out["msg"] = "OAuth token valid"
                if hud_log:
                    hud_log("[부팅] OAuth 토큰 정상")
                return out
        except Exception as e:
            logger.warning(f"[StartupSync] token load: {e}")

    if allow_browser_auth and os.getenv("HWIDO_BOOT_OAUTH_INTERACTIVE", "1") == "1":
        creds = loader.load_credentials()
        if creds and creds.valid:
            out["ok"] = True
            out["status"] = "authenticated"
            out["msg"] = "OAuth browser auth OK"
            if hud_log:
                hud_log("[부팅] OAuth 브라우저 인증 완료")
            return out
        if _oauth_auto_reauth_on():
            out["status"] = "reauth_started"
            out["msg"] = "OAuth auto reauth in progress"
            if hud_log:
                hud_log("[부팅] OAuth 자동 재인증 시작")
            return out

    out["status"] = "needs_auth"
    out["msg"] = "py scripts/setup_google_oauth.py --refresh-client"
    if hud_log:
        hud_log("[부팅] OAuth 토큰 없음/만료 — setup_google_oauth.py 필요")
    return out


def run_boot_self_maintain(toolbox: Any, hud_log: HudLog = None) -> Dict[str, Any]:
    """부팅 시 자가 유지보수 1회 (주기 게이트는 유지)."""
    out: Dict[str, Any] = {"ran": False, "want_restart": False, "msg": ""}
    if os.getenv("HWIDO_BOOT_SELF_MAINTAIN", "1").strip().lower() not in (
        "1",
        "true",
        "yes",
        "on",
    ):
        return out
    try:
        msg = toolbox.execute("self_maintain_runtime")
        out["ran"] = not str(msg).startswith("⏸️")
        out["msg"] = msg
        out["want_restart"] = bool(
            getattr(toolbox, "_last_maintain_restart_requested", False)
        )
        if hud_log and out["ran"]:
            hud_log(f"[부팅] 유지보수: {msg[:90]}")
        if out["want_restart"]:
            toolbox._last_maintain_restart_requested = False
    except Exception as e:
        out["msg"] = f"{type(e).__name__}"
        logger.warning(f"[StartupSync] maintain: {e}")
    return out


def run_boot_startup_bundle(
    memory_mgr: Any,
    toolbox: Any,
    *,
    hud_log: HudLog = None,
) -> Dict[str, Any]:
    """
    부팅 일괄 점검: OAuth → (선택) 자가 유지보수.
    반환 restart_reasons: 재시작이 필요하면 문자열 목록.
    """
    t0 = time.time()
    bundle: Dict[str, Any] = {
        "oauth": {},
        "maintain": {},
        "restart_reasons": [],
        "elapsed_sec": 0.0,
    }
    if not _boot_sync_on():
        bundle["skipped"] = True
        return bundle

    if hud_log:
        hud_log("[부팅] 토큰·유지보수 자동 점검 시작")

    bundle["oauth"] = sync_oauth_token(
        memory_mgr,
        allow_browser_auth=_oauth_auto_boot_auth_on(),
        hud_log=hud_log,
    )
    _persist_oauth_boot(memory_mgr, bundle["oauth"])
    _emit_oauth_boot_hud(memory_mgr, bundle["oauth"], hud_log)
    bundle["maintain"] = run_boot_self_maintain(toolbox, hud_log=hud_log)
    if bundle["maintain"].get("want_restart"):
        bundle["restart_reasons"].append("self_maintain")

    bundle["elapsed_sec"] = round(time.time() - t0, 2)
    if hud_log:
        hud_log(
            f"[부팅] 점검 완료 ({bundle['elapsed_sec']}s)"
            + (
                f" — 재시작 예약: {', '.join(bundle['restart_reasons'])}"
                if bundle["restart_reasons"]
                else ""
            )
        )
    return bundle
