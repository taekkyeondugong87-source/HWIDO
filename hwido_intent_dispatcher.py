"""휘도 의도 디스패처 — 메인 스레드 ≤5ms, DB·LLM 미사용."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

logger = logging.getLogger("HwidoIntentDispatcher")


@dataclass
class IntentClassification:
    intent: str
    confidence: float
    handler_name: str
    extracted_params: Dict[str, Any] = field(default_factory=dict)
    requires_totp: bool = False


class IntentDispatcher:
    PATTERNS = {
        "special": re.compile(r"^!\S+"),
        "pc_action": re.compile(
            r"(켜|열|띄워|실행|시작|보여|닫|꺼|띄워줘|켜줘|열어)"
            r"\s*(주|줄래|줘|봐|봐줘|봐줘요)?|"
            r"(크롬|chrome|네이버|naver|메모장|notepad|파일|폴더|스크린샷)",
            re.I,
        ),
        "self_modify": re.compile(
            r"(너|휘도|자신).*?(코드|수정|개선|고쳐|패치|업그레이드|진화|빠르|느려)|"
            r"(자기\s*수정|자가\s*코딩|진화\s*시켜|응답).*?(빠르|느려|줄여|늘려)",
            re.I,
        ),
        "query_status": re.compile(
            r"(어떻게|얼마나|뭐|무엇).*?(자랐|컸|배웠|학습|공부|기억|알|알고)|"
            r"(본성|뇌|신경|통찰|발견|φ|의식)",
            re.I,
        ),
        "dmn_query": re.compile(
            r"(방금|아까).*?(무슨|뭐).*?(생각|사고)|"
            r"(혼자|스스로).*?(생각|사고)",
            re.I,
        ),
        "imagine_request": re.compile(
            r"(상상|만약).*?(해줘|해봐|해볼)|"
            r"(창의|아이디어|가설).*?(만들|떠올려)",
            re.I,
        ),
        "episodic_recall": re.compile(
            r"(어제|아까|오늘|지난|예전).*?(뭐|무슨|어떤).*?(있|했|얘기)|"
            r"(기억|회상)(?!.*트리)",
            re.I,
        ),
        "emotion_trend": re.compile(
            r"(이번\s*주|최근|요즘).*?(감정|기분)|"
            r"감정.*?(어땠|어떻|어떤)",
            re.I,
        ),
        "relational": re.compile(
            r"(어제|아까|방금|그때|예전|이전).*?(얘기|말|기억|약속)",
            re.I,
        ),
        "learning": re.compile(
            r"(배워|학습|공부|익혀|중점|pdf|번역|정리).*?(해|해줘|하자|시작|다한)",
            re.I,
        ),
        "autonomy": re.compile(
            r"(계속|멈추지|화면보호|자리|부재).*?(학습|있어|놓고|있도록|갈게)",
            re.I,
        ),
        "quotient_query": re.compile(
            r"(지수|quotient|iq|eq|aq|cq|mq|fq|지능|역경|메타인지).{0,15}(보여|알려|상태|얼마|어때)?|"
            r"(내\s*)?(6\s*대\s*)?지수",
            re.I,
        ),
        "operational_status": re.compile(
            r"(임베딩|embedding|벡터\s*db|청크).{0,35}(다|전부|완료|했|한\s*거|됐|있어|몇)|"
            r"(전부|모두).{0,20}(임베딩|벡터|적재)",
            re.I,
        ),
    }

    SUB_INTENTS = {
        "query_status": {
            "learning_status": [
                r"(뭐|무엇).*?(배웠|학습)",
                r"(어떻게|얼마나).*?(자랐|컸)",
            ],
            "embedding_status": [
                r"(임베딩|벡터|청크).{0,30}(다|전부|완료|했|한\s*거)",
                r"(전부|모두).{0,16}(임베딩|적재)",
            ],
            "persona": [r"(본성|너는|네가|휘도).*?(누구|성격|존재)"],
            "brain": [r"(뇌|신경|두뇌).*?(구조|상태)"],
            "consciousness": [r"(의식|φ|phi)"],
            "discovery": [r"(발견|통찰)"],
        },
        "pc_action": {
            "launch_app": [r"(켜|열|띄워|실행)"],
            "browser_url": [r"(네이버|naver|http|사이트|크롬|chrome)"],
        },
        "self_modify": {
            "code_fix": [r"(코드|버그|오류).*?(고쳐|수정)"],
            "improve": [r"(빠르|느려|응답|타임아웃|주기)"],
        },
        "learning": {
            "focus": [r"(중점|집중).*?(학습|공부)"],
            "translate": [r"(번역|한국어).*?(가속|해)"],
            "pdf": [r"(pdf|피디에프).*?(학습|정리|읽)"],
        },
        "quotient_query": {
            "iq": [r"\biq\b|인지\s*지수|논리.*지능"],
            "eq": [r"\beq\b|감정\s*지수|공감"],
            "aq": [r"\baq\b|역경\s*지수|회복"],
            "cq": [r"\bcq\b|문화\s*지수|다문화"],
            "mq": [r"\bmq\b|메타\s*인지"],
            "fq": [r"\bfq\b|금융\s*지수|자원"],
        },
    }

    HIGH_RISK_KEYWORDS = (
        "삭제", "포맷", "전량매도", "전액출금", "송금",
        "계좌해지", "비밀번호", "format", "delete all",
    )

    def __init__(self, memory_mgr: Any = None) -> None:
        self.memory = memory_mgr

    def classify(self, text: str) -> IntentClassification:
        if not text or not text.strip():
            return IntentClassification("chat", 0.5, "_chat_handler", {}, False)
        t = text.strip()
        low = t.lower()
        requires_totp = any(k in low for k in self.HIGH_RISK_KEYWORDS)

        if self.PATTERNS["special"].match(t):
            return IntentClassification(
                "special", 1.0, "_special_command_handler", {"command": t}, requires_totp
            )
        if self.PATTERNS["self_modify"].search(t):
            return IntentClassification(
                "self_modify", 0.85, "_self_modify_handler", {"raw": t}, True
            )
        if self.PATTERNS["operational_status"].search(t):
            return IntentClassification(
                "operational_status",
                0.92,
                "_operational_status_handler",
                {"raw": t, "sub_intent": "embedding_status"},
                False,
            )
        if self.PATTERNS["quotient_query"].search(t):
            return IntentClassification(
                "quotient_query", 0.88, "_quotient_query_handler", {"raw": t}, False
            )
        if self.PATTERNS["pc_action"].search(t):
            return IntentClassification(
                "pc_action",
                0.8,
                "_pc_action_handler",
                {"raw": t, "targets": re.findall(r"[가-힣a-zA-Z]+", t)[:5]},
                requires_totp,
            )
        if self.PATTERNS["autonomy"].search(t):
            return IntentClassification("autonomy", 0.9, "_autonomy_handler", {"raw": t}, False)
        if self.PATTERNS["dmn_query"].search(t):
            return IntentClassification(
                "dmn_query", 0.88, "_dmn_query_handler", {"raw": t}, False
            )
        if self.PATTERNS["imagine_request"].search(t):
            return IntentClassification(
                "imagine_request", 0.85, "_imagine_handler", {"raw": t}, False
            )
        if self.PATTERNS["episodic_recall"].search(t):
            return IntentClassification(
                "episodic_recall", 0.82, "_episodic_recall_handler", {"raw": t}, False
            )
        if self.PATTERNS["emotion_trend"].search(t):
            return IntentClassification(
                "emotion_trend", 0.8, "_emotion_trend_handler", {"raw": t}, False
            )
        if self.PATTERNS["query_status"].search(t):
            return IntentClassification(
                "query_status", 0.75, "_status_handler", {"raw": t}, False
            )
        if self.PATTERNS["relational"].search(t):
            return IntentClassification(
                "relational", 0.7, "_relational_handler", {"raw": t}, False
            )
        if self.PATTERNS["learning"].search(t):
            return IntentClassification(
                "learning", 0.7, "_learning_handler", {"raw": t}, False
            )
        return IntentClassification("chat", 0.6, "_chat_handler", {"raw": t}, False)

    def classify_with_sub_intent(self, text: str) -> IntentClassification:
        base = self.classify(text)
        subs = self.SUB_INTENTS.get(base.intent)
        if not subs:
            return base
        for sub, patterns in subs.items():
            for pat in patterns:
                if re.search(pat, text, re.I):
                    base.extracted_params["sub_intent"] = sub
                    base.confidence = min(1.0, base.confidence + 0.1)
                    return base
        return base


_DISPATCHER: Optional[IntentDispatcher] = None


def get_dispatcher(memory_mgr: Any = None) -> IntentDispatcher:
    global _DISPATCHER
    if _DISPATCHER is None:
        _DISPATCHER = IntentDispatcher(memory_mgr)
    elif memory_mgr is not None:
        _DISPATCHER.memory = memory_mgr
    return _DISPATCHER
