"""v34.0b 수정 검증 — 네이버 URL, 런타임 env, 복합 명령, .env 미변경."""
from __future__ import annotations

import os
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PASS = 0
FAIL = 0


def ok(name: str) -> None:
    global PASS
    PASS += 1
    print(f"  PASS  {name}")


def bad(name: str, detail: str = "") -> None:
    global FAIL
    FAIL += 1
    print(f"  FAIL  {name}" + (f" — {detail}" if detail else ""))


def test_resolve_naver_url() -> None:
    from hwido_pc_intent import _resolve_launch_url, detect_pc_action

    cases = [
        ("크롬 켜서 네이버 띄워줘", "https://www.naver.com"),
        ("chrome open naver", "https://www.naver.com"),
        ("엣지로 구글 열어줘", "https://www.google.com"),
    ]
    for text, expected in cases:
        u = _resolve_launch_url(text)
        if u != expected:
            bad("URL 해석", f"{text!r} → {u!r} (기대 {expected})")
            return
    d = detect_pc_action("크롬 켜서 네이버 띄워줘")
    if not d or d.get("url") != "https://www.naver.com":
        bad("detect_pc_action url 필드", str(d))
        return
    ok("네이버/구글 URL 해석 + detect_pc_action")


def test_launch_args_dry() -> None:
    """실제 브라우저 미실행 — Popen 인자만 검증."""
    from unittest.mock import patch

    from hwido_pc_intent import detect_pc_action, execute_pc_action

    action = detect_pc_action("크롬 켜서 네이버 띄워줘")
    if not action:
        bad("launch args", "detect None")
        return
    fake_exe = r"C:\Fake\chrome.exe"
    action["paths"] = [fake_exe]
    captured: list = []

    def fake_popen(args, shell=False):
        captured.append(list(args))
        class P:
            pid = 1

        return P()

    with patch("os.path.isfile", return_value=True), patch(
        "subprocess.Popen", side_effect=fake_popen
    ):
        msg = execute_pc_action(action)
    if not captured or captured[0] != [fake_exe, "https://www.naver.com"]:
        bad("chrome Popen args", str(captured))
        return
    if "naver.com" not in msg:
        bad("응답 메시지", msg)
        return
    ok("chrome.exe + URL 인자 (dry mock)")


def test_runtime_override_no_dotenv_touch() -> None:
    from hwido_runtime_env import OVERRIDES_PATH, set_runtime_override, load_runtime_overrides

    env_path = ROOT / ".env"
    if not env_path.is_file():
        bad(".env 존재", "skip")
        return
    mtime_before = env_path.stat().st_mtime
    key = "HWIDO_TEST_V34B_OVERRIDE"
    val = "99"
    with tempfile.TemporaryDirectory() as td:
        override = Path(td) / "overrides.env"
        import hwido_runtime_env as re_mod

        old_path = re_mod.OVERRIDES_PATH
        try:
            re_mod.OVERRIDES_PATH = override
            set_runtime_override(key, val)
            if os.environ.get(key) != val:
                bad("os.environ 즉시 반영", os.environ.get(key))
                return
            os.environ.pop(key, None)
            load_runtime_overrides()
            if os.environ.get(key) != val:
                bad("load_runtime_overrides", os.environ.get(key))
                return
            if ".env" in override.read_text():
                bad("오버라이드 파일 내용")
                return
        finally:
            re_mod.OVERRIDES_PATH = old_path
    mtime_after = env_path.stat().st_mtime
    if abs(mtime_after - mtime_before) > 0.5:
        bad(".env mtime 변경됨", f"{mtime_before} → {mtime_after}")
        return
    ok("SelfModify 경로: .env 미변경 + runtime override")


def test_self_modify_agent_writes_overrides() -> None:
    from unittest.mock import MagicMock

    import hwido_runtime_env as re_mod
    from hwido_self_modify_agent import SelfModifyAgent

    with tempfile.TemporaryDirectory() as td:
        override = Path(td) / "hwido_runtime_overrides.env"
        old = re_mod.OVERRIDES_PATH
        try:
            re_mod.OVERRIDES_PATH = override
            mem = MagicMock()
            agent = SelfModifyAgent(mem)
            out = agent._update_env_var(
                "HWIDO_LLM_HARD_TIMEOUT_SEC", "25", "테스트 타임아웃"
            )
            if "재시작 없음" not in out and "runtime" not in out.lower():
                if "hwido_runtime" not in out:
                    bad("self_modify 메시지", out[:120])
                    return
            if not override.is_file():
                bad("override 파일 미생성")
                return
            body = override.read_text(encoding="utf-8")
            if "HWIDO_LLM_HARD_TIMEOUT_SEC=25" not in body:
                bad("override 내용", body)
                return
            if (ROOT / ".env").exists():
                # .env는 이 테스트에서 agent가 건드리지 않아야 함 — mtime은 test_runtime에서 검증
                pass
        finally:
            re_mod.OVERRIDES_PATH = old
    ok("SelfModifyAgent → runtime overrides 파일")


def test_compound_split() -> None:
    from hwido_intent_dispatcher import get_dispatcher
    from hwido_unified_worker import _COMPOUND_SPLIT

    text = "안녕 휘도야 너 응답 좀 빠르게 해주고 크롬 켜서 네이버 띄워줘"
    parts = [p.strip() for p in _COMPOUND_SPLIT.split(text.strip()) if p.strip()]
    if len(parts) < 2:
        bad("복합 분할", str(parts))
        return
    disp = get_dispatcher(None)
    intents = [disp.classify_with_sub_intent(p) for p in parts]
    names = [i.intent for i in intents]
    if "self_modify" not in names[0] and names[0] != "self_modify":
        # first part should be self_modify or chat
        if intents[0].intent != "self_modify":
            bad("첫 파트 intent", names[0])
            return
    pc_part = parts[-1]
    from hwido_pc_intent import detect_pc_action

    pc = detect_pc_action(pc_part)
    if not pc or pc.get("url") != "https://www.naver.com":
        bad("복합 PC 파트 URL", str(pc))
        return
    ok("복합 명령 분할 + PC 파트 네이버 URL")


def test_auto_restart_watch_excludes_overrides() -> None:
    from hwido_auto_restart import DEFAULT_WATCH

    watch = set(DEFAULT_WATCH)
    if "logs/hwido_runtime_overrides.env" in watch:
        bad("AutoRestart 감시 목록에 overrides 포함")
        return
    if ".env" in watch:
        ok("AutoRestart: .env 감시(의도) — self_modify는 overrides만 사용")
    else:
        ok("AutoRestart 감시 목록")
    ok("runtime overrides 미감시")


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    print("=== v34.0b 수정 자체 테스트 ===\n")
    t0 = time.perf_counter()
    test_resolve_naver_url()
    test_launch_args_dry()
    test_runtime_override_no_dotenv_touch()
    test_self_modify_agent_writes_overrides()
    test_compound_split()
    test_auto_restart_watch_excludes_overrides()
    elapsed = time.perf_counter() - t0
    print(f"\n=== 결과: {PASS} PASS, {FAIL} FAIL ({elapsed:.2f}s) ===")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
