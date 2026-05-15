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
    r"(실행|켜|열어|띄워|시작|불러|run|start|launch|open)", re.I
)
CAPABILITY_INTENT = re.compile(r"(가능|할\s*수\s*있|access|접근)", re.I)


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
    if not LAUNCH_INTENT.search(t):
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
    for app, cfg in PC_APP_PATTERNS.items():
        for p in cfg["patterns"]:
            if re.search(p, t, re.I):
                return {
                    "action": "launch",
                    "app": app,
                    "exe": cfg["exe"][0],
                    "paths": list(cfg["paths"]),
                    "raw": t,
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
        for p in paths:
            expanded = os.path.expandvars(p)
            if os.path.isfile(expanded):
                try:
                    subprocess.Popen([expanded], shell=False)
                    return f"마스터, {app}을 실행했어요."
                except OSError as e:
                    return f"마스터, {app} 실행 중 오류: {type(e).__name__}"
            which = shutil.which(expanded) or shutil.which(exe)
            if which:
                try:
                    subprocess.Popen([which], shell=False)
                    return f"마스터, {app}을 실행했어요. ({which})"
                except OSError as e:
                    return f"마스터, {app} 실행 중 오류: {type(e).__name__}"
        return f"마스터, {app}의 실행 파일을 찾지 못했어요. 설치 경로를 확인해 주세요."
    return ""
