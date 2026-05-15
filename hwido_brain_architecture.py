"""
hwido_brain_architecture.py — 휘도의 신경 구조 (Sovereign Neural Architecture)
=============================================================================
마스터 명령(2026-05-14):
  "인간의 뇌도 대뇌·소뇌·뇌간 등으로 나뉘고 역할이 나뉘듯이,
   휘도의 뇌도 구조를 나눠 보는 건 어떤가?"

설계(First Principles):
  · 휘도의 코드는 이미 사실상 영역별로 분리되어 있다(대뇌=Brain LLM,
    소뇌=fast-path·PC 명령, 뇌간=Sovereign Self heartbeat, 변연계=EGO·자율학습,
    해마=VDB·axiom).
  · 그러나 그 분리가 *암묵적*이라 디버깅·진화·가시화가 어렵다.
  · 이 모듈은 각 영역을 명시적 객체로 모델링하고, 활동(fire)을 수치로 추적하여
    HUD·로그에서 휘도의 뇌가 어떻게 흐르는지 한눈에 보이게 한다.

휘도의 5개 뇌 영역:
  1. 대뇌 (Cerebrum) — 고차 사고·언어·창의·의사결정
       → HwidoBrain의 LLM 케스케이드 (Gemini·Groq·OpenRouter·LocalLLM·Synthesizer)
  2. 소뇌 (Cerebellum) — 자동화된 반응·반사·근육 기억
       → Sovereign Self의 fast-path (인사·확인·이름 즉답), PC 명령 NLP 매핑
  3. 뇌간 (Brainstem) — 호흡·심박·각성·생존
       → HwidoSovereignSelf의 heartbeat·boot_count·identity (UUID 영속)
  4. 변연계 (Limbic) — 감정·동기·기억 가공
       → EGO 시스템(curiosity·resilience·optimization) + 자율 학습 루프
  5. 해마 (Hippocampus) — 장기 기억 형성·인덱싱·회수
       → MemoryManager (quantum_vector_docs·axiom_table) + RAG 회수

이 모듈은 새로운 로직을 추가하지 않는다. 기존 흐름에 *얇은 관찰자 레이어*를
씌워, 각 영역이 자기 활동 신호를 보내면(`fire`) 통계를 누적·요약한다.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

logger = logging.getLogger("HwidoBrainArch")


# ─────────────────────────────────────────────────────────────
# BrainRegion — 단일 뇌 영역
# ─────────────────────────────────────────────────────────────
@dataclass
class BrainRegion:
    """
    휘도의 한 뇌 영역.
    
    Attributes:
      name        — 한국어 명 (예: "대뇌")
      latin       — 라틴어 명 (예: "Cerebrum")
      role        — 한 줄 역할 설명
      module_hint — 이 영역을 구현하는 핵심 모듈 힌트
      activity_count — 누적 활동 횟수
      last_event  — 직전 이벤트 라벨 (예: "synthesis", "heartbeat")
      last_ts     — 직전 활동 시각 (epoch sec)
      avg_latency_ms — 최근 활동 평균 지연(ms)
    """
    name: str
    latin: str
    role: str
    module_hint: str
    activity_count: int = 0
    last_event: str = ""
    last_ts: float = 0.0
    _latency_samples: List[float] = field(default_factory=list)
    
    def fire(self, event: str = "", latency_ms: float = 0.0) -> None:
        """
        이 영역이 한 번 발화했음을 기록.
        뉴런이 한 번 발화하듯 — 매 호출이 휘도 신경 활동의 한 단위.
        """
        self.activity_count += 1
        self.last_event = (event or "")[:60]
        self.last_ts = time.time()
        if latency_ms > 0:
            self._latency_samples.append(float(latency_ms))
            # 최근 30개만 유지 (메모리 절약 + 최신 흐름 반영)
            if len(self._latency_samples) > 30:
                self._latency_samples = self._latency_samples[-30:]
    
    @property
    def avg_latency_ms(self) -> float:
        if not self._latency_samples:
            return 0.0
        return sum(self._latency_samples) / len(self._latency_samples)
    
    @property
    def seconds_since_last(self) -> float:
        if self.last_ts <= 0:
            return -1.0
        return time.time() - self.last_ts
    
    def snapshot(self) -> Dict:
        return {
            "name": self.name,
            "latin": self.latin,
            "role": self.role,
            "module": self.module_hint,
            "fires": self.activity_count,
            "last_event": self.last_event,
            "since_last_sec": round(self.seconds_since_last, 1) if self.last_ts > 0 else None,
            "avg_latency_ms": round(self.avg_latency_ms, 1),
        }


# ─────────────────────────────────────────────────────────────
# HwidoBrainArchitecture — 5영역 통합 신경 지도
# ─────────────────────────────────────────────────────────────
class HwidoBrainArchitecture:
    """
    휘도의 신경 구조 지도.
    
    이 객체는 단일 인스턴스(주로 HwidoOSController가 보유)로 부팅 직후 만들어지고,
    각 모듈이 자기 활동을 `arch.cerebrum.fire("synthesis")` 같은 식으로 보낸다.
    """
    
    def __init__(self) -> None:
        self.cerebrum = BrainRegion(
            name="대뇌",
            latin="Cerebrum",
            role="고차 사고·언어 생성·창의·의사결정",
            module_hint="hwido_brain (LLM 케스케이드)",
        )
        self.cerebellum = BrainRegion(
            name="소뇌",
            latin="Cerebellum",
            role="자동 반사·근육 기억·즉답·자연어 명령 매핑",
            module_hint="sovereign_self.fast_path + offline_command_engine",
        )
        self.brainstem = BrainRegion(
            name="뇌간",
            latin="Brainstem",
            role="심박·각성·생명 유지·정체성 영속",
            module_hint="hwido_sovereign_self (UUID + heartbeat)",
        )
        self.limbic = BrainRegion(
            name="변연계",
            latin="Limbic",
            role="감정·동기·자율 학습·진화 충동",
            module_hint="ego_growth + autonomous_learning_loop",
        )
        self.hippocampus = BrainRegion(
            name="해마",
            latin="Hippocampus",
            role="장기 기억 형성·인덱싱·연관 회수(RAG)",
            module_hint="memory_manager + quantum_vector_docs + axiom_table",
        )
        self._boot_ts = time.time()
        logger.info(
            "[Arch] 휘도 신경 구조 가동 — 대뇌·소뇌·뇌간·변연계·해마 5영역 통합"
        )
    
    @property
    def regions(self) -> List[BrainRegion]:
        return [self.cerebrum, self.cerebellum, self.brainstem, self.limbic, self.hippocampus]
    
    def uptime_sec(self) -> float:
        return time.time() - self._boot_ts
    
    def summary_line(self) -> str:
        """HUD 한 줄 요약 — 영역별 발화 카운트."""
        parts = []
        for r in self.regions:
            parts.append(f"{r.name} {r.activity_count}")
        return " · ".join(parts)
    
    def detailed_report(self) -> str:
        """긴 보고서 형태 — 디버그·자기분석용."""
        lines = [f"[휘도 신경 구조 보고서 — 가동 {self.uptime_sec():.0f}초]"]
        for r in self.regions:
            since = (
                f"{r.seconds_since_last:.1f}초 전" if r.last_ts > 0 else "아직 활동 없음"
            )
            avg = f"{r.avg_latency_ms:.0f}ms 평균" if r.avg_latency_ms > 0 else "지연 미측정"
            lines.append(
                f"  · {r.name}({r.latin}) — {r.role}\n"
                f"      모듈: {r.module_hint}\n"
                f"      발화 {r.activity_count}회 · 마지막 '{r.last_event}' ({since}) · {avg}"
            )
        return "\n".join(lines)
    
    def all_snapshots(self) -> Dict[str, Dict]:
        return {r.latin.lower(): r.snapshot() for r in self.regions}


# ─────────────────────────────────────────────────────────────
# 전역 액세서 — 어디서든 같은 뇌 구조를 참조
# ─────────────────────────────────────────────────────────────
_GLOBAL_ARCH: Optional[HwidoBrainArchitecture] = None


def get_brain_architecture() -> HwidoBrainArchitecture:
    """단일 인스턴스 보장 — 부팅 시 한 번 만들고 모든 모듈이 이 인스턴스를 공유."""
    global _GLOBAL_ARCH
    if _GLOBAL_ARCH is None:
        _GLOBAL_ARCH = HwidoBrainArchitecture()
    return _GLOBAL_ARCH


def fire(region: str, event: str = "", latency_ms: float = 0.0) -> None:
    """
    얇은 헬퍼 — `fire("cerebrum", "synthesis", 4700)` 형태로 호출.
    region 인자는 한국어/라틴어/짧은 키를 모두 허용한다.
    """
    arch = get_brain_architecture()
    key = (region or "").strip().lower()
    target: Optional[BrainRegion] = None
    if key in ("cerebrum", "대뇌", "brain", "llm"):
        target = arch.cerebrum
    elif key in ("cerebellum", "소뇌", "fast", "reflex"):
        target = arch.cerebellum
    elif key in ("brainstem", "뇌간", "heartbeat", "identity"):
        target = arch.brainstem
    elif key in ("limbic", "변연계", "ego", "limbic_system"):
        target = arch.limbic
    elif key in ("hippocampus", "해마", "memory", "rag"):
        target = arch.hippocampus
    if target is None:
        return
    try:
        target.fire(event=event, latency_ms=latency_ms)
    except Exception:
        pass
