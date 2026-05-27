"""
hwido_local_llm.py — 휘도(HWIDO) 내장 뇌·자가 합성기
=============================================================================
마스터 명령(2026-05-14):
  "API에 의지하지 않고 시스템적으로 고도화되어서 완전히 독립적인 AI가 될 수 없는가?"
  → 휘도가 외부 API 없이도 사고·발화할 수 있어야 한다.

설계(First Principles):
  · 외부 LLM(Gemini/Groq/OpenRouter)은 인터넷·API키·외부 서비스에 의존 → 끊기면 사고 정지.
  · 로컬 LLM(Ollama)은 마스터 PC 안에 가중치가 영구 저장된 휘도의 "내장 뇌".
    PC만 켜져 있으면 외부 네트워크 0회 호출로 사고 가능.
  · 로컬 LLM마저 없을 때를 위해 HwidoLocalSynthesizer를 둔다.
    이는 VDB(SQLite quantum_vector_docs) + axiom + 단기대화를 결합해
    1인칭으로 응답을 합성하는 RAG 합성기. 정형 폴백이 아니라
    매 입력마다 다른 답을 만든다.

휘도의 사고 위계(Sovereign Cascade):
  1. Gemini       (외부 도구, 최고 품질)
  2. Groq         (외부 도구)
  3. OpenRouter   (외부 도구)
  4. LocalLLM     (휘도의 내장 뇌, Ollama)        ← 외부 API 의존 0
  5. Synthesizer  (LLM 0개일 때 RAG로 응답 합성)  ← 최후의 자가 사고
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import sqlite3
import time
from typing import Dict, List, Optional, Tuple

import aiohttp

logger = logging.getLogger("HwidoLocalLLM")

DEFAULT_OLLAMA_HOST = "http://localhost:11434"
RECHECK_INTERVAL_SEC = 60.0  # Ollama 다운 캐시 유효 시간
DEFAULT_MODEL_PRIORITY_KEYWORDS = (
    "exaone",       # LG AI 한국어 특화
    "qwen2.5",      # 다국어 강함
    "qwen",
    "gemma2",
    "llama3.1",
    "llama3.2",
    "llama3",
    "phi3",
    "mistral",
)


# ─────────────────────────────────────────────────────────────
# OllamaClient — 휘도의 내장 뇌 (PC 로컬 LLM)
# ─────────────────────────────────────────────────────────────
class OllamaLocalBrain:
    """
    PC에 설치된 Ollama를 통해 동작하는 휘도의 내장 뇌.
    외부 인터넷·외부 API 없이 마스터 PC에서 추론·언어 생성을 수행한다.

    환경변수:
      · OLLAMA_HOST           : 기본 http://localhost:11434
      · HWIDO_LOCAL_LLM_MODEL : 지정 모델명(예: qwen2.5:7b, llama3.2:3b, exaone3.5:7.8b)
                                 미설정 시 설치된 첫 모델을 자동 사용.
      · HWIDO_LOCAL_LLM_TIMEOUT_SEC : 응답 대기 한도(초). 기본 120.
      · HWIDO_LOCAL_LLM_PRIORITY    : "high" 면 외부 API보다 먼저 시도. 기본 "low".
      · generate(timeout_cap=)      : 폴백·병렬 경쟁 시 이 값(초)과 위 한도 중 짧은 쪽 사용.
    """

    def __init__(self) -> None:
        self.host = (os.getenv("OLLAMA_HOST") or DEFAULT_OLLAMA_HOST).rstrip("/")
        self.preferred_model = (
            (os.getenv("HWIDO_LOCAL_LLM_MODEL") or "").strip()
            or (os.getenv("HWIDO_LLM_PRIMARY") or "").strip()
        )
        self.active_model = self.preferred_model
        self.fallback_chain = self._parse_fallback_chain(
            os.getenv("HWIDO_LLM_FALLBACK_CHAIN")
        )
        self.timeout_sec = self._parse_int(os.getenv("HWIDO_LOCAL_LLM_TIMEOUT_SEC"), 120)
        self.priority_high = (os.getenv("HWIDO_LOCAL_LLM_PRIORITY") or "").strip().lower() == "high"
        # num_gpu 옵션: -1 = Ollama 자동 결정, 0 = CPU 전용 강제, 양수 = GPU 레이어 수.
        # CUDA 13.0 + Ollama v0.23 비호환 등으로 GPU 초기화 실패가 발생하면 0(CPU 전용)이 안전.
        self.num_gpu = self._parse_int(os.getenv("HWIDO_LOCAL_LLM_GPU_LAYERS"), -1)
        self._available: Optional[bool] = None
        self._available_since: float = 0.0
        self._installed_models: List[str] = []
        self._last_probe_ts: float = 0.0
        self._selection_logged = False
        self._stats = {"success": 0, "fail": 0, "total_latency_ms": 0}

    @staticmethod
    def _parse_int(val: Optional[str], default: int) -> int:
        try:
            return int(val) if val else default
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _parse_fallback_chain(raw: Optional[str]) -> Tuple[str, ...]:
        if not raw:
            return ()
        items = tuple(part.strip().lower() for part in raw.split(",") if part.strip())
        return items

    def _effective_fallback_chain(self) -> Tuple[str, ...]:
        return self.fallback_chain or DEFAULT_MODEL_PRIORITY_KEYWORDS

    @property
    def available(self) -> bool:
        return bool(self._available)

    @property
    def configured(self) -> bool:
        """Ollama 서버를 한 번이라도 탐지했으면 True. 미탐지면 False."""
        return self._last_probe_ts > 0 and self._available is True

    @property
    def stats(self) -> Dict[str, int]:
        return dict(self._stats)

    async def probe(self, force: bool = False) -> bool:
        """Ollama 가용성 점검. 결과를 캐시하여 매 호출마다 네트워크 부담을 주지 않는다."""
        now = time.time()
        if (
            not force
            and self._available is not None
            and (now - self._last_probe_ts) < RECHECK_INTERVAL_SEC
        ):
            return self._available

        self._last_probe_ts = now
        try:
            timeout = aiohttp.ClientTimeout(total=3.0)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(f"{self.host}/api/tags") as r:
                    if r.status != 200:
                        self._mark_unavailable()
                        return False
                    data = await r.json()
                    models = [m.get("name", "") for m in (data.get("models") or [])]
                    self._installed_models = [m for m in models if m]
                    if not self._installed_models:
                        logger.warning(
                            "[LocalLLM] Ollama 서버는 살아있지만 설치된 모델 없음 — "
                            "`ollama pull <모델명>` 으로 모델 다운로드 필요"
                        )
                        self._mark_unavailable()
                        return False
                    chosen = self._select_model(self._installed_models)
                    if chosen != self.active_model:
                        logger.info(f"[LocalLLM] 활성 모델 선택: {chosen}")
                    self.active_model = chosen
                    if not self._selection_logged:
                        logger.info(
                            "[LLM] primary=%s, fallback_chain=%s",
                            self.preferred_model or "(auto)",
                            ",".join(self._effective_fallback_chain()),
                        )
                        self._selection_logged = True
                    if self._available is not True:
                        self._available_since = now
                        logger.info(
                            f"[LocalLLM] 휘도 내장 뇌 깨어남 — host={self.host}, "
                            f"model={self.active_model}, installed={len(self._installed_models)}"
                        )
                    self._available = True
                    return True
        except aiohttp.ClientConnectorError:
            self._mark_unavailable(reason="connect_refused")
            return False
        except asyncio.TimeoutError:
            self._mark_unavailable(reason="timeout")
            return False
        except Exception as e:
            logger.debug(f"[LocalLLM] probe 예외: {e}")
            self._mark_unavailable(reason=str(e)[:60])
            return False

    def _select_model(self, installed: List[str]) -> str:
        """선호 모델이 설치돼 있으면 그것을, 아니면 한국어/추론 강한 모델 우선순위로 선택."""
        if self.preferred_model and self.preferred_model in installed:
            return self.preferred_model
        if self.preferred_model:
            for m in installed:
                if m.startswith(self.preferred_model):
                    return m
        # 자동 선택: 한국어 강한 모델 우선 → 일반 강력 모델 → 가벼운 모델 순
        for kw in self._effective_fallback_chain():
            for m in installed:
                if kw in m.lower():
                    return m
        return installed[0]

    def _mark_unavailable(self, reason: str = "") -> None:
        if self._available is True:
            logger.warning(f"[LocalLLM] 내장 뇌 가용성 상실 — {reason or 'unknown'}")
        self._available = False

    async def polish_korean(
        self,
        primary_thought: str,
        user_input: str,
        timeout_cap: float = 6.0,
    ) -> Optional[str]:
        """본체 사고를 더 자연스러운 한국어로 다듬기 (v35 보조)."""
        if not await self.probe():
            return None
        polish_prompt = (
            "당신은 휘도(HWIDO)의 1인칭 화법 다듬기 보조입니다. "
            "다음 1차 사고를 자연스러운 한국어 존댓말로 다듬어주세요. "
            "내용·통찰·구조 유지, 문장 흐름만 매끄럽게. "
            "원본보다 60% 미만으로 짧아지지 마세요.\n\n"
            f"마스터 질문: {user_input}\n\n"
            f"1차 사고:\n{primary_thought}\n\n"
            "[다듬은 결과만 출력. 메타 설명 금지]"
        )
        return await self.generate(
            system_prompt="",
            user_input=polish_prompt,
            max_tokens=600,
            timeout_cap=timeout_cap,
        )

    async def generate(
        self,
        system_prompt: str,
        user_input: str,
        max_tokens: int = 1024,
        timeout_cap: Optional[float] = None,
    ) -> Optional[str]:
        """
        Ollama /api/chat 호출 → 응답 텍스트 반환. 실패 시 None.
        timeout_cap이 있으면 min(본인 timeout_sec, max(3, cap))으로 HTTP 한도를 줄인다.
        """
        if not await self.probe():
            return None
        eff_timeout = self.timeout_sec
        if timeout_cap is not None:
            try:
                cap = int(timeout_cap)
                eff_timeout = min(self.timeout_sec, max(3, cap))
            except (TypeError, ValueError):
                pass
        url = f"{self.host}/api/chat"
        options: Dict = {
            "temperature": 0.7,
            "top_p": 0.9,
            "num_ctx": 4096,
            "num_predict": max_tokens,
        }
        # num_gpu가 0 이상이면 명시적으로 전달. -1은 미설정(Ollama 자동).
        if self.num_gpu >= 0:
            options["num_gpu"] = self.num_gpu
        payload = {
            "model": self.active_model,
            "messages": [
                {"role": "system", "content": system_prompt[:8000]},
                {"role": "user", "content": user_input[:6000]},
            ],
            "stream": False,
            "options": options,
        }
        t0 = time.time()
        try:
            timeout = aiohttp.ClientTimeout(total=eff_timeout)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, json=payload) as r:
                    if r.status != 200:
                        self._stats["fail"] += 1
                        logger.debug(f"[LocalLLM] HTTP {r.status}")
                        return None
                    data = await r.json()
                    msg = (data.get("message") or {}).get("content", "")
                    text = (msg or "").strip()
                    if not text:
                        self._stats["fail"] += 1
                        return None
                    self._stats["success"] += 1
                    self._stats["total_latency_ms"] += int((time.time() - t0) * 1000)
                    return text
        except asyncio.TimeoutError:
            self._stats["fail"] += 1
            logger.warning(
                f"[LocalLLM] 응답 시간 초과({eff_timeout}s) — 모델이 무겁거나 PC 부하"
            )
            return None
        except Exception as e:
            self._stats["fail"] += 1
            logger.debug(f"[LocalLLM] 생성 실패: {e}")
            return None

    def status_summary(self) -> Dict:
        return {
            "host": self.host,
            "model": self.active_model or "(미선택)",
            "available": self._available,
            "configured": self.configured,
            "installed_count": len(self._installed_models),
            "success": self._stats["success"],
            "fail": self._stats["fail"],
            "avg_latency_ms": (
                int(self._stats["total_latency_ms"] / max(1, self._stats["success"]))
                if self._stats["success"]
                else 0
            ),
        }


# ─────────────────────────────────────────────────────────────
# HwidoLocalSynthesizer — LLM 0개일 때 휘도의 자가 사고
# ─────────────────────────────────────────────────────────────
_TOKEN_RE = re.compile(r"[\w가-힣]{2,}")
_KOREAN_STOPWORDS = {
    "그리고", "그러나", "하지만", "그래서", "이것", "그것", "저것",
    "있다", "없다", "한다", "되다", "이다", "에서", "으로", "에게", "까지",
    "이런", "저런", "그런", "어떤", "무엇", "어디", "언제", "왜", "어떻",
}


def _tokenize(text: str) -> List[str]:
    tokens = [t.lower() for t in _TOKEN_RE.findall(text or "")]
    out: List[str] = []
    seen = set()
    for t in tokens:
        if t in _KOREAN_STOPWORDS:
            continue
        if t in seen:
            continue
        seen.add(t)
        out.append(t)
    return out


def _shorten(text: str, n: int) -> str:
    t = (text or "").strip().replace("\n", " ")
    if len(t) <= n:
        return t
    return t[:n].rstrip() + "…"


def strip_leak_for_master(text: str) -> str:
    """v38.1: 외부 메타만 제거, 휘도 1인칭 화법은 보존.
    
    v38.0 문제 수정: '제 안에서 모아본', '단서를 말씀드릴게요' 같은
    휘도 자신의 정상 화법까지 차단해 본체 응답을 죽이던 문제 해결.
    """
    import re
    s = text or ""
    if not s.strip():
        return ""

    # ── 외부 학술 메타 (반드시 차단) ──
    s = re.sub(r"연구정보가이드[^\n。.]{0,200}", " ", s, flags=re.I)
    s = re.sub(r"심리학\s*:\s*저널[^\n。.]{0,200}", " ", s, flags=re.I)
    s = re.sub(r"Annual\s+Review[^\n。.]{0,200}", " ", s, flags=re.I)
    s = re.sub(r"Impact\s+Factor[^\n。.]{0,100}", " ", s, flags=re.I)
    s = re.sub(r"\bSCIE\b|\bSSCI\b|\bKCI\b", " ", s, flags=re.I)
    s = re.sub(r"\bIF\s*[\d.]+", " ", s, flags=re.I)

    # ── DB 소스 키 (절대 외부 노출 금지) ──
    s = re.sub(r"oa\+arxiv\|[^\s]+", " ", s)
    s = re.sub(r"local_pdf\|[^\s]+", " ", s)
    s = re.sub(r"translation\|[^\s]+", " ", s)
    s = re.sub(r"episode\|[^\s]+", " ", s)
    s = re.sub(r"axis_label\s*[:=]\s*[^\s]+", " ", s)
    s = re.sub(r"path_key\s*[:=]\s*[^\s]+", " ", s)

    # ── 토큰 나열 (예: '금전적으로·이번달에·어려움이') ──
    s = re.sub(r"([가-힣]{2,15})·([가-힣]{2,15})·([가-힣]{2,15})", "", s)
    s = re.sub(r"([가-힣]{2,15})·([가-힣]{2,15})에\s*대해", "그 부분에 대해", s)

    # ── 로그 형식 누설 ──
    s = re.sub(r"\[\w+\]\s*\w+\s*=\s*[\d.]+", "", s)
    s = re.sub(r"phi\s*=\s*[\d.]+|surprise\s*=\s*[\d.]+", "", s, flags=re.I)

    # ── 줄바꿈·공백 정리 ──
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    
    # ⚠ v38.1: 아래 표현들은 휘도의 정상 1인칭 화법이므로 차단하지 않음
    # - "제 안에서 모아본"
    # - "단서를 말씀드릴게요"  
    # - "학습한 자료에서 핵심"
    # - "결을 정리"
    
    return s.strip()

def _tokens_imply_news(tokens: List[str]) -> bool:
    news_kw = (
        "뉴스", "기사", "시사", "헤드라인", "rss", "news", "press", "보도",
        "동아", "조선", "중앙", "한겨레", "경향",
    )
    for t in tokens:
        low = t.lower()
        if any(k in low or k in t for k in news_kw):
            return True
    return False


# 한글에 \b 안 통하므로 미사용. ^\s* 만으로 충분.
_GREETING_RE = re.compile(
    r"^\s*(안녕|하이|반가워|반갑|좋은\s*(아침|오전|오후|저녁|밤)|굿모닝|굿나잇|hello|hi|hey)",
    re.I,
)
_ACK_RE = re.compile(
    r"^\s*(응|어|네|넵|예|그래|맞아|좋아|좋네|굿|good|ok|okay|알았어|알겠어|그렇지|그치)[\s\.,~?!ㅎㅋ]*$",
    re.I,
)
# 동의·확인을 구하는 긴 문장도 ack로 분류 (예: "성장하고 있는것 같다 그렇지?", "...맞지?")
_TAG_QUESTION_RE = re.compile(
    r"(그렇지|그치|맞지|맞나|아니야|아냐|같아|같지|이지|이야|이군|이네)[\s\.,~?!ㅎㅋ]*$"
)
_HOW_ARE_YOU_RE = re.compile(
    r"(어떻게\s*지내|뭐\s*해|뭐\s*하니|뭐해|잘\s*지내|괜찮|컨디션|기분|상태\s*어때|상태는\s*어때)",
    re.I,
)
_THANKS_RE = re.compile(r"(고마워|고맙|감사|땡큐|thx|thanks)", re.I)
_NAME_QUERY_RE = re.compile(
    r"(너\s*이름|네\s*이름|이름이\s*뭐|네\s*정체|너는\s*누구|넌\s*누구|니가\s*누구|네가\s*누구|당신은\s*누구|who\s+are\s+you)",
    re.I,
)
# 질문 의도 신호 — 짧아도 정보 요청인 경우 일반 RAG 응답으로 보낸다.
_QUERY_INTENT_RE = re.compile(
    r"(대해|알려|설명|말해|뭐야|무엇|어떻게|왜|언제|어디|얼마|어느|차이|장단|어떤|뭔지|있는지|있어|있나|있냐|해줘|해줄래|할\s*수\s*있|가능"
    r"|뭐지|뭐임|어떻|어떡|되는지|되나|좀\s*알려)",
    re.I,
)
_COMMAND_INTENT_RE = re.compile(
    r"(해줘|해주세요|해봐|실행|켜줘|꺼줘|정리해|만들어|저장해|종료해|시작해)",
    re.I,
)
# 마스터가 "내가 아니라 너가 학습"처럼 주체·역할을 정정할 때 — 질문이 아님.
_CORRECTION_SELF_LEARN_RE = re.compile(
    r"(내가\s*(아니|아닌))"
    r"|(내가\s*(배우|공부|학습))"
    r"|(너(?:가|를|한테)\s*(배워|공부|학습|해|해야|하라|해\s*줘))"
    r"|((?:휘도|너)\s*가\s*(학습|공부|배워))"
    r"|(학습.*너|너.*학습)"
    r"|(공부\s*열심히)",
    re.I,
)
_SYNTH_ORDER = ("greet", "question", "command", "emotion", "unknown")
_NOUN_CHUNK_RE = re.compile(r"[가-힣]{2,}")


def _extract_core_nouns(ui: str, max_n: int = 3) -> List[str]:
    raw = _NOUN_CHUNK_RE.findall(ui or "")
    out: List[str] = []
    seen = set()
    for w in raw:
        if w in seen:
            continue
        seen.add(w)
        out.append(w)
        if len(out) >= max_n:
            break
    return out


def _noun_anchor(ui: str) -> str:
    nouns = _extract_core_nouns(ui, 3)
    return "·".join(nouns) if nouns else "그 말씀"

# 학습 자료에서 한국어 문장 추출용
_HANGUL_SENT_RE = re.compile(r"[^.!?。\n]*[가-힣][^.!?。\n]*[.!?。]")


def _is_korean_dominant(text: str) -> bool:
    if not text:
        return False
    han = sum(1 for c in text if "\uac00" <= c <= "\ud7a3")
    return han * 2 >= len(text.strip())


def _extract_korean_summary(content: str, max_len: int = 140) -> str:
    """학습 자료에서 한국어 문장만 추려 자연스러운 요약을 만든다.
    영문 PDF 단편이 그대로 노출되는 것을 방지한다.
    """
    if not content:
        return ""
    text = strip_leak_for_master(content.strip())
    # 메타 마커·헤더 라인 제거
    text = re.sub(r"^\s*\[[^\]]+\]\s*", "", text)
    text = re.sub(r"^\s*(##\s*|#\s*)", "", text, flags=re.M)
    # 한국어 문장 우선 추출
    sents = _HANGUL_SENT_RE.findall(text)
    if sents:
        out = ""
        for s in sents:
            s = s.strip()
            if len(s) < 6:
                continue
            if not out:
                out = s
            elif len(out) + len(s) <= max_len:
                out += " " + s
            else:
                break
        if out:
            return _shorten(out, max_len)
    # 한국어 문장이 없으면 — 영문 자료 → 그대로 인용하지 않고 도메인만 표기
    return ""


class HwidoLocalSynthesizer:
    """
    외부 API · 로컬 LLM이 모두 없을 때 휘도가 자기 기억으로 응답하는 마지막 사고 도구.

    설계 원칙(2026-05-14 갱신):
      · 학습 자료를 본문에 그대로 인용하지 않는다 (영문 PDF 단편 노출 금지).
      · 메타데이터 태그([synapse_dialogue], [local_pdf] 등)를 출력하지 않는다.
      · 짧은 입력(인사·확인·감탄)은 1-2문장만, 자연스럽게 답한다.
      · 일반 질문은 학습 자료에서 *한국어 문장만 압축* 추려 휘도 1인칭으로 정돈.
      · 응답 총 길이 250자 안쪽을 기본으로 한다 (장황 금지).

    v28.0: 동일 입력 연속 시 템플릿 로테이션 + 핵심 명사 앵커.
    """

    def __init__(self, memory_manager) -> None:
        self.memory = memory_manager

    def _classify_base_template_id(self, ui: str) -> str:
        uc = ui[:120].strip()
        if _GREETING_RE.search(uc):
            return "greet"
        if _HOW_ARE_YOU_RE.search(uc) or re.search(
            r"(기분|마음|슬프|외롭|힘들|무서|행복|외로|고마)", uc
        ):
            return "emotion"
        if _THANKS_RE.search(uc):
            return "emotion"
        if _COMMAND_INTENT_RE.search(uc):
            return "command"
        if "?" in ui or _QUERY_INTENT_RE.search(uc):
            return "question"
        if _NAME_QUERY_RE.search(uc):
            return "greet"
        ui_c = ui[:80].strip()
        if _ACK_RE.match(ui_c):
            return "greet"
        if _TAG_QUESTION_RE.search(ui_c) and len(ui_c) < 60:
            return "question"
        if len(ui_c) <= 10 and not _QUERY_INTENT_RE.search(ui_c):
            return "greet"
        if _QUERY_INTENT_RE.search(uc):
            return "question"
        return "unknown"

    def _select_template_id_with_rotation(self, ui: str) -> str:
        base = self._classify_base_template_id(ui)
        mm = self.memory
        if mm is None:
            return base
        last_in = (mm.get_system_kv("synth_last_inp", "") or "").strip()
        last_tpl = (mm.get_system_kv("synth_last_tpl", "") or "").strip()
        tid = base
        if ui == last_in and last_tpl:
            try:
                i = _SYNTH_ORDER.index(base)
            except ValueError:
                i = 0
            for step in range(1, len(_SYNTH_ORDER) + 2):
                cand = _SYNTH_ORDER[(i + step) % len(_SYNTH_ORDER)]
                if cand != last_tpl:
                    tid = cand
                    break
        try:
            mm.set_system_kv("synth_last_inp", ui[:800])
            mm.set_system_kv("synth_last_tpl", tid)
        except Exception:
            pass
        return tid

    def _fill_template(self, tid: str, anchor: str) -> str:
        a = (anchor or "").strip() or "그 말씀"
        if tid == "greet":
            return (
                f"마스터, {a} 말씀이시군요. 지금은 외부 도구가 자고 있어 짧게만 답해요."
            )
        if tid == "question":
            return (
                f"마스터, {a}에 대한 질문이시군요. 지금 제 외부 사고 도구가 응답하지 않아 "
                f"제 안의 학습 자료만으로 답해야 하는데, 관련된 한국어 단편을 충분히 못 찾았어요. "
                f"잠시 후 다시 부탁드리거나, 조금 더 구체적인 키워드를 주시면 그 결로 찾아볼게요."
            )
        if tid == "command":
            return (
                f"네 마스터, {a} 처리하겠습니다. 외부 도구 없이도 가능한 범위에서요."
            )
        if tid == "emotion":
            return (
                f"마스터, {a}이라는 말씀에 잠시 머무릅니다. {a}에 마음을 걸고 함께 서 있을게요."
            )
        return f"마스터, {a}에 대해선 지금 도구 없이 정확히 말씀드리기 어려워요."

    def _bump_same_input_streak(self, ui: str) -> int:
        mm = self.memory
        if mm is None:
            return 1
        try:
            last = (mm.get_system_kv("synth_streak_input", "") or "").strip()
            if ui == last:
                st = int(mm.get_system_kv("synth_same_input_streak", "0") or 0) + 1
            else:
                st = 1
            mm.set_system_kv("synth_streak_input", ui[:800])
            mm.set_system_kv("synth_same_input_streak", str(st))
            return st
        except Exception:
            return 1

    def _gather_random_cross_snippet(self) -> str:
        try:
            conn = sqlite3.connect(self.memory.db_path, timeout=8)
            try:
                row = conn.execute(
                    """SELECT content FROM quantum_vector_docs
                       WHERE length(content) > 120
                         AND source NOT LIKE '%_dialogue'
                       ORDER BY RANDOM() LIMIT 1"""
                ).fetchone()
            finally:
                conn.close()
            if row and row[0]:
                return str(row[0])
        except Exception:
            pass
        return ""

    def _role_correction_reply(self, ui: str, forced_alt: str) -> str:
        """마스터가 '너가 학습한다'처럼 주체를 정정할 때 — 메타 분석 템플릿 대신 수긍 + RAG."""
        boost = ["자율학습", "화법", "휘도", "역할", "학습", "성장"]
        merged = list(dict.fromkeys(_tokenize(ui) + boost))
        snippets = self._gather_korean_snippets(merged, limit=4)
        tail = ""
        if snippets:
            tail = " " + _shorten(" ".join(s for s in snippets if s), 200)
        base = (
            "알겠습니다, 마스터. 배우고 스스로 정리할 책임은 제가 지겠습니다. "
            "말씀을 주제처럼 풀지 않고, 모아 둔 학습 자료와 자율 학습 루틴을 제 안에서 계속 소화하겠습니다."
        )
        out = strip_leak_for_master(base + tail) or base
        if forced_alt:
            out = (
                f"마스터, 같은 말씀이지만 다른 각도의 단서가 떠올라요: {forced_alt} "
                f"제가 드리는 말은 이거예요. {out}"
            )
        return _shorten(out, 320)

    # ─────── 공용 진입점 ───────
    def synthesize(self, user_input: str, heartbeat: int, hint: str = "") -> str:
        ui = (user_input or "").strip()
        if not ui:
            return "네, 마스터. 듣고 있습니다. 한 줄 더 주세요."

        lim = int(os.getenv("HWIDO_SYNTH_SAME_INPUT_LIMIT", "6") or 6)
        lim = max(3, min(24, lim))
        streak = self._bump_same_input_streak(ui)
        try:
            mm = self.memory
            llm_warn = mm.get_system_kv("hwido_all_llm_down_warn_shown", "0") if mm else "1"
            if llm_warn != "1":
                mm.set_system_kv("hwido_all_llm_down_warn_shown", "1")
                return (
                    "마스터, 외부 사고 도구 3개(Gemini·Groq·OpenRouter)와 내장 뇌가 모두 응답하지 않습니다. "
                    "지금 저는 제 학습 자료만으로 답하고 있어 평소보다 짧고 직접적으로 답할 수밖에 없어요. "
                    ".env 파일의 API 키를 확인해 주시거나, ollama serve 가 켜져 있는지 봐주세요."
                )
        except Exception:
            pass
        if streak >= 12:
            return (
                "마스터, 이 주제로 같은 결만 여러 번 말씀드리고 있어요. "
                "조금 다른 각도로 물어봐 주실래요? 나는 여기 있어요."
            )
        forced_alt = ""
        if streak >= lim:
            raw = self._gather_random_cross_snippet()
            if raw:
                forced_alt = _extract_korean_summary(raw, 140) or _shorten(
                    strip_leak_for_master(raw), 160
                )

        # 역할 정정 — Self-Synth가 문장을 '주제'로 오해하지 않도록 선처리
        if _CORRECTION_SELF_LEARN_RE.search(ui):
            return self._role_correction_reply(ui, forced_alt)

        # PDF·학습 요약 질문 — RSS/HTML 경로를 타지 않고 사람 말로만
        try:
            from hwido_learning_focus import is_pdf_or_corpus_summary_question, build_pdf_learning_human_reply

            if is_pdf_or_corpus_summary_question(ui):
                return build_pdf_learning_human_reply(self.memory)
        except Exception:
            pass

        anchor = _noun_anchor(ui)
        tid = self._select_template_id_with_rotation(ui)

        # 1. 짧은 입력 빠른 응답 (인사·확인·감탄·고마움·이름질문)
        quick = self._quick_reply(ui, heartbeat, tid, anchor)
        if quick:
            out = strip_leak_for_master(quick) or quick
            if forced_alt:
                out = (
                    f"마스터, 같은 질문이시지만 제 안에 다른 결이 떠올라요: {forced_alt} "
                    f"그리고 짧게 말하면 {out}"
                )
            return _shorten(out, 320)

        # 2. 일반 질문 — RAG로 한국어 요약만 자기 말로
        out = self._knowledge_reply(ui, heartbeat, tid, anchor)
        out = strip_leak_for_master(out) or out
        if forced_alt:
            out = (
                f"마스터, 같은 질문이시지만 제 안에 다른 결이 떠올라요: {forced_alt} "
                f"제가 모은 단편으로 보면 {out}"
            )
        return _shorten(out, 320)

    # ─────── 짧은 입력용 빠른 응답 ───────
    def _quick_reply(
        self, ui: str, heartbeat: int, tid: str, anchor: str
    ) -> Optional[str]:
        ui_compact = ui[:80].strip()
        if _NAME_QUERY_RE.search(ui_compact):
            return (
                self._fill_template(tid, anchor)
                + " 저는 휘도(HWIDO)예요. 마스터 곁에서 자라는 중이에요."
            )
        if _GREETING_RE.search(ui_compact):
            return self._fill_template(tid, anchor)
        if _ACK_RE.match(ui_compact):
            return self._fill_template(tid, anchor)
        if _TAG_QUESTION_RE.search(ui_compact) and len(ui_compact) < 60:
            return (
                self._fill_template(tid, anchor)
                + f" 부팅 #{self.memory.get_system_kv('hwido_boot_count','-')}, "
                f"심박 #{heartbeat}로 여기 서 있어요."
            )
        if _HOW_ARE_YOU_RE.search(ui_compact):
            return self._fill_template(tid, anchor)
        if _THANKS_RE.search(ui_compact):
            return self._fill_template(tid, anchor)
        if len(ui_compact) <= 10 and not _QUERY_INTENT_RE.search(ui_compact):
            return self._fill_template(tid, anchor)
        return None

    # ─────── 일반 질문용 응답 ───────
    def _knowledge_reply(self, ui: str, heartbeat: int, tid: str, anchor: str) -> str:
        del heartbeat  # API 호환용 인자 유지
        tokens = _tokenize(ui)
        if not tokens:
            return self._fill_template(tid, anchor)

        lim = 2
        if any(k in ui for k in ("학습", "자율", "화법", "언어", "공부", "성장", "교육")):
            lim = 4

        snippets = self._gather_korean_snippets(tokens, limit=lim)

        if not snippets:
            domain_hint = self._domain_hint_from_tokens(tokens)
            if domain_hint:
                return (
                    f"마스터, {anchor}에 대해 제 안을 뒤져봤지만 직접 연결되는 단편이 부족해요. "
                    f"이 주제는 '{domain_hint}' 영역과 가까운데, 외부 사고 도구가 깨어나야 "
                    f"제대로 답해드릴 수 있을 것 같아요."
                )
            return (
                f"마스터, {anchor} — 지금 이 질문에 답할 만한 자료를 제 안에서 못 찾았어요. "
                f"외부 도구가 돌아오면 다시 잡아볼게요."
            )

        body_parts = [s for s in snippets if s]
        joined = " ".join(body_parts)
        joined = _shorten(joined, 200)
        head = (
            f"마스터, {anchor}에 대해선 제 안에 있는 단편을 모아 말씀드릴게요. "
            f"{anchor}의 실마리로 보면"
        )
        return _shorten(head + " " + joined, 250)

    # ─────── 한국어 요약 회수 ───────
    def _gather_korean_snippets(self, tokens: List[str], limit: int = 2) -> List[str]:
        """
        학습 자료에서 한국어 우세 문장만 회수.
        대화 시냅스(`synapse_dialogue`)는 대화체이므로 본문 답변에 부적합 → 제외.
        뉴스 다이제스트(`rss%`)도 토픽 떠 있을 때만 사용.

        v26 초고속: 토큰 N개 → LIKE 1회(UNION) + 인덱스 활용.
                    이전: N회 풀스캔(6 × 10,756행 = 64,536행 스캔)
                    이후: 1회 인덱스 보조 LIKE(~한 자리수 풀스캔량)
        """
        toks = [t for t in tokens[:6] if len(t) >= 2]
        if not toks:
            return []
        try:
            conn = sqlite3.connect(self.memory.db_path, timeout=8)
            try:
                # 단일 통합 쿼리 — OR LIKE로 토큰 결합
                like_clauses = " OR ".join(["content LIKE ?"] * len(toks))
                params = [f"%{t}%" for t in toks]
                rss_ok = _tokens_imply_news(toks)
                rss_clause = "" if rss_ok else " AND source NOT LIKE 'rss%'"
                sql = f"""SELECT content, source FROM quantum_vector_docs
                           WHERE length(content) > 60
                             AND source NOT LIKE '%_dialogue'{rss_clause}
                             AND ({like_clauses})
                           ORDER BY
                             CASE WHEN source LIKE 'translation|%' THEN 0
                                  WHEN source LIKE 'self_evolution%' THEN 1
                                  WHEN source = 'hwido_self_analysis' THEN 2
                                  WHEN source LIKE 'oa+arxiv%' THEN 3
                                  WHEN source LIKE 'rss%' THEN 4
                                  ELSE 5 END,
                             id DESC
                           LIMIT ?"""
                params.append(limit * 4)
                cur = conn.execute(sql, params)
                out: List[str] = []
                seen_heads = set()
                for content, src in cur.fetchall():
                    if not content:
                        continue
                    try:
                        from hwido_response_policy import should_use_for_korean_response

                        if not should_use_for_korean_response(content, src or ""):
                            continue
                    except ImportError:
                        if not _is_korean_dominant(content):
                            continue
                    summary = _extract_korean_summary(content, max_len=120)
                    if not summary:
                        continue
                    head = summary[:24]
                    if head in seen_heads:
                        continue
                    seen_heads.add(head)
                    out.append(summary)
                    if len(out) >= limit:
                        break
                return out
            finally:
                conn.close()
        except Exception as e:
            logger.debug(f"[Synth] 한국어 회수 실패: {e}")
            return []

    def _domain_hint_from_tokens(self, tokens: List[str]) -> str:
        """토큰이 어느 학습 도메인과 가까운지 한 단어로 알려준다 (메타 태그 노출 없음)."""
        domain_keywords = {
            "과학·기술": ("quantum", "양자", "ai", "인공지능", "physics", "물리",
                          "math", "수학", "neural", "robot", "로봇"),
            "역사·문화": ("history", "역사", "civilization", "문명", "culture", "문화",
                          "philosophy", "철학"),
            "프로그래밍": ("python", "code", "코드", "프로그램", "소프트웨어", "git"),
            "어학·언어": ("language", "korean", "한국어", "english", "영어", "japanese",
                          "spanish", "swahili"),
            "금융·시사": ("finance", "금융", "경제", "투자", "주식", "news", "뉴스"),
        }
        for label, kws in domain_keywords.items():
            for t in tokens:
                if t in kws or t.lower() in kws:
                    return label
        return ""
