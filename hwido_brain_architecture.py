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
from typing import Any, Dict, List, Optional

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
# NeuralSynapse — 영역 간 결합
# ─────────────────────────────────────────────────────────────
class NeuralSynapse:
    """한 영역 발화가 임계에 도달하면 다른 영역·system_kv에 효과."""

    SYNAPSE_RULES = [
        ("hippocampus", "cerebrum", 1, "boost_synthesis"),
        ("limbic", "hippocampus", 5, "trigger_learning"),
        ("brainstem", "cerebrum", 100, "self_reflection"),
        ("cerebellum", "limbic", 20, "reduce_curiosity"),
    ]

    def __init__(self, architecture: "HwidoBrainArchitecture") -> None:
        self.arch = architecture
        self._fire_thresholds: Dict[str, int] = {}
        self._effects_triggered: List[Dict[str, Any]] = []

    def _region(self, latin: str) -> Optional[BrainRegion]:
        key = (latin or "").strip().lower()
        return {
            "cerebrum": self.arch.cerebrum,
            "cerebellum": self.arch.cerebellum,
            "brainstem": self.arch.brainstem,
            "limbic": self.arch.limbic,
            "hippocampus": self.arch.hippocampus,
        }.get(key)

    def check_synapses(self, memory_mgr: Any = None) -> List[Dict[str, Any]]:
        triggered: List[Dict[str, Any]] = []
        for src, dst, threshold, effect in self.SYNAPSE_RULES:
            src_region = self._region(src)
            if src_region is None:
                continue
            key = f"{src}->{dst}:{effect}"
            last_count = self._fire_thresholds.get(key, 0)
            current = src_region.activity_count
            if current - last_count >= threshold:
                triggered.append(
                    {
                        "src": src,
                        "dst": dst,
                        "effect": effect,
                        "src_fires": current,
                    }
                )
                self._fire_thresholds[key] = current
                self._apply_effect(effect, memory_mgr)
        if triggered:
            self._effects_triggered.extend(triggered)
        return triggered

    def _apply_effect(self, effect: str, memory_mgr: Any) -> None:
        if memory_mgr is None:
            return
        try:
            if effect == "boost_synthesis":
                memory_mgr.set_system_kv("hwido_synapse_synthesis_boost", "1")
            elif effect == "trigger_learning":
                memory_mgr.set_system_kv("hwido_synapse_learning_pending", "1")
            elif effect == "self_reflection":
                memory_mgr.set_system_kv("hwido_synapse_reflection_pending", "1")
            elif effect == "reduce_curiosity":
                ego = memory_mgr.get_latest_ego_state()
                new_cu = max(20.0, float(ego.get("curiosity", 50)) - 0.5)
                memory_mgr.save_ego_state(
                    new_cu,
                    ego.get("resilience", 0),
                    ego.get("optimization", 0),
                )
        except Exception as e:
            logger.debug("[Synapse] 효과 적용 실패 %s: %s", effect, e)

    def get_report(self) -> str:
        recent = self._effects_triggered[-10:]
        if not recent:
            return "시냅스 결합 없음"
        lines = [f"최근 결합 {len(recent)}회:"]
        for t in recent[-5:]:
            lines.append(
                f"  · {t['src']}({t['src_fires']}회) → {t['dst']}: {t['effect']}"
            )
        return "\n".join(lines)


class NeuralDataFlow:
    """뇌 영역 간 실제 데이터 흐름 (v35)."""

    def __init__(self, memory_mgr: Any) -> None:
        self.memory = memory_mgr
        self._flow_log: List[Dict[str, Any]] = []

    def hippocampus_to_cerebrum(self, query: str, recalled_data: List[str]) -> Dict[str, Any]:
        flow = {
            "src": "hippocampus",
            "dst": "cerebrum",
            "data": {
                "query": (query or "")[:120],
                "recalled_count": len(recalled_data),
                "snippets": recalled_data[:3],
            },
            "ts": time.time(),
        }
        self._flow_log.append(flow)
        try:
            fire("hippocampus", "data_to_cerebrum")
            fire("cerebrum", "data_from_hippocampus")
        except Exception:
            pass
        return flow

    def limbic_to_hippocampus(self, curiosity_signal: float) -> Dict[str, Any]:
        if curiosity_signal > 0.7:
            try:
                self.memory.set_system_kv("limbic_to_hippocampus_pending", "1")
            except Exception:
                pass
            flow = {
                "src": "limbic",
                "dst": "hippocampus",
                "action": "trigger_autonomous_learning",
                "curiosity": curiosity_signal,
            }
            self._flow_log.append(flow)
            return flow
        return {}

    def cerebrum_to_limbic(self, response_quality: float) -> Dict[str, Any]:
        try:
            ego = self.memory.get_latest_ego_state()
            if response_quality > 0.8:
                new_re = min(100.0, float(ego.get("resilience", 0)) + 0.2)
                self.memory.save_ego_state(
                    ego.get("curiosity", 50),
                    new_re,
                    ego.get("optimization", 0),
                )
        except Exception:
            pass
        flow = {
            "src": "cerebrum",
            "dst": "limbic",
            "quality": response_quality,
        }
        self._flow_log.append(flow)
        return flow

    def get_flow_report(self, limit: int = 10) -> str:
        recent = self._flow_log[-limit:]
        if not recent:
            return "데이터 흐름 없음"
        lines = [f"최근 {len(recent)}회 흐름:"]
        for f in recent:
            action = f.get("action") or "data"
            lines.append(f"  · {f.get('src')} → {f.get('dst')}: {action}")
        return "\n".join(lines)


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
        self.synapse = NeuralSynapse(self)
        self.data_flow: Optional[NeuralDataFlow] = None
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

    def attach_memory(self, memory_mgr: Any) -> None:
        self.data_flow = NeuralDataFlow(memory_mgr)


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


def fire_and_check_synapses(
    region: str,
    event: str = "",
    latency_ms: float = 0.0,
    memory_mgr: Any = None,
) -> List[Dict[str, Any]]:
    """발화 후 시냅스 결합 점검."""
    fire(region, event, latency_ms)
    return get_brain_architecture().synapse.check_synapses(memory_mgr)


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
