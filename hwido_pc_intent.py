"""hwido_pc_intent.py — v30.2 자연어 PC 앱 실행·역량 확인."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional

PC_APP_PATTERNS: Dict[str, Dict[str, Any]] = {
    "카카오톡": {
        "patterns": [r"카카오톡|카톡|kakao"],
        "exe": ["KakaoTalk.exe"],
        "paths": [
            r"C:\Program Files (x86)\Kakao\KakaoTalk\KakaoTalk.exe",
            r"C:\Program Files\Kakao\KakaoTalk\KakaoTalk.exe",
            r"%LOCALAPPDATA%\Kakao\KakaoTalk\KakaoTalk.exe",
        ],
    },
    "한글": {
        "patterns": [r"한글\s*워드|한워드|hwp|아래아\s*한글"],
        "exe": ["Hwp.exe", "HwordEx.exe"],
        "paths": [
            r"C:\Program Files (x86)\Hnc\Office\HwpRunner.exe",
            r"C:\Program Files\Hnc\Office\HwpRunner.exe",
        ],
    },
    "엑셀": {
        "patterns": [r"엑셀|excel|xlsx"],
        "exe": ["EXCEL.EXE"],
        "paths": [r"C:\Program Files\Microsoft Office\root\Office16\EXCEL.EXE"],
    },
    "워드": {
        "patterns": [r"\bms\s*워드|마이크로소프트\s*워드|^워드\b|winword"],
        "exe": ["WINWORD.EXE"],
        "paths": [r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE"],
    },
    "메모장": {
        "patterns": [r"메모장|notepad"],
        "exe": ["notepad.exe"],
        "paths": ["notepad.exe"],
    },
    "계산기": {
        "patterns": [r"계산기|calc"],
        "exe": ["calc.exe"],
        "paths": ["calc.exe"],
    },
    "크롬": {
        "patterns": [r"크롬|chrome"],
        "exe": ["chrome.exe"],
        "paths": [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ],
    },
    "엣지": {
        "patterns": [r"엣지|edge\b"],
        "exe": ["msedge.exe"],
        "paths": [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"],
    },
    "디스코드": {
        "patterns": [r"디스코드|discord"],
        "exe": ["Discord.exe"],
        "paths": [r"%LOCALAPPDATA%\Discord\Update.exe"],
    },
    "vscode": {
        "patterns": [r"vs\s*code|visual\s*studio\s*code|코드\s*편집기"],
        "exe": ["Code.exe"],
        "paths": [r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe"],
    },
}

LAUNCH_INTENT = re.compile(
    r"(실행해|열어|켜줘|꺼줘|실행시켜|작업\s*이어|이어서\s*해|"
    r"창\s*열어|닫아줘|클릭해|입력해줘|화면\s*캡처|스크린샷|"
    r"실행|켜|띄워|시작|불러|run|start|launch|open)",
    re.I,
)
PC_INTENT_NEGATIVE = re.compile(
    r"(궁금|알려|뭐야|뭐지|어떻|왜|언제|어디|설명|말해|"
    r"생각|느낌|기분|이야기|얘기|대화|잡담)",
    re.I,
)
PC_TARGET_RE = re.compile(
    r"(카톡|카카오|크롬|엣지|메모장|탐색기|폴더|파일|"
    r"앱|프로그램|창|화면|한글|엑셀|워드|디스코드|"
    r"vscode|vs\s*code|.*해줘$)",
    re.I,
)
CAPABILITY_INTENT = re.compile(r"(가능|할\s*수\s*있|access|접근)", re.I)

# 사이트 별칭 → 브라우저 실행 시 URL 인자
_SITE_URLS: Dict[str, str] = {
    "naver": "https://www.naver.com",
    "네이버": "https://www.naver.com",
    "google": "https://www.google.com",
    "구글": "https://www.google.com",
    "youtube": "https://www.youtube.com",
    "유튜브": "https://www.youtube.com",
    "daum": "https://www.daum.net",
    "다음": "https://www.daum.net",
}


def _resolve_launch_url(text: str) -> str:
    """자연어에서 브라우저에 넘길 URL 추출."""
    t = (text or "").strip()
    if not t:
        return ""
    try:
        from hwido_pc_automation import _parse_url

        u = _parse_url(t)
        if u:
            return u
    except ImportError:
        pass
    m = re.search(r"https?://\S+", t, re.I)
    if m:
        return m.group(0).rstrip(").,]")
    m = re.search(r"(www\.\S+)", t, re.I)
    if m:
        return "https://" + m.group(1).rstrip(").,]")
    low = t.lower()
    for alias, url in _SITE_URLS.items():
        if alias.lower() in low or alias in t:
            return url
    return ""


def is_pc_intent(user_input: str) -> bool:
    """강동사+대상이 함께 있을 때만 PC 인텐트."""
    t = (user_input or "").strip()
    if not t or PC_INTENT_NEGATIVE.search(t):
        return False
    if not LAUNCH_INTENT.search(t):
        return False
    return bool(PC_TARGET_RE.search(t))


def _full_pc_allowed() -> bool:
    v = (os.getenv("HWIDO_FULL_PC", "1") or "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def detect_pc_action(text: str) -> Optional[Dict[str, Any]]:
    """자연어 → PC 액션 딕셔너리."""
    t = (text or "").strip()
    if not t:
        return None
    try:
        from hwido_pc_automation import is_hypothetical

        if is_hypothetical(t):
            return {"action": "no_action", "reason": "hypothetical"}
    except ImportError:
        pass
    if PC_INTENT_NEGATIVE.search(t) and not LAUNCH_INTENT.search(t):
        return None
    if not is_pc_intent(t) and not LAUNCH_INTENT.search(t):
        if CAPABILITY_INTENT.search(t):
            for app, cfg in PC_APP_PATTERNS.items():
                for p in cfg["patterns"]:
                    if re.search(p, t, re.I):
                        return {
                            "action": "capability_check",
                            "app": app,
                            "exe": cfg["exe"][0],
                            "paths": list(cfg["paths"]),
                            "raw": t,
                        }
        return None
    if not is_pc_intent(t):
        return None
    for app, cfg in PC_APP_PATTERNS.items():
        for p in cfg["patterns"]:
            if re.search(p, t, re.I):
                url = ""
                if app in ("크롬", "엣지"):
                    url = _resolve_launch_url(t)
                return {
                    "action": "launch",
                    "app": app,
                    "exe": cfg["exe"][0],
                    "paths": list(cfg["paths"]),
                    "raw": t,
                    "url": url,
                }
    return None


def execute_pc_action(action_dict: Dict[str, Any]) -> str:
    """PC 액션 실행. HWIDO_FULL_PC=0 이면 거부."""
    if not _full_pc_allowed():
        return (
            "마스터, PC 앱 실행은 현재 제한 모드예요(HWIDO_FULL_PC=0). "
            "`.env`에서 HWIDO_FULL_PC=1 로 켜 주세요."
        )
    app = action_dict.get("app", "?")
    paths: List[str] = list(action_dict.get("paths") or [])
    exe = action_dict.get("exe", "")
    act = action_dict.get("action", "launch")
    if act == "capability_check":
        found: List[str] = []
        for p in paths:
            expanded = os.path.expandvars(p)
            if os.path.isfile(expanded) or shutil.which(expanded):
                found.append(expanded)
        if found:
            return (
                f"마스터, {app}은 이 PC에 설치되어 있어요. 실행할까요? "
                f"'{app} 실행해줘' 라고 말씀해 주세요."
            )
        return (
            f"마스터, {app}을 표준 경로에서 찾지 못했어요. "
            "설치 안 되었거나 다른 경로에 있어요."
        )
    if act == "launch":
        url = (action_dict.get("url") or "").strip()
        if not url:
            url = _resolve_launch_url(action_dict.get("raw") or "")
        def _launch(exe_path: str) -> str:
            args = [exe_path] + ([url] if url else [])
            subprocess.Popen(args, shell=False)
            if url:
                return f"마스터, {app}으로 {url} 을(를) 열었어요."
            return f"마스터, {app}을 실행했어요."

        for p in paths:
            expanded = os.path.expandvars(p)
            if os.path.isfile(expanded):
                try:
                    return _launch(expanded)
                except OSError as e:
                    return f"마스터, {app} 실행 중 오류: {type(e).__name__}"
            which = shutil.which(expanded) or shutil.which(exe)
            if which:
                try:
                    msg = _launch(which)
                    return f"{msg} ({which})" if not url else msg
                except OSError as e:
                    return f"마스터, {app} 실행 중 오류: {type(e).__name__}"
        return f"마스터, {app}의 실행 파일을 찾지 못했어요. 설치 경로를 확인해 주세요."
    return ""
