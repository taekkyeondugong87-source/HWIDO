"""hwido_natural_intent.py — v32.17 자연어 작업 지시 (! 없이).

마스터가 「pdf 학습 다한거 정리하자」「코드 수정해줘」처럼 말하면
기존 !명령과 동일한 작업으로 라우팅한다.
"""
from __future__ import annotations

import os
import re
from typing import Dict, List, Optional

# 우선순위: 구체적 작업 지시 → 일반 질의 (먼저 매칭되는 것이 승리)
INTENT_PRIORITY: List[str] = [
    "pdf_sweep",
    "pdf_ingest",
    "korean_accel",
    "korean_status",
    "insight_report",
    "translation",
    "code_edit",
    "file_edit",
    "autonomy_learning",
    "focus_learning",
    "consciousness",
    "consciousness_history",
    "nature",
    "growth",
    "task_resume",
    "learning_status",
    "self_capability",
    "mail_check",
    "calendar_today",
    "calendar_week",
    "briefing_now",
    "graph_viz",
    "curiosity",
    "diagnose",
    "db_status",
    "vector_prune",
    "totp_status",
    "active_inference",
]

NATURAL_INTENT_PATTERNS: Dict[str, List[str]] = {
    "pdf_sweep": [
        r"pdf.*(정리|삭제|비워|치워|지워|제거)",
        r"(로컬\s*)?pdf.*(다\s*한|끝난|완료|다\s*했|학습\s*끝)",
        r"(학습|배운|읽은).*(다\s*한|완료|끝난).*(pdf|PDF|정리|삭제)",
        r"학습\s*다\s*한\s*거\s*정리",
        r"pdf\s*폴더.*정리",
        r"완료.*pdf.*(삭제|정리)",
    ],
    "korean_accel": [
        r"한국어\s*가속",
        r"번역\s*100",
        r"일괄\s*번역",
        r"영문.*한국어.*(많이|일괄|가속)",
    ],
    "korean_status": [
        r"한국어\s*상태",
        r"번역\s*얼마",
        r"translation.*몇",
        r"한국어\s*비중",
    ],
    "insight_report": [
        r"!통찰",
        r"통찰\s*보여",
        r"최근\s*발견",
        r"휘도.*발견",
    ],
    "pdf_ingest": [
        r"pdf.*(학습|공부|읽어|인제스트|적재|넣어|흡수)",
        r"로컬\s*pdf.*(학습|스캔|인제스트)",
        r"pdf\s*폴더.*(학습|스캔)",
        r"pdf\s*학습\s*(해|하자|시작|돌려)",
    ],
    "translation": [
        r"번역\s*(해|하자|돌려|시작)",
        r"한국어\s*자기화",
        r"한국어로\s*번역",
        r"영문.*한국어",
    ],
    "code_edit": [
        r"코드\s*(수정|고쳐|바꿔|패치|손봐|개선)",
        r"프로그램\s*(수정|고쳐)",
        r"버그\s*(고쳐|수정|잡아)",
        r"자가\s*코딩",
        r"소스\s*(수정|고쳐)",
        r"hwido.*(수정|고쳐|패치)",
    ],
    "file_edit": [
        r"파일\s*(수정|고쳐|바꿔|편집|작성|써\s*줘|써줘)",
        r"스크립트\s*(수정|고쳐|작성)",
        r"모듈\s*(수정|고쳐|작성)",
        r"\.py\s*(수정|고쳐)",
    ],
    "autonomy_learning": [
        r"계속\s*학습",
        r"학습하도록",
        r"자율\s*학습",
        r"멈추지\s*말고\s*학습",
        r"화면보호.*학습",
        r"켜\s*놓고.*학습",
        r"알았지.*학습",
    ],
    "focus_learning": [
        r"중점\s*학습",
        r"이\s*주제.*집중.*학습",
        r"학습\s*중점",
    ],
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
        r"벡터\s*청소",
        r"임베딩\s*정리",
        r"벡터\s*정리",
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

# 작업 지시: 요청 동사 없이도 패턴 자체가 명령인 경우 허용
_ACTION_INTENTS = frozenset(
    {
        "pdf_sweep",
        "pdf_ingest",
        "korean_accel",
        "translation",
        "code_edit",
        "file_edit",
        "autonomy_learning",
        "focus_learning",
        "task_resume",
    }
)

_WORK_ORDER_RE = re.compile(
    r"(해\s*줘|해줘|하자|해\s*봐|해봐|해\s*주세요|해주세요|진행|실행|정리|삭제|수정|고쳐|"
    r"바꿔|작성|써\s*줘|써줘|돌려|시작|스캔|적용|반영)",
    re.I,
)

_INTENT_LABELS: Dict[str, str] = {
        "pdf_sweep": "PDF 학습완료 정리",
        "pdf_ingest": "로컬 PDF 학습",
        "korean_accel": "한국어 가속 번역",
        "korean_status": "한국어 자기화 현황",
        "insight_report": "휘도 통찰 목록",
        "translation": "한국어 번역·자기화",
    "code_edit": "코드 수정·자가코딩",
    "file_edit": "파일 수정·자가코딩",
    "autonomy_learning": "자율 학습 유지",
    "focus_learning": "중점 학습 설정",
    "consciousness": "의식 통합도",
    "consciousness_history": "의식 추이",
    "nature": "본성",
    "growth": "성장 트리",
    "task_resume": "작업 이어가기",
    "learning_status": "학습 현황",
    "self_capability": "역량·PC",
    "mail_check": "메일",
    "calendar_today": "오늘 일정",
    "calendar_week": "주간 일정",
    "briefing_now": "브리핑",
    "graph_viz": "지식 그래프",
    "curiosity": "호기심",
    "diagnose": "진단",
    "db_status": "DB 상태",
    "vector_prune": "벡터 정리",
    "totp_status": "OTP",
    "active_inference": "능동 추론",
}


def natural_intent_enabled() -> bool:
    v = (os.getenv("HWIDO_NATURAL_INTENT", "1") or "1").strip().lower()
    return v in ("1", "true", "yes", "on")


def natural_intent_label(intent: str) -> str:
    return _INTENT_LABELS.get(intent, intent)


def _looks_like_work_order(text: str) -> bool:
    return bool(_WORK_ORDER_RE.search(text or ""))


def detect_natural_intent(text: str) -> Optional[str]:
    t = (text or "").strip()
    if not t or t.startswith("!"):
        return None
    if not natural_intent_enabled():
        return None

    for intent in INTENT_PRIORITY:
        patterns = NATURAL_INTENT_PATTERNS.get(intent) or []
        for p in patterns:
            if not re.search(p, t, re.I):
                continue
            if intent in _ACTION_INTENTS and intent not in (
                "pdf_sweep",
                "autonomy_learning",
            ):
                if not _looks_like_work_order(t):
                    continue
            return intent
    return None


def natural_intent_to_command(intent: str) -> Optional[str]:
    """감지된 의도 → !명령 문자열. None 이면 main 에서 직접 처리."""
    mapping = {
        "pdf_sweep": "!pdf정리",
        "pdf_ingest": "!pdf학습",
        "korean_accel": "!한국어가속",
        "korean_status": "!한국어상태",
        "insight_report": "!통찰",
        "translation": "!번역",
        "code_edit": "!자가코딩",
        "file_edit": "!자가코딩",
        "focus_learning": "!중점학습",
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
        "autonomy_learning": None,
    }
    return mapping.get(intent)


def is_direct_natural_handler(intent: str) -> bool:
    """! 변환 없이 handle_user_input 에서 바로 실행할 의도."""
    return intent == "autonomy_learning"
