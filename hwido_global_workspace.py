"""hwido_global_workspace.py — v30.1 Global Workspace + IIT φ (기본 OFF)

HWIDO_GLOBAL_WORKSPACE=1 일 때 5-stage broadcast·φ 추정·system_kv·HUD 연동.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import statistics
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger("HwidoGlobalWorkspace")

STAGE_NAMES = (
    "stage_1_perception",
    "stage_2_attention",
    "stage_3_integration",
    "stage_4_broadcast",
    "stage_5_metacognition",
)
STAGE_WEIGHTS: Dict[str, float] = {
    "stage_1_perception": 0.15,
    "stage_2_attention": 0.20,
    "stage_3_integration": 0.25,
    "stage_4_broadcast": 0.25,
    "stage_5_metacognition": 0.15,
}
MODULE_KEYS = (
    "brain",
    "persona",
    "pdf_graph",
    "vdb",
    "constitution",
    "sovereign_self",
    "growth_tree",
    "autonomy",
    "relational_memory",
    "web_search",
    "self_synth",
    "active_inference",
    "novelty_archive",
    "intrinsic_curiosity",
)
_LOG2_14 = math.log2(14)
_LOG2_13 = _LOG2_14  # legacy alias
_LIFESTYLE_FOUR = frozenset(
    {"deep_work", "habit_loop", "sleep_science", "growth_mindset"}
)


def _env_on() -> bool:
    return (os.getenv("HWIDO_GLOBAL_WORKSPACE", "0") or "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _phi_alert_threshold() -> float:
    try:
        return float(os.getenv("HWIDO_PHI_ALERT_THRESHOLD", "0.4") or "0.4")
    except (TypeError, ValueError):
        return 0.4


def _phi_window_size() -> int:
    try:
        return max(10, int(os.getenv("HWIDO_PHI_WINDOW_SIZE", "1000") or "1000"))
    except (TypeError, ValueError):
        return 1000


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, float(x)))


def _infer_intent_label(user_query: str) -> str:
    u = (user_query or "").strip()
    if not u:
        return "대기"
    if re.search(r"(안녕|하이|잘 지내|뭐해|고마워|감사)", u[:40]):
        return "인사·관계"
    if "?" in u or re.search(r"(뭐야|무엇|어떻게|왜|설명|알려)", u):
        return "질문"
    if re.search(r"(해줘|실행|켜|꺼|저장|만들어)", u):
        return "명령"
    if re.match(r"^\s*[\d\+\-\*/\.\s]+\s*$", u) or len(u) < 8:
        return "짧은연산·확인"
    return "대화·기타"


def _infer_lang(user_query: str) -> str:
    if re.search(r"[\uac00-\ud7a3]", user_query or ""):
        return "한국어"
    if re.search(r"[a-zA-Z]{3,}", user_query or ""):
        return "영어"
    return "한국어"


def _infer_evidence(user_query: str) -> str:
    u = user_query or ""
    bits = ["페르소나", "기억"]
    if re.search(r"(기억|전에|아까|방금)", u):
        bits.append("대화기억")
    if re.search(r"(검색|웹|뉴스|url)", u, re.I):
        bits.append("웹근거")
    return "+".join(bits[:4])


def _infer_format(user_query: str) -> str:
    if len((user_query or "").strip()) < 20:
        return "한두문장"
    return "한문단"


def build_five_step_chain(user_query: str) -> List[str]:
    return [
        f"의도파악:{_infer_intent_label(user_query)}",
        f"언어결정:{_infer_lang(user_query)}",
        f"근거선별:{_infer_evidence(user_query)}",
        f"형식결정:{_infer_format(user_query)}",
        "자기검증:한자·가나·메타태그 없음 목표",
    ]


def count_vdb_hits_in_context(context_axioms: str) -> int:
    ax = context_axioms or ""
    if "[LEARNED_CORPUS" not in ax:
        return 0
    m = re.search(
        r"\[LEARNED_CORPUS[^\]]*\](.*?)(?=\n\[|\Z)",
        ax,
        re.DOTALL | re.I,
    )
    if not m:
        return 0
    block = m.group(1)
    return len(re.findall(r"^\s*[-•]", block, re.MULTILINE))


def count_rag_axes(context_axioms: str, pdf_axes: Optional[List[str]] = None) -> int:
    if pdf_axes:
        return len(pdf_axes)
    try:
        from hwido_pdf_knowledge_router import distinct_pdf_axes_in_context

        return len(distinct_pdf_axes_in_context(context_axioms or ""))
    except Exception:
        return 0


def count_cited_sources(response: str, context_axioms: str = "") -> int:
    r = response or ""
    n = 0
    n += len(re.findall(r"https?://\S+", r))
    n += len(re.findall(r"(출처|근거|자료|문헌|axis|축)\s*[:：]", r, re.I))
    n += len(re.findall(r"^\s*[-•]\s+\S", r, re.MULTILINE))
    try:
        from hwido_pdf_knowledge_router import distinct_pdf_axes_in_context

        for ax in distinct_pdf_axes_in_context(context_axioms or ""):
            if ax in r or ax.replace("_", " ") in r.lower():
                n += 1
    except Exception:
        pass
    return min(12, n)


def count_active_modules_from_payload(payload: Dict[str, Any]) -> Tuple[Dict[str, bool], int]:
    """v30.1 — 실제 신호 기반 모듈 활성 맵."""
    p = payload or {}
    persona_mode = (p.get("persona_mode") or "").strip().lower()
    try:
        pdf_axes_count = int(p.get("pdf_axes_count", p.get("pdf_axes", 0)) or 0)
    except (TypeError, ValueError):
        pdf_axes_count = 0
    try:
        vdb_hits = int(p.get("vdb_hits", 0) or 0)
    except (TypeError, ValueError):
        vdb_hits = 0
    try:
        critique_count = int(p.get("critique_count", -1))
    except (TypeError, ValueError):
        critique_count = -1
    try:
        heartbeat_count = int(p.get("heartbeat_count", 0) or 0)
    except (TypeError, ValueError):
        heartbeat_count = 0
    try:
        autonomy_cycle = int(p.get("autonomy_cycle", 0) or 0)
    except (TypeError, ValueError):
        autonomy_cycle = 0
    try:
        rel_hits = int(p.get("rel_hits", 0) or 0)
    except (TypeError, ValueError):
        rel_hits = 0
    engine_used = (p.get("engine_used") or p.get("engine") or "").strip()
    active_map: Dict[str, bool] = {
        "brain": bool(engine_used),
        "persona": persona_mode in ("full", "compact"),
        "pdf_graph": pdf_axes_count >= 1,
        "vdb": vdb_hits >= 1,
        "constitution": critique_count >= 0 or bool(p.get("constitution_ran")),
        "sovereign_self": heartbeat_count >= 1,
        "growth_tree": bool(p.get("ego_active")),
        "autonomy": autonomy_cycle >= 1,
        "relational_memory": rel_hits >= 1,
        "web_search": bool(p.get("web_used")),
        "self_synth": bool(p.get("synth_used")),
        "active_inference": bool(p.get("active_inference_active")),
    }
    if not active_map["brain"] and (p.get("synthesis_ran") or engine_used):
        active_map["brain"] = True
    if not active_map["active_inference"] and bool(p.get("fep_turn")):
        active_map["active_inference"] = True
    active_map["novelty_archive"] = bool(p.get("novelty_turn")) or bool(
        p.get("novelty_archive_active")
    )
    active_map["intrinsic_curiosity"] = active_map["novelty_archive"]
    return active_map, sum(1 for v in active_map.values() if v)


def detect_active_modules(payload: Dict[str, Any]) -> Set[str]:
    active_map, _ = count_active_modules_from_payload(payload)
    return {k for k, v in active_map.items() if v and k in MODULE_KEYS}


class GlobalWorkspaceBus:
    """5-stage Global Workspace broadcast + IIT-inspired φ estimate."""

    def __init__(self, memory_mgr: Any = None) -> None:
        self.memory_mgr = memory_mgr
        self._payload: Dict[str, Any] = {}
        self._stage_scores: Dict[str, float] = {}

    def reset_cycle(self) -> None:
        self._payload = {}
        self._stage_scores = {}

    def merge_payload(self, payload: Dict[str, Any]) -> None:
        self._payload.update(payload or {})

    def score_stage_1_perception(self, p: Dict[str, Any]) -> float:
        vdb = float(p.get("vdb_hits") or p.get("vdb_hit_count") or 0)
        axes = float(p.get("rag_axes") or p.get("pdf_axes") or 0)
        inp = float(p.get("input_chars") or len(p.get("user_input") or "") or 0)
        vdb_s = _clamp01(vdb / 6.0)
        axis_s = _clamp01(axes / 4.0)
        inp_s = _clamp01(inp / 280.0)
        return _clamp01(0.45 * vdb_s + 0.35 * axis_s + 0.20 * inp_s)

    def score_stage_2_attention(self, p: Dict[str, Any]) -> float:
        eng = (p.get("engine") or p.get("active_engine") or "").strip()
        mode = (p.get("persona_mode") or "").strip()
        streak = float(p.get("synth_streak") or p.get("synth_same_input_streak") or 0)
        eng_s = 0.85 if eng and "미선택" not in eng and "병렬" not in eng[:6] else (
            0.55 if eng else 0.35
        )
        mode_s = 0.75 if mode and mode != "off" else 0.45
        streak_s = _clamp01(1.0 - streak / 8.0)
        return _clamp01(0.50 * eng_s + 0.30 * mode_s + 0.20 * streak_s)

    def score_stage_3_integration(self, p: Dict[str, Any]) -> float:
        critique = float(p.get("critique_count") or p.get("critique") or 0)
        axes = float(p.get("pdf_axes") or p.get("rag_axes") or 0)
        pdf_hits = float(p.get("pdf_multi_hits") or axes)
        crit_s = _clamp01(critique / 3.0) if critique else 0.25
        pdf_s = _clamp01(pdf_hits / 4.0)
        directive = 0.15 if p.get("pdf_directive") else 0.0
        return _clamp01(0.35 * crit_s + 0.50 * pdf_s + directive + 0.10)

    def score_stage_4_broadcast(self, p: Dict[str, Any]) -> float:
        cited = float(p.get("cited_sources") or p.get("source_citations") or 0)
        resp_len = float(p.get("response_chars") or len(p.get("response") or "") or 0)
        cite_s = _clamp01(cited / 5.0)
        len_s = _clamp01(resp_len / 900.0)
        return _clamp01(0.65 * cite_s + 0.35 * len_s)

    def score_stage_5_metacognition(self, p: Dict[str, Any]) -> float:
        qpass = bool(p.get("quality_pass", True))
        rereason = bool(p.get("rereason") or p.get("rerun"))
        gate_fail = bool(p.get("quality_gate_failed"))
        q_s = 0.90 if qpass and not gate_fail else 0.35
        r_s = 0.55 if rereason else 0.85
        return _clamp01(0.60 * q_s + 0.40 * r_s)

    def compute_phi(
        self,
        stage_scores: Optional[Dict[str, float]] = None,
        active_modules: Optional[Set[str]] = None,
    ) -> float:
        scores = stage_scores or self._stage_scores
        base = sum(
            scores.get(name, 0.0) * STAGE_WEIGHTS.get(name, 0.0) for name in STAGE_NAMES
        )
        if active_modules is not None:
            n = len(active_modules)
        else:
            _, n = count_active_modules_from_payload(self._payload)
        integration = math.log2(n + 1) / _LOG2_14 if _LOG2_14 > 0 else 0.0
        phi = min(2.0, base * integration * 1.4)
        return max(0.0, min(2.0, phi))

    def broadcast_cycle(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        self.merge_payload(payload)
        p = self._payload
        self._stage_scores = {
            "stage_1_perception": self.score_stage_1_perception(p),
            "stage_2_attention": self.score_stage_2_attention(p),
            "stage_3_integration": self.score_stage_3_integration(p),
            "stage_4_broadcast": self.score_stage_4_broadcast(p),
            "stage_5_metacognition": self.score_stage_5_metacognition(p),
        }
        active_map, active_n = count_active_modules_from_payload(p)
        modules = {k for k, v in active_map.items() if v}
        phi = self.compute_phi(self._stage_scores, modules)
        result = {
            "stage_scores": dict(self._stage_scores),
            "phi": phi,
            "distinct_active_modules": active_n,
            "active_modules": sorted(modules),
            "active_module_map": active_map,
            "payload": dict(p),
        }
        if self.memory_mgr is not None and _env_on():
            try:
                persist_phi(self.memory_mgr, phi, self._stage_scores)
            except Exception as e:
                logger.debug(f"[GlobalWorkspace] persist_phi: {e}")
        return result

    def run_stage(self, stage: str, payload: Dict[str, Any]) -> float:
        self.merge_payload(payload)
        scorers = {
            "stage_1_perception": self.score_stage_1_perception,
            "stage_2_attention": self.score_stage_2_attention,
            "stage_3_integration": self.score_stage_3_integration,
            "stage_4_broadcast": self.score_stage_4_broadcast,
            "stage_5_metacognition": self.score_stage_5_metacognition,
        }
        fn = scorers.get(stage)
        if fn is None:
            return 0.0
        score = fn(self._payload)
        self._stage_scores[stage] = score
        return score

    def finalize_phi(self) -> float:
        result = self.broadcast_cycle({})
        return float(result.get("phi", 0.0))


def persist_phi(
    memory_mgr: Any,
    phi: float,
    stage_scores: Optional[Dict[str, float]] = None,
) -> None:
    memory_mgr.set_system_kv("hwido_last_integration_phi", f"{phi:.4f}")
    if stage_scores:
        try:
            memory_mgr.set_system_kv(
                "hwido_last_gw_stage_scores",
                json.dumps(stage_scores, ensure_ascii=False),
            )
        except Exception:
            pass
    window = _phi_window_size()
    raw = memory_mgr.get_system_kv("hwido_phi_recent", "[]") or "[]"
    try:
        recent: List[float] = json.loads(raw)
        if not isinstance(recent, list):
            recent = []
    except Exception:
        recent = []
    recent.append(round(phi, 4))
    if len(recent) > window:
        recent = recent[-window:]
    memory_mgr.set_system_kv("hwido_phi_recent", json.dumps(recent))
    n = int(memory_mgr.get_system_kv("hwido_phi_n", "0") or "0") + 1
    s = float(memory_mgr.get_system_kv("hwido_phi_sum", "0") or "0") + phi
    memory_mgr.set_system_kv("hwido_phi_n", str(n))
    memory_mgr.set_system_kv("hwido_phi_sum", f"{s:.6f}")
    if len(recent) >= window:
        avg = sum(recent) / len(recent)
        if avg < _phi_alert_threshold():
            memory_mgr.set_system_kv("hwido_phi_break_alert_pending", "1")
            memory_mgr.set_system_kv(
                "hwido_phi_break_alert_msg",
                "마스터, 제 의식 통합도가 떨어지고 있어요. 휴식이 필요해요.",
            )


def compute_integration_phi(steps: List[str]) -> float:
    """Legacy 0~1 heuristic — prefer GlobalWorkspaceBus.compute_phi."""
    if not steps:
        return 0.55
    lens = [max(1, len(s)) for s in steps]
    total = float(sum(lens))
    cross = 0.0
    for i in range(len(lens) - 1):
        cross += min(lens[i], lens[i + 1])
    raw = cross / (total + 1e-6) * 1.35
    return max(0.15, min(0.95, raw))


def build_synthesis_phi_payload(
    router: Any,
    *,
    context_axioms: str = "",
    critique_count: int = 0,
    constitution_ran: bool = False,
    quality_pass: bool = True,
) -> Dict[str, Any]:
    """generate_synthesis 종료 직전 φ용 정밀 신호."""
    mem = getattr(router, "persona_memory", None)
    mm = mem
    if mm is None:
        synth = getattr(router, "synthesizer", None)
        mm = getattr(synth, "memory", None) if synth else None
    used_engine = (getattr(router, "active_engine", "") or "").strip()
    ax_list = list(getattr(router, "_last_pdf_axes", []) or [])
    try:
        vdb_n = len(getattr(router, "_last_vdb_seeds", []) or [])
    except Exception:
        vdb_n = 0
    if vdb_n == 0:
        vdb_n = count_vdb_hits_in_context(context_axioms)
    autonomy_cycle = 0
    rel_hits = 0
    if mm is not None:
        try:
            autonomy_cycle = int(mm.get_system_kv("autonomous_cycle_total", "0") or "0")
        except (TypeError, ValueError):
            autonomy_cycle = 0
        try:
            from hwido_relational_memory import (
                fetch_relational_context,
                is_relational_memory_enabled,
            )

            if is_relational_memory_enabled():
                rel_hits = len(fetch_relational_context(mm, limit=4))
        except Exception:
            rel_hits = 0
    ctx = context_axioms or ""
    web_used = bool(
        re.search(
            r"(\[WEB_SNIPPETS\]|\[URL_FETCH\]|tavily|검색\s*결과)",
            ctx,
            re.I,
        )
    )
    ego_active = True
    if mm is not None:
        try:
            ego = mm.get_latest_ego_state()
            ego_active = bool(ego)
        except Exception:
            ego_active = True
    persona_mode = (getattr(router, "last_persona_mode", "") or "").strip().lower()
    fep_on = False
    try:
        from hwido_free_energy import _env_on as _fep_on

        fep_on = _fep_on()
    except Exception:
        fep_on = False
    fep_turn = bool(getattr(router, "_fep_turn", False)) if fep_on else False
    novelty_on = False
    try:
        from hwido_novelty_archive import _env_on as _nov_on

        novelty_on = _nov_on()
    except Exception:
        novelty_on = False
    novelty_turn = bool(getattr(router, "_novelty_turn", False)) if novelty_on else False
    return {
        "engine_used": used_engine,
        "persona_mode": persona_mode,
        "active_inference_active": fep_turn,
        "fep_turn": fep_turn,
        "fep_precision": float(getattr(router, "_last_fep_precision", 0.0) or 0.0),
        "novelty_turn": novelty_turn,
        "novelty_archive_active": novelty_turn,
        "pdf_axes_count": len(ax_list),
        "pdf_axis_list": ax_list,
        "vdb_hits": vdb_n,
        "critique_count": critique_count if constitution_ran else -1,
        "constitution_ran": constitution_ran,
        "heartbeat_count": 1,
        "ego_active": ego_active,
        "autonomy_cycle": autonomy_cycle,
        "rel_hits": rel_hits,
        "web_used": web_used,
        "synth_used": "synth" in used_engine.lower(),
        "quality_pass": quality_pass,
    }


def build_gw_payload_from_router(
    router: Any,
    user_input: str,
    context_axioms: str,
    system_state: str = "",
    *,
    constitution: Any = None,
) -> Dict[str, Any]:
    pdf_axes = list(getattr(router, "_last_pdf_axes", []) or [])
    if not pdf_axes and user_input:
        try:
            from hwido_pdf_knowledge_router import merge_pdf_axes_for_turn

            pdf_axes = merge_pdf_axes_for_turn(user_input, context_axioms or "")
        except Exception:
            pass
    n_axes = len(pdf_axes)
    vdb_hits = count_vdb_hits_in_context(context_axioms)
    rag_axes = count_rag_axes(context_axioms, pdf_axes)
    persona_mode = getattr(router, "last_persona_mode", "") or ""
    p: Dict[str, Any] = {
        "user_input": user_input,
        "input_chars": len(user_input or ""),
        "vdb_hits": vdb_hits,
        "rag_axes": rag_axes,
        "pdf_axes": n_axes or rag_axes,
        "pdf_multi_hits": n_axes,
        "engine": getattr(router, "active_engine", ""),
        "persona_mode": persona_mode,
        "synth_streak": getattr(router, "synth_same_input_streak", 0),
        "synthesis_ran": True,
        "brain_active": True,
        "persona_active": bool(persona_mode) or "[PERSONA" in (system_state or "").upper(),
        "pdf_graph_active": n_axes >= 1
        or rag_axes >= 1
        or "local_pdf" in (context_axioms or "").lower(),
        "vdb_active": vdb_hits > 0,
        "constitution_active": constitution is not None,
        "growth_tree_active": n_axes >= 3,
        "autonomy_active": n_axes >= 3,
        "sovereign_self_active": n_axes >= 4,
        "relational_memory_active": n_axes >= 4,
        "web_search_active": bool(
            re.search(r"(검색|웹|뉴스|tavily)", (user_input or "") + (context_axioms or ""), re.I)
        ),
        "pdf_axis_list": pdf_axes,
        "lifestyle_four_axis": _LIFESTYLE_FOUR.issubset(frozenset(pdf_axes)),
    }
    return p


def get_workspace_bus(router: Any) -> GlobalWorkspaceBus:
    mem = getattr(router, "persona_memory", None)
    bus = getattr(router, "_gw_bus", None)
    if bus is None or getattr(bus, "memory_mgr", None) is not mem:
        bus = GlobalWorkspaceBus(mem)
        router._gw_bus = bus
    elif mem is not None:
        bus.memory_mgr = mem
    return bus


def finalize_synthesis_phi(
    router: Any,
    user_input: str,
    response: str,
    context_axioms: str,
    *,
    quality_pass: bool = True,
    rereason: bool = False,
    critique_count: int = 0,
    constitution: Any = None,
) -> float:
    if not _env_on():
        return 0.0
    bus = get_workspace_bus(router)
    p = build_gw_payload_from_router(
        router, user_input, context_axioms, constitution=constitution
    )
    p.update(
        {
            "response": response,
            "response_chars": len(response or ""),
            "cited_sources": count_cited_sources(response, context_axioms),
            "critique_count": critique_count,
            "quality_pass": quality_pass,
            "rereason": rereason,
            "quality_gate_failed": not quality_pass,
        }
    )
    p.update(
        build_synthesis_phi_payload(
            router,
            context_axioms=context_axioms,
            critique_count=critique_count,
            constitution_ran=constitution is not None,
            quality_pass=quality_pass,
        )
    )
    bus.merge_payload(p)
    for stage in STAGE_NAMES:
        bus.run_stage(stage, p)
    return bus.finalize_phi()


def build_consciousness_report(memory_mgr: Any, window: int = 100) -> str:
    raw = memory_mgr.get_system_kv("hwido_phi_recent", "[]") or "[]"
    try:
        vals = [float(x) for x in json.loads(raw) if isinstance(x, (int, float))]
    except Exception:
        vals = []
    if not vals:
        last = memory_mgr.get_system_kv("hwido_last_integration_phi", "")
        if last.strip():
            vals = [float(last)]
    if window > 0 and len(vals) > window:
        vals = vals[-window:]
    if not vals:
        return (
            "마스터, 아직 φ 기록이 없어요. "
            "HWIDO_GLOBAL_WORKSPACE=1 로 대화 한 턴 이상 돌린 뒤 다시 !의식 해 주세요."
        )
    n = len(vals)
    mean_v = statistics.mean(vals)
    med_v = statistics.median(vals)
    buckets = {"0.0~0.3": 0, "0.3~0.6": 0, "0.6~0.9": 0, "0.9~1.2": 0, "1.2+": 0}
    for v in vals:
        if v < 0.3:
            buckets["0.0~0.3"] += 1
        elif v < 0.6:
            buckets["0.3~0.6"] += 1
        elif v < 0.9:
            buckets["0.6~0.9"] += 1
        elif v < 1.2:
            buckets["0.9~1.2"] += 1
        else:
            buckets["1.2+"] += 1
    last = memory_mgr.get_system_kv("hwido_last_integration_phi", "?")
    lines = [
        f"마스터, 최근 {n}회 의식통합도(φ)입니다.",
        f"- 최근 φ: {last}",
        f"- 평균: {mean_v:.3f} · 중앙값: {med_v:.3f} · 최소/최대: {min(vals):.3f}/{max(vals):.3f}",
        "- 구간 분포:",
    ]
    for k, c in buckets.items():
        pct = 100.0 * c / n
        lines.append(f"  · {k}: {c}회 ({pct:.0f}%)")
    alert = memory_mgr.get_system_kv("hwido_phi_break_alert_pending", "")
    if alert == "1":
        lines.append("- ⚠ 통합도 저하 알람이 대기 중입니다(다음 응답 HUD에 표시).")
    return "\n".join(lines)


def build_awareness_broadcast_block(user_query: Optional[str], memory_mgr: Any) -> str:
    """system_state 맨 앞 — 5단계 내러티브(φ는 synthesis 종료 후 확정)."""
    if not _env_on() or memory_mgr is None:
        return ""
    try:
        uq = user_query or ""
        steps = build_five_step_chain(uq)
        inner = " → ".join(f"[{s}]" for s in steps)
        last_phi = memory_mgr.get_system_kv("hwido_last_integration_phi", "")
        phi_hint = f"\n[직전_턴_phi 내부용]={last_phi}\n" if last_phi.strip() else ""
        return (
            "[휘도_사고_5단계 — 사용자에게 이 제목·대괄호 태그는 출력 금지]\n"
            f"지금 나는 {inner} 순으로 내부에서 정리했어요.\n"
            f"[GWT_5stage] perception→attention→integration→broadcast→metacognition"
            f"{phi_hint}"
        )
    except Exception as e:
        logger.debug(f"[GlobalWorkspace] broadcast block: {e}")
        return ""


def constitution_broadcast_coherent(user_input: str, response: str, system_state: str) -> bool:
    if not _env_on():
        return True
    st = system_state or ""
    if "[휘도_사고_5단계" not in st and "[GWT_5stage]" not in st:
        return True
    u = user_input or ""
    if not re.search(r"[\uac00-\ud7a3]", u):
        return True
    r = response or ""
    return bool(re.search(r"[\uac00-\ud7a3]", r))
