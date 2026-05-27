"""hwido_master_directive.py — 마스터 자율학습·부재 지시 (PC 명령 아님)."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Optional

# 「켜놓고」의 「켜」가 PC 실행으로 오인되지 않도록 별도 분류
AUTONOMY_LEARNING_DIRECTIVE_RE = re.compile(
    r"(계속\s*학습|학습하도록|자율\s*학습|"
    r"멈추지\s*말고?\s*학습|멈추지\s*말|"
    r"화면보호|스크린\s*세이버|screensaver|"
    r"켜\s*놓고\s*갈|놓고\s*갈\s*예정|자리\s*비울|"
    r"알았지\??|알겠지\??|알겠어\??)",
    re.I,
)

# PDF·코드·파일 등 구체 작업 지시는 natural_intent 가 처리
_WORK_ORDER_OTHER_RE = re.compile(
    r"(pdf|PDF|코드|파일|정리|삭제|수정|고쳐|번역|인제스트|자가\s*코딩)",
    re.I,
)


def is_autonomy_learning_directive(text: str) -> bool:
    t = (text or "").strip()
    if not t or len(t) < 6:
        return False
    if _WORK_ORDER_OTHER_RE.search(t):
        return False
    if not re.search(
        r"(학습|화면보호|screensaver|알았|알겠|멈추지|자율)",
        t,
        re.I,
    ):
        return False
    return bool(AUTONOMY_LEARNING_DIRECTIVE_RE.search(t))


def register_master_away_learning(memory_manager: Any) -> None:
    """마스터 부재·화면보호 중에도 자율 학습 심박 유지."""
    try:
        memory_manager.set_system_kv("master_away_learning", "1")
        memory_manager.set_system_kv(
            "master_away_learning_ts",
            datetime.now(timezone.utc).isoformat(),
        )
    except Exception:
        pass


def master_away_learning_active(memory_manager: Any) -> bool:
    try:
        return (memory_manager.get_system_kv("master_away_learning", "") or "") == "1"
    except Exception:
        return False


def autonomy_directive_reply() -> str:
    return (
        "마스터, 알겠습니다. 화면보호·부재 중에도 휘도의 뇌격(학습→사고→추론→판단→행동→"
        "자아→변화→진화→적용→재구축)이 멈추지 않고 돌아갑니다. "
        "뉴스·PDF·다언어 자기화·자율 웹 학습을 이어가며, 돌아오시면 HUD 타임라인에 "
        "무엇을 습득했는지 정리해 드릴게요."
    )
