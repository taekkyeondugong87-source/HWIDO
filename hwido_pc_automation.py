"""hwido_pc_automation.py — v31.0-B PC 자동화 50동작 + 한컴 확장 + 가정형 필터."""
from __future__ import annotations

import glob
import logging
import os
import re
import shutil
import subprocess
import time
from collections import deque
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

logger = logging.getLogger("HwidoPCAutomation")

PC_AUTOMATION_VERSION = "v31.0-B"
MAX_RATE_PER_5SEC = int(os.getenv("HWIDO_PC_AUTOMATION_RATE_LIMIT", "50") or "50")
DRY_RUN = os.getenv("HWIDO_PC_AUTOMATION_DRY_RUN", "0") == "1"
ENABLED = os.getenv("HWIDO_PC_AUTOMATION", "1") == "1"
HYPOTHETICAL_FILTER = os.getenv("HWIDO_HYPOTHETICAL_FILTER", "1") == "1"

_HNC_OFFICE_GLOBS = (
    r"C:\Program Files (x86)\Hnc\Office *\*\Bin\{exe}",
    r"C:\Program Files\Hnc\Office *\Bin\{exe}",
    r"C:\Program Files (x86)\Hnc\Shared80\Hwp\{exe}",
)

PC_APP_PATTERNS_EXTRA: Dict[str, Dict[str, Any]] = {
    "한셀": {
        "exe": "Hcell.exe",
        "patterns": [r"한셀|hcell|스프레드시트\s*열"],
        "paths": [g.format(exe="Hcell.exe") for g in _HNC_OFFICE_GLOBS],
    },
    "한쇼": {
        "exe": "Hshow.exe",
        "patterns": [r"한쇼|hshow|프레젠테이션\s*열"],
        "paths": [g.format(exe="Hshow.exe") for g in _HNC_OFFICE_GLOBS],
    },
    "한컴사전": {
        "exe": "HncDict.exe",
        "patterns": [r"한컴\s*사전|hncdict|사전\s*열"],
        "paths": [g.format(exe="HncDict.exe") for g in _HNC_OFFICE_GLOBS],
    },
    "한글타자연습": {
        "exe": "HncTypingPractice.exe",
        "patterns": [r"타자\s*연습|typing\s*practice"],
        "paths": [g.format(exe="HncTypingPractice.exe") for g in _HNC_OFFICE_GLOBS],
    },
    "한컴오피스": {
        "exe": "HOffice.exe",
        "patterns": [r"한컴\s*오피스\s*시작|hoffice\.exe"],
        "paths": [g.format(exe="HOffice.exe") for g in _HNC_OFFICE_GLOBS],
    },
    "한워드": {
        "exe": "Hword.exe",
        "patterns": [r"한워드|hword\.exe"],
        "paths": [g.format(exe="Hword.exe") for g in _HNC_OFFICE_GLOBS],
    },
}

HYPOTHETICAL_RE = re.compile(
    r"(?:만약|혹시|가정|만일|상상|"
    r"가능할까|할\s*수\s*있을까|있을까|"
    r".{0,48}(?:한다면|할까|라면|다면))",
    re.I,
)

_FAILSAFE_UNTIL = 0.0
_EXEC_LOG: Deque[Dict[str, Any]] = deque(maxlen=200)
_RATE_TS: Deque[float] = deque(maxlen=MAX_RATE_PER_5SEC + 10)
_CATEGORY_COUNTS: Dict[str, int] = {}

# optional deps
_pyautogui = None
_pywin32 = False
_pyperclip = None
_ImageGrab = None

try:
    import pyautogui as _pyautogui

    _pyautogui.FAILSAFE = True
except ImportError:
    pass

try:
    import win32gui  # noqa: F401
    import win32com.client  # noqa: F401

    _pywin32 = True
except ImportError:
    pass

try:
    import pyperclip as _pyperclip
except ImportError:
    pass

try:
    from PIL import ImageGrab as _ImageGrab
except ImportError:
    pass


def is_hypothetical(text: str) -> bool:
    """가정·가능성 질문 — PC 자동 실행 금지."""
    if not HYPOTHETICAL_FILTER:
        return False
    t = (text or "").strip()
    if not t:
        return False
    return bool(HYPOTHETICAL_RE.search(t))


def _env_full_pc() -> bool:
    return (os.getenv("HWIDO_FULL_PC", "1") or "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def _totp_secret() -> str:
    return (
        (os.getenv("HWIDO_TOTP_SECRET") or os.getenv("HWIDO_OTP_SECRET") or "")
        .strip()
        .strip("\"'")
    )


def require_totp_approval(action: Dict[str, Any], totp_code: Optional[str] = None) -> bool:
    """high risk — TOTP 미설정 시 거부."""
    if not action.get("requires_totp"):
        return True
    secret = _totp_secret()
    if not secret:
        return False
    code = (totp_code or "").strip()
    if not code:
        return False
    try:
        import pyotp

        totp = pyotp.TOTP(secret)
        w = int(os.getenv("HWIDO_OTP_VALID_WINDOW", "1") or 1)
        return bool(totp.verify(code, valid_window=max(0, min(w, 4))))
    except Exception as e:
        logger.warning(f"[PCAuto] TOTP: {e}")
        return False


def _rate_ok() -> bool:
    now = time.time()
    while _RATE_TS and now - _RATE_TS[0] > 5.0:
        _RATE_TS.popleft()
    return len(_RATE_TS) < MAX_RATE_PER_5SEC


def _record_rate() -> None:
    _RATE_TS.append(time.time())


def _log_exec(entry: Dict[str, Any]) -> None:
    _EXEC_LOG.append(entry)
    cat = entry.get("category") or "?"
    _CATEGORY_COUNTS[cat] = _CATEGORY_COUNTS.get(cat, 0) + 1


def _result(
    status: str,
    msg: str,
    *,
    category: str = "",
    name: str = "",
    dry: bool = False,
) -> Dict[str, Any]:
    return {
        "status": status,
        "msg": msg,
        "ts": time.time(),
        "category": category,
        "name": name,
        "dry": dry,
    }


def _trigger_failsafe_cooldown() -> None:
    global _FAILSAFE_UNTIL
    _FAILSAFE_UNTIL = time.time() + 5.0


def _parse_xy(text: str) -> Tuple[Optional[int], Optional[int]]:
    m = re.search(r"(\d+)\s*[,x]\s*(\d+)", text)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None, None


def _parse_path(text: str) -> str:
    m = re.search(r"[\"']([^\"']+)[\"']", text)
    if m:
        return m.group(1)
    m = re.search(r"([A-Za-z]:\\[^\s\"']+)", text)
    return m.group(1) if m else ""


def _parse_url(text: str) -> str:
    m = re.search(r"https?://\S+", text, re.I)
    if m:
        return m.group(0).rstrip(").,]")
    m = re.search(r"(www\.\S+)", text, re.I)
    if m:
        return "https://" + m.group(1).rstrip(").,]")
    return ""


def _hancom_resolve(exe: str) -> Optional[str]:
    for pattern_tpl in _HNC_OFFICE_GLOBS:
        for hit in glob.glob(pattern_tpl.format(exe=exe)):
            if os.path.isfile(hit):
                return hit
    return shutil.which(exe)


def _launch_hancom(app_key: str, dry: bool) -> Dict[str, Any]:
    cfg = PC_APP_PATTERNS_EXTRA.get(app_key)
    if not cfg:
        return _result("error", f"알 수 없는 한컴 앱: {app_key}")
    exe = cfg["exe"]
    path = _hancom_resolve(exe)
    if not path:
        return _result(
            "error",
            f"마스터, {app_key}({exe})을 표준 한컴 경로에서 찾지 못했어요. "
            "Office 2018~2024 설치 경로를 확인해 주세요.",
            name=app_key,
        )
    if dry:
        return _result("dry", f"[DRY] {app_key} → {path}", name=app_key, dry=True)
    try:
        subprocess.Popen([path], shell=False)
        return _result("ok", f"마스터, {app_key}을 실행했어요. ({path})", name=app_key)
    except OSError as e:
        return _result("error", f"{app_key} 실행 오류: {type(e).__name__}", name=app_key)


# ── handlers ──────────────────────────────────────────────────────

def _mouse_move(text: str, dry: bool) -> Dict[str, Any]:
    if not _pyautogui:
        return _result("error", "pyautogui 미설치 — 마우스 동작 비활성")
    x, y = _parse_xy(text)
    if x is None:
        return _result("error", "좌표를 알려주세요. 예: 마우스 500,300 이동")
    if dry:
        return _result("dry", f"[DRY] move ({x},{y})", category="mouse", dry=True)
    try:
        _pyautogui.moveTo(x, y, duration=0.2)
        return _result("ok", f"마우스 ({x},{y}) 이동", category="mouse")
    except Exception as e:
        if "FailSafe" in type(e).__name__:
            _trigger_failsafe_cooldown()
            return _result("error", "마우스 좌상단 도달, 안전 정지 (5초 쿨다운)", category="mouse")
        return _result("error", str(e), category="mouse")


def _mouse_click(text: str, dry: bool, clicks: int = 1, button: str = "left") -> Dict[str, Any]:
    if not _pyautogui:
        return _result("error", "pyautogui 미설치")
    if time.time() < _FAILSAFE_UNTIL:
        return _result("denied", "FailSafe 쿨다운 중")
    if dry:
        return _result("dry", f"[DRY] {button} click x{clicks}", category="mouse", dry=True)
    try:
        _pyautogui.click(clicks=clicks, button=button)
        return _result("ok", f"{button} 클릭 x{clicks}", category="mouse")
    except Exception as e:
        if "FailSafe" in type(e).__name__:
            _trigger_failsafe_cooldown()
            return _result("error", "마우스 좌상단 도달, 안전 정지", category="mouse")
        return _result("error", str(e), category="mouse")


def _mouse_drag(text: str, dry: bool) -> Dict[str, Any]:
    if not _pyautogui:
        return _result("error", "pyautogui 미설치")
    x, y = _parse_xy(text)
    if x is None:
        return _result("error", "드래그 끝 좌표 필요")
    if dry:
        return _result("dry", f"[DRY] drag to ({x},{y})", category="mouse", dry=True)
    try:
        _pyautogui.dragTo(x, y, duration=0.3, button="left")
        return _result("ok", f"드래그 ({x},{y})", category="mouse")
    except Exception as e:
        return _result("error", str(e), category="mouse")


def _mouse_scroll(text: str, dry: bool) -> Dict[str, Any]:
    if not _pyautogui:
        return _result("error", "pyautogui 미설치")
    n = -3 if re.search(r"아래|down", text, re.I) else 3
    if dry:
        return _result("dry", f"[DRY] scroll {n}", category="mouse", dry=True)
    _pyautogui.scroll(n)
    return _result("ok", f"스크롤 {n}", category="mouse")


def _hotkey(keys: List[str], dry: bool, label: str) -> Dict[str, Any]:
    if not _pyautogui:
        return _result("error", "pyautogui 미설치", category="keyboard")
    if dry:
        return _result("dry", f"[DRY] {label}", category="keyboard", dry=True)
    _pyautogui.hotkey(*keys)
    return _result("ok", label, category="keyboard")


def _type_text(text: str, dry: bool) -> Dict[str, Any]:
    if not _pyautogui:
        return _result("error", "pyautogui 미설치", category="keyboard")
    m = re.search(r"[\"']([^\"']+)[\"']", text) or re.search(r"입력[:\s]+(.+)$", text)
    payload = (m.group(1) if m else "").strip()
    if not payload:
        return _result("error", "입력할 텍스트를 알려주세요", category="keyboard")
    if dry:
        return _result("dry", f"[DRY] type: {payload[:40]}", category="keyboard", dry=True)
    _pyautogui.write(payload, interval=0.02)
    return _result("ok", f"입력: {payload[:60]}", category="keyboard")


def _win_hotkey(vk: str, dry: bool, label: str) -> Dict[str, Any]:
    import ctypes

    if dry:
        return _result("dry", f"[DRY] {label}", category="window", dry=True)
    try:
        ctypes.windll.user32.keybd_event(ord(vk.upper()), 0, 0, 0)
        ctypes.windll.user32.keybd_event(ord(vk.upper()), 0, 2, 0)
        return _result("ok", label, category="window")
    except Exception as e:
        return _result("error", str(e), category="window")


def _shell(cmd: List[str], dry: bool, label: str, category: str = "system") -> Dict[str, Any]:
    if dry:
        return _result("dry", f"[DRY] {' '.join(cmd)}", category=category, dry=True)
    try:
        subprocess.run(cmd, shell=False, check=False, timeout=30)
        return _result("ok", label, category=category)
    except Exception as e:
        return _result("error", str(e), category=category)


HANDLERS: Dict[str, Callable[[str, bool], Dict[str, Any]]] = {}


def _register_handlers() -> None:
    if HANDLERS:
        return
    HANDLERS.update(
        {
            "_mouse_move": _mouse_move,
            "_mouse_click": lambda t, d: _mouse_click(t, d, 1, "left"),
            "_mouse_double_click": lambda t, d: _mouse_click(t, d, 2, "left"),
            "_mouse_right_click": lambda t, d: _mouse_click(t, d, 1, "right"),
            "_mouse_drag": _mouse_drag,
            "_mouse_scroll": _mouse_scroll,
            "_type_text": _type_text,
            "_hotkey_copy": lambda t, d: _hotkey(["ctrl", "c"], d, "복사"),
            "_hotkey_paste": lambda t, d: _hotkey(["ctrl", "v"], d, "붙여넣기"),
            "_hotkey_cut": lambda t, d: _hotkey(["ctrl", "x"], d, "잘라내기"),
            "_hotkey_save": lambda t, d: _hotkey(["ctrl", "s"], d, "저장"),
            "_hotkey_undo": lambda t, d: _hotkey(["ctrl", "z"], d, "실행 취소"),
            "_hotkey_redo": lambda t, d: _hotkey(["ctrl", "y"], d, "다시 실행"),
            "_hotkey_select_all": lambda t, d: _hotkey(["ctrl", "a"], d, "전체 선택"),
            "_minimize_all": lambda t, d: _shell(
                ["powershell", "-Command", "(New-Object -ComObject Shell.Application).MinimizeAll()"],
                d,
                "모든 창 최소화",
                "window",
            ),
            "_restore_window": lambda t, d: _shell(
                ["powershell", "-Command", "(New-Object -ComObject Shell.Application).UndoMinimizeAll()"],
                d,
                "창 복원",
                "window",
            ),
            "_maximize_window": lambda t, d: _hotkey(["win", "up"], d, "창 최대화") if _pyautogui else _result("error", "pyautogui 필요"),
            "_close_active": lambda t, d: _hotkey(["alt", "f4"], d, "활성 창 닫기"),
            "_switch_window": lambda t, d: _hotkey(["alt", "tab"], d, "창 전환"),
            "_snap_left": lambda t, d: _hotkey(["win", "left"], d, "왼쪽 스냅"),
            "_snap_right": lambda t, d: _hotkey(["win", "right"], d, "오른쪽 스냅"),
            "_show_desktop": lambda t, d: _hotkey(["win", "d"], d, "바탕화면 보기"),
            "_clipboard_read": lambda t, d: (
                _result("dry", "[DRY] clipboard read", category="clipboard", dry=True)
                if d
                else _result(
                    "ok",
                    (_pyperclip.paste() if _pyperclip else "")[:500] or "(비어 있음)",
                    category="clipboard",
                )
            ),
            "_clipboard_write": _clipboard_write_fn,
            "_clipboard_clear": lambda t, d: (
                _result("dry", "[DRY] clear clipboard", category="clipboard", dry=True)
                if d
                else (
                    _pyperclip.copy("") if _pyperclip else None,
                    _result("ok", "클립보드 비움", category="clipboard"),
                )[1]
                if _pyperclip
                else _result("error", "pyperclip 미설치", category="clipboard")
            ),
            "_clipboard_append": lambda t, d: _result("error", "append: clipboard_write 사용", category="clipboard"),
            "_screenshot_full": lambda t, d: _screenshot(t, d, "full"),
            "_screenshot_region": lambda t, d: _screenshot(t, d, "region"),
            "_screenshot_active_window": lambda t, d: _screenshot(t, d, "active"),
            "_screenshot_save_desktop": lambda t, d: _screenshot(t, d, "desktop"),
            "_open_explorer": lambda t, d: _shell(["explorer"], d, "탐색기 열기", "file"),
            "_create_folder": lambda t, d: _file_mkdir(t, d),
            "_delete_file": lambda t, d: _file_delete(t, d),
            "_rename_file": lambda t, d: _file_rename(t, d),
            "_copy_file": lambda t, d: _file_copy(t, d),
            "_move_file": lambda t, d: _file_move(t, d),
            "_zip_folder": lambda t, d: _file_zip(t, d),
            "_unzip": lambda t, d: _file_unzip(t, d),
            "_volume_up": lambda t, d: _shell(
                ["powershell", "-Command", "(New-Object -ComObject WScript.Shell).SendKeys([char]175)"],
                d,
                "볼륨 업",
            ),
            "_volume_down": lambda t, d: _shell(
                ["powershell", "-Command", "(New-Object -ComObject WScript.Shell).SendKeys([char]174)"],
                d,
                "볼륨 다운",
            ),
            "_mute": lambda t, d: _shell(
                ["powershell", "-Command", "(New-Object -ComObject WScript.Shell).SendKeys([char]173)"],
                d,
                "음소거",
            ),
            "_lock_screen": lambda t, d: _shell(["rundll32.exe", "user32.dll,LockWorkStation"], d, "화면 잠금", "system"),
            "_sleep": lambda t, d: _shell(
                ["powershell", "-Command", "Add-Type -Assembly System.Windows.Forms; [System.Windows.Forms.Application]::SetSuspendState('Suspend',$false,$false)"],
                d,
                "절전",
                "system",
            ),
            "_brightness": lambda t, d: _result("ok", "밝기: 전원/모니터 드라이버 의존 — 수동 조절 권장", category="system"),
            "_open_url": lambda t, d: _browser_url(t, d),
            "_browser_new_tab": lambda t, d: _hotkey(["ctrl", "t"], d, "새 탭"),
            "_browser_close_tab": lambda t, d: _hotkey(["ctrl", "w"], d, "탭 닫기"),
            "_browser_refresh": lambda t, d: _hotkey(["f5"], d, "새로고침"),
            "_browser_back": lambda t, d: _hotkey(["alt", "left"], d, "뒤로"),
            "_browser_forward": lambda t, d: _hotkey(["alt", "right"], d, "앞으로"),
        }
    )


def _screenshot(text: str, dry: bool, mode: str) -> Dict[str, Any]:
    if not _ImageGrab:
        return _result("error", "PIL.ImageGrab 미설치", category="screenshot")
    desk = os.path.join(os.path.expanduser("~"), "Desktop")
    ts = time.strftime("%Y%m%d_%H%M%S")
    path = os.path.join(desk, f"hwido_screen_{ts}.png")
    if dry:
        return _result("dry", f"[DRY] screenshot → {path}", category="screenshot", dry=True)
    try:
        if mode == "region":
            x, y = _parse_xy(text) or (0, 0)
            w, h = 800, 600
            img = _ImageGrab.grab(bbox=(x, y, x + w, y + h))
        else:
            img = _ImageGrab.grab()
        img.save(path)
        return _result("ok", f"스크린샷 저장: {path}", category="screenshot")
    except Exception as e:
        return _result("error", str(e), category="screenshot")


def _file_mkdir(text: str, dry: bool) -> Dict[str, Any]:
    p = _parse_path(text) or os.path.join(os.path.expanduser("~"), "Desktop", "hwido_new")
    if dry:
        return _result("dry", f"[DRY] mkdir {p}", category="file", dry=True)
    os.makedirs(p, exist_ok=True)
    return _result("ok", f"폴더 생성: {p}", category="file")


def _file_delete(text: str, dry: bool) -> Dict[str, Any]:
    p = _parse_path(text)
    if not p:
        return _result("error", "삭제할 경로 필요", category="file")
    if dry:
        return _result("dry", f"[DRY] delete {p}", category="file", dry=True)
    if os.path.isfile(p):
        os.remove(p)
        return _result("ok", f"삭제: {p}", category="file")
    return _result("error", "파일 없음", category="file")


def _file_rename(text: str, dry: bool) -> Dict[str, Any]:
    p = _parse_path(text)
    if not p or not os.path.isfile(p):
        return _result("error", "원본 경로 필요", category="file")
    new = p + ".renamed"
    if dry:
        return _result("dry", f"[DRY] rename {p}", category="file", dry=True)
    os.rename(p, new)
    return _result("ok", f"이름 변경: {new}", category="file")


def _file_copy(text: str, dry: bool) -> Dict[str, Any]:
    p = _parse_path(text)
    if not p:
        return _result("error", "복사 경로 필요", category="file")
    dst = p + ".copy"
    if dry:
        return _result("dry", f"[DRY] copy {p}", category="file", dry=True)
    shutil.copy2(p, dst)
    return _result("ok", f"복사: {dst}", category="file")


def _file_move(text: str, dry: bool) -> Dict[str, Any]:
    p = _parse_path(text)
    if not p:
        return _result("error", "이동 경로 필요", category="file")
    dst = os.path.join(os.path.dirname(p), "moved_" + os.path.basename(p))
    if dry:
        return _result("dry", f"[DRY] move {p}", category="file", dry=True)
    shutil.move(p, dst)
    return _result("ok", f"이동: {dst}", category="file")


def _file_zip(text: str, dry: bool) -> Dict[str, Any]:
    import zipfile

    p = _parse_path(text) or os.path.expanduser("~\\Desktop")
    zpath = p.rstrip("\\/") + ".zip"
    if dry:
        return _result("dry", f"[DRY] zip {p}", category="file", dry=True)
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
        if os.path.isdir(p):
            for root, _, files in os.walk(p):
                for fn in files:
                    fp = os.path.join(root, fn)
                    zf.write(fp, os.path.relpath(fp, p))
        elif os.path.isfile(p):
            zf.write(p, os.path.basename(p))
    return _result("ok", f"압축: {zpath}", category="file")


def _file_unzip(text: str, dry: bool) -> Dict[str, Any]:
    import zipfile

    p = _parse_path(text)
    if not p or not p.lower().endswith(".zip"):
        return _result("error", ".zip 경로 필요", category="file")
    out = p[:-4]
    if dry:
        return _result("dry", f"[DRY] unzip {p}", category="file", dry=True)
    with zipfile.ZipFile(p, "r") as zf:
        zf.extractall(out)
    return _result("ok", f"압축 해제: {out}", category="file")


def _clipboard_write_fn(text: str, dry: bool) -> Dict[str, Any]:
    if not _pyperclip:
        return _result("error", "pyperclip 미설치", category="clipboard")
    if dry:
        return _result("dry", "[DRY] clipboard write", category="clipboard", dry=True)
    m = re.search(r"[\"']([^\"']+)[\"']", text)
    payload = m.group(1) if m else text[:200]
    _pyperclip.copy(payload)
    return _result("ok", "클립보드에 복사했어요", category="clipboard")


def _browser_url(text: str, dry: bool) -> Dict[str, Any]:
    url = _parse_url(text)
    if not url:
        return _result("error", "URL 필요", category="browser")
    if dry:
        return _result("dry", f"[DRY] open {url}", category="browser", dry=True)
    import webbrowser

    webbrowser.open(url)
    return _result("ok", f"브라우저: {url}", category="browser")


def _pat(
    id_: int,
    name: str,
    category: str,
    patterns: List[str],
    handler: str,
    *,
    params: Optional[List[str]] = None,
    risk: str = "low",
    requires_totp: bool = False,
) -> Dict[str, Any]:
    return {
        "id": id_,
        "name": name,
        "category": category,
        "patterns": patterns,
        "params": params or [],
        "risk": risk,
        "requires_totp": requires_totp,
        "handler": handler,
    }


PC_AUTOMATION_PATTERNS: List[Dict[str, Any]] = [
    _pat(1, "마우스 이동", "mouse", [r"마우스.*이동", r"커서.*옮", r"포인터.*이동"], "_mouse_move", params=["x", "y"]),
    _pat(2, "마우스 클릭", "mouse", [r"마우스.*클릭", r"클릭해"], "_mouse_click"),
    _pat(3, "더블 클릭", "mouse", [r"더블\s*클릭", r"두\s*번\s*클릭"], "_mouse_double_click"),
    _pat(4, "우클릭", "mouse", [r"우클릭", r"오른쪽\s*클릭"], "_mouse_right_click"),
    _pat(5, "드래그", "mouse", [r"드래그", r"끌어"], "_mouse_drag", params=["x", "y"]),
    _pat(6, "스크롤", "mouse", [r"스크롤", r"마우스\s*휠"], "_mouse_scroll"),
    _pat(7, "텍스트 입력", "keyboard", [r"입력해", r"타이핑", r"글자.*쳐"], "_type_text", params=["text"]),
    _pat(8, "복사", "keyboard", [r"복사해", r"ctrl\s*c", r"컨트롤\s*c"], "_hotkey_copy"),
    _pat(9, "붙여넣기", "keyboard", [r"붙여넣", r"paste", r"ctrl\s*v"], "_hotkey_paste"),
    _pat(10, "잘라내기", "keyboard", [r"잘라내", r"cut"], "_hotkey_cut"),
    _pat(11, "저장", "keyboard", [r"저장해", r"ctrl\s*s", r"세이브"], "_hotkey_save"),
    _pat(12, "실행 취소", "keyboard", [r"실행\s*취소", r"undo"], "_hotkey_undo"),
    _pat(13, "다시 실행", "keyboard", [r"다시\s*실행", r"redo"], "_hotkey_redo"),
    _pat(14, "전체 선택", "keyboard", [r"전체\s*선택", r"select\s*all"], "_hotkey_select_all"),
    _pat(15, "모두 최소화", "window", [r"모두\s*최소화", r"창.*최소화"], "_minimize_all"),
    _pat(16, "창 복원", "window", [r"창\s*복원", r"최소화\s*풀"], "_restore_window"),
    _pat(17, "창 최대화", "window", [r"창\s*최대화", r"최대화해"], "_maximize_window"),
    _pat(18, "활성 창 닫기", "window", [r"창\s*닫", r"닫아줘", r"alt\s*f4"], "_close_active"),
    _pat(19, "창 전환", "window", [r"창\s*전환", r"alt\s*tab"], "_switch_window"),
    _pat(20, "왼쪽 스냅", "window", [r"왼쪽\s*스냅", r"왼쪽\s*반"], "_snap_left"),
    _pat(21, "오른쪽 스냅", "window", [r"오른쪽\s*스냅", r"오른쪽\s*반"], "_snap_right"),
    _pat(22, "바탕화면 보기", "window", [r"바탕화면", r"데스크톱\s*보"], "_show_desktop"),
    _pat(23, "클립보드 읽기", "clipboard", [r"클립보드.*읽", r"복사된\s*내용"], "_clipboard_read"),
    _pat(24, "클립보드 쓰기", "clipboard", [r"클립보드.*써", r"클립보드.*복사"], "_clipboard_write"),
    _pat(25, "클립보드 비우기", "clipboard", [r"클립보드.*비"], "_clipboard_clear"),
    _pat(26, "클립보드 추가", "clipboard", [r"클립보드.*추가"], "_clipboard_append"),
    _pat(27, "전체 스크린샷", "screenshot", [r"스크린샷", r"화면\s*캡처", r"캡처해"], "_screenshot_full"),
    _pat(28, "영역 스크린샷", "screenshot", [r"영역.*캡처", r"부분.*스크린"], "_screenshot_region"),
    _pat(29, "활성 창 캡처", "screenshot", [r"활성\s*창.*캡처"], "_screenshot_active_window"),
    _pat(30, "데스크탑 저장", "screenshot", [r"데스크탑.*저장", r"바탕.*캡처"], "_screenshot_save_desktop"),
    _pat(31, "탐색기 열기", "file", [r"탐색기", r"파일\s*탐색"], "_open_explorer"),
    _pat(32, "폴더 만들기", "file", [r"폴더\s*만들", r"디렉터리\s*생성"], "_create_folder"),
    _pat(33, "파일 삭제", "file", [r"파일\s*삭제", r"지워줘"], "_delete_file", risk="high", requires_totp=True),
    _pat(34, "파일 이름 변경", "file", [r"이름\s*바꿔", r"rename"], "_rename_file"),
    _pat(35, "파일 복사", "file", [r"파일\s*복사"], "_copy_file"),
    _pat(36, "파일 이동", "file", [r"파일\s*이동"], "_move_file"),
    _pat(37, "폴더 압축", "file", [r"압축해", r"zip"], "_zip_folder"),
    _pat(38, "압축 해제", "file", [r"압축\s*풀", r"unzip"], "_unzip", risk="high", requires_totp=True),
    _pat(39, "볼륨 업", "system", [r"볼륨\s*업", r"소리\s*키워"], "_volume_up"),
    _pat(40, "볼륨 다운", "system", [r"볼륨\s*다운", r"소리\s*줄"], "_volume_down"),
    _pat(41, "음소거", "system", [r"음소거", r"mute"], "_mute"),
    _pat(42, "화면 잠금", "system", [r"잠가", r"lock\s*screen", r"pc\s*잠"], "_lock_screen", risk="high", requires_totp=True),
    _pat(43, "절전", "system", [r"절전", r"sleep"], "_sleep", risk="high", requires_totp=True),
    _pat(44, "밝기", "system", [r"밝기", r"brightness"], "_brightness", risk="high", requires_totp=True),
    _pat(45, "URL 열기", "browser", [r"url\s*열", r"사이트\s*열", r"http"], "_open_url", params=["url"]),
    _pat(46, "새 탭", "browser", [r"새\s*탭"], "_browser_new_tab"),
    _pat(47, "탭 닫기", "browser", [r"탭\s*닫"], "_browser_close_tab"),
    _pat(48, "새로고침", "browser", [r"새로고침", r"refresh"], "_browser_refresh"),
    _pat(49, "뒤로", "browser", [r"뒤로\s*가", r"back"], "_browser_back"),
    _pat(50, "앞으로", "browser", [r"앞으로\s*가", r"forward"], "_browser_forward"),
]

_register_handlers()


def detect_pc_automation(text: str) -> Optional[Dict[str, Any]]:
    if not ENABLED or not _env_full_pc():
        return None
    if is_hypothetical(text):
        return {"action": "no_action", "reason": "hypothetical"}
    t = (text or "").strip()
    if not t:
        return None
    for app, cfg in PC_APP_PATTERNS_EXTRA.items():
        if not re.search(r"(실행|켜|열어|띄워|시작)", t, re.I):
            continue
        for p in cfg["patterns"]:
            if re.search(p, t, re.I):
                return {
                    "action": "hancom_launch",
                    "app": app,
                    "exe": cfg["exe"],
                    "category": "hancom",
                    "name": app,
                    "raw": t,
                    "risk": "low",
                    "requires_totp": False,
                }
    for item in PC_AUTOMATION_PATTERNS:
        for p in item["patterns"]:
            if re.search(p, t, re.I):
                out = dict(item)
                out["raw"] = t
                out["action"] = "automation"
                return out
    return None


def execute_pc_automation(
    action_dict: Dict[str, Any],
    dry_run: Optional[bool] = None,
    totp_code: Optional[str] = None,
) -> Dict[str, Any]:
    dry = DRY_RUN if dry_run is None else bool(dry_run)
    if not ENABLED:
        return _result("denied", "HWIDO_PC_AUTOMATION=0")
    if not _env_full_pc():
        return _result("denied", "HWIDO_FULL_PC=0 — PC 자동화 제한")
    if action_dict.get("action") == "no_action":
        return _result("denied", "가정형 질문 — 자동 실행 안 함")
    if time.time() < _FAILSAFE_UNTIL:
        return _result("denied", "FailSafe 쿨다운 중 (5초)")
    if not _rate_ok():
        return _result("denied", f"5초당 {MAX_RATE_PER_5SEC}회 제한 초과")
    if action_dict.get("requires_totp") and not require_totp_approval(action_dict, totp_code):
        if not _totp_secret():
            return _result(
                "denied",
                "고위험 동작 — HWIDO_TOTP_SECRET(또는 HWIDO_OTP_SECRET) 미설정으로 거부",
            )
        return _result("denied", "고위험 동작 — TOTP 6자리 승인 필요 (!승인 코드)")
    _record_rate()
    if action_dict.get("action") == "hancom_launch":
        r = _launch_hancom(action_dict.get("app", ""), dry)
    else:
        hname = action_dict.get("handler", "")
        fn = HANDLERS.get(hname)
        if not fn:
            r = _result("error", f"핸들러 없음: {hname}")
        else:
            r = fn(action_dict.get("raw", ""), dry)
    r["id"] = action_dict.get("id")
    r["name"] = action_dict.get("name", r.get("name", ""))
    _log_exec(r)
    return r


def get_automation_report() -> str:
    cats: Dict[str, int] = {}
    for p in PC_AUTOMATION_PATTERNS:
        cats[p["category"]] = cats.get(p["category"], 0) + 1
    lines = [
        f"PC 자동화 {PC_AUTOMATION_VERSION}",
        f"패턴 수: {len(PC_AUTOMATION_PATTERNS)} (목표 50)",
        f"DRY_RUN={DRY_RUN} ENABLED={ENABLED} rate≤{MAX_RATE_PER_5SEC}/5s",
        "",
        "카테고리별 패턴:",
    ]
    for c, n in sorted(cats.items()):
        lines.append(f"  • {c}: {n} (실행 { _CATEGORY_COUNTS.get(c, 0)}회)")
    lines.append(f"\n한컴 확장 앱: {len(PC_APP_PATTERNS_EXTRA)}종")
    lines.append(f"총 실행 로그: {len(_EXEC_LOG)}건")
    recent = list(_EXEC_LOG)[-5:]
    if recent:
        lines.append("\n최근 5건:")
        for e in recent:
            lines.append(
                f"  - [{e.get('status')}] {e.get('name') or e.get('category')}: {str(e.get('msg',''))[:60]}"
            )
    return "\n".join(lines)
