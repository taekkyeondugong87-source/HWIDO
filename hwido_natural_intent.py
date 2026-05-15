"""hwido_natural_intent.py — v30.1 자연어 명령 의도 감지."""
from __future__ import annotations

import re
from typing import Dict, List, Optional

NATURAL_INTENT_PATTERNS: Dict[str, List[str]] = {
    "consciousness": [
        r"의식\s*통합도",
        r"의식이\s*어때",
        r"φ\s*어때",
        r"phi\s*어때",
        r"통합도\s*보여",
        r"의식\s*어디까지",
    ],
    "consciousness_history": [
        r"의식\s*최근",
        r"φ\s*분포",
        r"phi\s*분포",
        r"통합도\s*추이",
    ],
    "nature": [
        r"본성\s*어때",
        r"너의\s*본성",
        r"넌\s*누구야",
        r"너는\s*누구",
        r"성격\s*어때",
        r"trait\s*어때",
        r"각인.*어때",
    ],
    "growth": [
        r"성장.*어때",
        r"성장\s*트리",
        r"성장\s*나무",
        r"가지.*어때",
        r"얼마나\s*컸어",
        r"많이\s*컸",
    ],
    "task_resume": [
        r"이어서\s*해",
        r"작업\s*계속",
        r"하던\s*거",
        r"중단된\s*일",
        r"미완료\s*작업",
        r"이어\s*가",
    ],
    "learning_status": [
        r"학습\s*어때",
        r"공부\s*어때",
        r"얼마나\s*배웠",
        r"진도\s*어때",
        r"학습\s*현황",
        r"뭐\s*배웠",
    ],
    "self_capability": [
        r"접근.*있어",
        r"할\s*수\s*있는\s*(거|것|일)",
        r"(권한|역량|능력).*어디까지",
        r"(설치.*프로그램|로컬\s*pc).*접근",
        r"뭐\s*할\s*수\s*있",
        r"pc에\s*뭐",
        r"현재\s*pc",
    ],
    "mail_check": [
        r"(메일|이메일|편지).*(있어|왔어|확인)",
        r"중요한\s*메일",
        r"읽지\s*않은",
        r"메일\s*있",
    ],
    "calendar_today": [
        r"오늘.*(일정|스케줄|약속|미팅|회의)",
        r"(일정|스케줄).*(오늘|알려)",
    ],
    "calendar_week": [
        r"(이번\s*주|일주일).*(일정|스케줄)",
        r"주간\s*일정",
    ],
    "briefing_now": [
        r"브리핑",
        r"아침\s*보고",
        r"상황\s*요약",
        r"오늘.*뭐",
    ],
    "graph_viz": [
        r"그래프\s*보여",
        r"신경망\s*시각",
        r"지식\s*지도",
        r"학습\s*그래프",
        r"시각화",
        r"네트워크\s*보여",
    ],
    "curiosity": [
        r"호기심",
        r"새로움",
        r"뭐가\s*새로",
        r"관심사",
        r"novelty",
        r"내재\s*동기",
    ],
    "diagnose": [
        r"진단",
        r"문제\s*있",
        r"오류\s*있",
        r"오류\s*어때",
        r"자가\s*복구",
        r"자가치유",
        r"헬스\s*체크",
        r"헬스체크",
    ],
    "db_status": [
        r"DB\s*정리",
        r"데이터베이스\s*상태",
        r"db\s*상태",
        r"디비\s*상태",
    ],
    "vector_prune": [
        r"벡터",
        r"임베딩",
        r"임베딩\s*정리",
        r"벡터\s*청소",
        r"청소",
    ],
    "totp_status": [
        r"토템",
        r"2차\s*인증",
        r"OTP",
        r"otp",
        r"회전",
    ],
    "active_inference": [
        r"다음에\s*뭐\s*할",
        r"내\s*다음\s*행동",
        r"다음\s*행동\s*예측",
        r"뭐\s*할\s*것\s*같",
        r"예측해봐",
        r"예측\s*해\s*줘",
        r"행동\s*예측",
        r"다음.*예측",
        r"능동\s*추론",
        r"자유\s*에너지",
    ],
}


def detect_natural_intent(text: str) -> Optional[str]:
    t = (text or "").strip()
    if not t or t.startswith("!"):
        return None
    for intent, patterns in NATURAL_INTENT_PATTERNS.items():
        for p in patterns:
            if re.search(p, t, re.I):
                return intent
    return None


def natural_intent_to_command(intent: str) -> Optional[str]:
    """감지된 의도 → !명령 문자열."""
    mapping = {
        "consciousness": "!의식",
        "consciousness_history": "!의식",
        "nature": "!본성",
        "growth": "!성장트리",
        "task_resume": "!작업계속",
        "learning_status": "!학습현황",
        "self_capability": "!역량",
        "active_inference": "!능동추론",
        "curiosity": "!호기심",
        "mail_check": "!메일",
        "calendar_today": "!일정",
        "calendar_week": "!주간일정",
        "briefing_now": "!브리핑",
        "graph_viz": "!그래프",
        "diagnose": "!진단",
        "db_status": "!DB",
        "vector_prune": "!벡터",
        "totp_status": "!토템",
    }
    return mapping.get(intent)
