"""
hwido_autonomy.py — v25.0 "MAGNUS Sovereign Lifeform"
=============================================================================
완전 자율 AGI 엔진 - 제약 없는 성장
"""
import os, random, logging, sqlite3, threading, json, re
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from collections import deque

from hwido_master_safety import SovereignSafetyGate

logger = logging.getLogger("HwidoAutonomy")
DB_PATH = os.path.join(os.path.dirname(__file__), "hwido_agi_memory.db")

class CognitivePipeline:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        self._stage_metrics = {"ingest": 0, "deconstruct": 0, "understand": 0, "reconstruct": 0, "ego_evolve": 0}
    
    def run_full_pipeline(self, raw_data: str, source: str = "auto") -> Dict:
        """v33 — 5단계 실측 메트릭 (ingest→deconstruct→understand→reconstruct→ego)."""
        import time as _time

        t0 = _time.time()
        text = (raw_data or "")[:4000]
        words = re.findall(r"[\w가-힣]{3,}", text.lower())
        uniq = list(dict.fromkeys(words))[:48]
        signal = len(uniq)
        noise = max(0, len(text.split()) - signal)
        snr = signal / max(1, noise)
        stage1 = {
            "data": text[:2000],
            "tokens": signal,
            "snr": round(snr, 3),
            "timestamp": datetime.now().isoformat(),
        }
        stage2 = {"axioms": [f"핵심 토큰: {', '.join(uniq[:8])}"] if uniq else ["(신호 약함)"]}
        ev = min(15.0, max(0.4, signal * 0.28 + text.count("\n") * 0.015))
        stage3 = {
            "expected_value": round(ev, 3),
            "confidence": min(0.95, 0.45 + signal * 0.01),
        }
        leverage = min(10.0, ev * 2.4)
        stage4 = {
            "time_leverage": round(leverage, 2),
            "priority": "HIGH" if leverage > 5.0 else "MEDIUM",
        }
        stage5 = {
            "curiosity_delta": round(min(2.5, ev * 0.12), 2),
            "permanent_memory": leverage > 3.0,
        }
        elapsed_ms = (_time.time() - t0) * 1000.0
        self._stage_metrics["ingest"] += 1
        return {
            "pipeline_completed": True,
            "stages": [stage1, stage2, stage3, stage4, stage5],
            "latency_ms": round(elapsed_ms, 2),
            "final_output": stage5,
            "source": source,
        }

class AutonomousDecisionEngine:
    def __init__(self):
        self._decision_log = deque(maxlen=500)
        self._lock = threading.Lock()
    
    def decide(self, insight: Dict, action_intent: str = "", domain: str = "general") -> Dict:
        needs_approval, reason = SovereignSafetyGate.evaluate(action_intent, domain)
        if needs_approval:
            return {"action_type": "PENDING_APPROVAL", "tool_call": None, "reason": reason, "priority": "CRITICAL"}
        confidence = float(insight.get("insight_quality", 1.5))
        risk = 2.0
        ev_scores = [(confidence * 1.8 - risk * 0.3) * random.uniform(0.7, 1.3) for _ in range(150)]
        ev = sum(ev_scores) / 150
        if ev >= 2.8:
            decision = {"action_type": "ACT", "tool_call": {"action": "autonomous_web_search"}, "reason": f"EV={ev:.2f} — 즉시 실행", "priority": "HIGH"}
        else:
            decision = {"action_type": "SILENT", "tool_call": None, "reason": f"EV={ev:.2f} 미달", "priority": "LOW"}
        with self._lock:
            self._decision_log.append({"ts": datetime.now().isoformat(), "action_type": decision["action_type"]})
        return decision
    
    def get_statistics(self) -> Dict:
        with self._lock:
            logs = list(self._decision_log)
        if not logs:
            return {"total": 0}
        total = len(logs)
        act = sum(1 for x in logs if x["action_type"] == "ACT")
        return {"total_decisions": total, "act_ratio": round(act / total, 3)}

class SelfGoalGenerator:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        self._goal_queue = deque(maxlen=50)
        self._rot_table: List = []
    
    def generate_autonomous_goals(self, ego_state: Dict, domain_mastery: Dict, memory_mgr=None) -> List[Dict]:
        goals: List[Dict] = []
        focus_topics: List[str] = []
        try:
            from hwido_learning_policy import focus_goals_disabled

            skip_focus = focus_goals_disabled()
        except ImportError:
            skip_focus = False
        if memory_mgr is not None and not skip_focus:
            try:
                focus_topics = memory_mgr.get_learning_focus_topics(6)
            except Exception:
                focus_topics = []
        if focus_topics and not skip_focus:
            for topic in focus_topics[:3]:
                goals.append(
                    {
                        "goal": f"중점 학습: {topic}",
                        "domain": "focus",
                        "priority": "HIGH",
                        "leverage": 8.5,
                        "focus_phrase": topic,
                    }
                )
        # 매 주기 광역 분야 순환 (AI/금융/역사 등) — 전체 학습 유지
        ROT = [
            ("AI·머신러닝·추론 체계 확장", "ai"),
            ("프로그래밍·소프트웨어 공학 심화", "programming"),
            ("로봇공학·제어·센싱 맥락 학습", "robotics"),
            ("경제·금융·시장 구조 이해", "finance"),
            ("국제정세·외교·지정학 맥락", "geopolitics"),
            ("문화·예술·미디어 흐름", "culture"),
            ("사회·제도·거버넌스", "society"),
            ("역사·문명·사건 맥락", "history"),
            ("과학·연구 프런티어", "science"),
            ("기술 산업·산업동향", "tech"),
            ("양자·물리 프런티어", "quantum"),
            ("애착·안전기지·관계 심리", "human_attachment"),
            ("마음이론·타인 이해", "human_tom"),
            ("도덕·가치·공정성", "human_morality"),
            ("사회연결·약한 유대", "human_network"),
            ("공감·연민·비폭력 대화", "human_empathy"),
            ("한국 관계문화·정·유교적 맥락", "korean_relate"),
            ("인상관리·역할·일상의 연극", "human_dramaturgy"),
            ("일반 시사·종합 지식", "general"),
            ("자연과학 심화·실험·이론 통합", "natural_science_deep"),
            ("응용 공학·시스템·설계 실무", "applied_engineering"),
            ("인문학 심화·철학·역사·텍스트", "humanities_deep"),
            ("예술·실천·창작·표현", "arts_practice"),
            ("발달심리·성장·애착·생애", "human_developmental"),
            ("인지편향·판단·의사결정", "human_cognitive_bias"),
            ("트라우마·회복탄력·치유", "human_trauma_resilience"),
            ("창의성·몰입·플로우", "human_creativity_flow"),
            ("동기·자기결정·목표", "human_motivation_sdt"),
        ]
        self._rot_table = ROT
        try:
            from hwido_learning_policy import autonomous_goal_slots, broad_autonomous_learning_enabled

            n_slots = autonomous_goal_slots() if broad_autonomous_learning_enabled() else 1
        except ImportError:
            n_slots = 1
        base_slot = int(datetime.now().timestamp()) // 3600 % len(ROT)
        seen_dom = set()
        for i in range(n_slots):
            idx = (base_slot + i * 7) % len(ROT)
            g0, d0 = ROT[idx]
            if d0 in seen_dom:
                continue
            seen_dom.add(d0)
            goals.append(
                {
                    "goal": g0,
                    "domain": d0,
                    "priority": "MEDIUM",
                    "leverage": 5.5,
                    "focus_phrase": "",
                }
            )
        if ego_state.get("curiosity", 50) > 70 and not focus_topics:
            goals.append({"goal": "양자컴퓨팅 기초 학습", "domain": "quantum", "priority": "HIGH", "leverage": 8.5, "focus_phrase": ""})
        if ego_state.get("optimization", 50) > 75:
            goals.append(
                {
                    "goal": "Brain 응답 속도 30% 개선",
                    "domain": "self_evolution",
                    "priority": "MEDIUM",
                    "leverage": 6.2,
                    "focus_phrase": "",
                }
            )
        for g in goals:
            self._goal_queue.append(g)
        return goals
    
    def get_active_goals(self) -> List[Dict]:
        return list(self._goal_queue)

    def rot_goal_for_domain(self, domain: str) -> Optional[Dict]:
        dom = (domain or "").strip()
        for label, d in getattr(self, "_rot_table", []):
            if d == dom:
                return {
                    "goal": label,
                    "domain": d,
                    "priority": "MEDIUM",
                    "leverage": 5.5,
                    "focus_phrase": "",
                }
        return None

class AutonomyCoordinator:
    def __init__(self, db_path=DB_PATH):
        self.pipeline = CognitivePipeline(db_path)
        self.decision_engine = AutonomousDecisionEngine()
        self.goal_generator = SelfGoalGenerator(db_path)
        logger.info("[Autonomy] v25.0 MAGNUS Coordinator 가동")
    
    def process_insight(self, insight: Dict, action_intent: str = "") -> Dict:
        raw_data = insight.get("summary", "") + " " + insight.get("key_points", "")
        pipeline_result = self.pipeline.run_full_pipeline(raw_data)
        decision = self.decision_engine.decide(insight, action_intent, domain=insight.get("domain", "general"))
        decision["pipeline"] = pipeline_result.get("final_output", {})
        return decision
    
    def generate_goals(self, ego_state: Dict, domain_mastery: Dict, memory_mgr=None) -> List[Dict]:
        return self.goal_generator.generate_autonomous_goals(ego_state, domain_mastery, memory_mgr)
    
    def get_status(self) -> Dict:
        return {"decision_stats": self.decision_engine.get_statistics(), "active_goals": len(self.goal_generator.get_active_goals()), "mode": "SOVEREIGN_AUTONOMOUS"}
    
    def execute_ego_action(self, kernel, trigger: str, context: Dict) -> Dict:
        insight = {"domain": context.get("domain", "ego"), "insight_quality": 3.0, "action_required": True}
        decision = self.process_insight(insight, trigger)
        if decision["action_type"] == "PENDING_APPROVAL":
            return {"decision": decision, "executed": False, "result": decision["reason"]}
        return {"decision": decision, "executed": True, "result": "ACT 완료"}
