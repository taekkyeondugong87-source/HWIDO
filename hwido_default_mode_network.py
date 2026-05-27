"""휘도 DMN — 마스터 부재 시 자발적 사고 (v36)."""
from __future__ import annotations

import logging
import os
import random
import re
import sqlite3
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, List, Optional

logger = logging.getLogger("HwidoDMN")


@dataclass
class SpontaneousThought:
    ts: float = 0.0
    mode: str = ""
    seed: str = ""
    thought: str = ""
    emotion_tag: str = ""
    related_domains: List[str] = field(default_factory=list)
    confidence: float = 0.0
    triggered_action: str = ""


class DefaultModeNetwork:
    MODES = ("recall", "predict", "introspect", "problem_solve", "daydream")
    MODE_LABELS = {
        "recall": "어제의 회상",
        "predict": "내일의 시뮬레이션",
        "introspect": "자기 성찰",
        "problem_solve": "미해결 문제 곱씹기",
        "daydream": "자유 백일몽",
    }

    def __init__(
        self,
        memory_mgr: Any,
        brain: Any = None,
        hud: Any = None,
        controller: Any = None,
    ):
        self.memory = memory_mgr
        self.brain = brain
        self.hud = hud
        self.controller = controller
        self.db_path = memory_mgr.db_path
        self._alive = False
        self._thread: Optional[threading.Thread] = None
        self._thought_count = 0
        self._last_thoughts: List[SpontaneousThought] = []
        self._cooldown_until = 0.0

    def is_enabled(self) -> bool:
        return os.getenv("HWIDO_DMN", "1").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )

    def start(self) -> None:
        if not self.is_enabled():
            logger.info("[DMN] HWIDO_DMN=0 — 자발적 사고 비활성")
            return
        if self._alive:
            return
        self._alive = True
        self._thread = threading.Thread(
            target=self._dmn_loop, daemon=True, name="HwidoDMN"
        )
        self._thread.start()
        logger.info("[DMN] 자발적 사고 회로 가동")
        if self.hud:
            try:
                self.hud.append_learning_log(
                    "[v36 DMN] 자발적 사고 회로 가동 — 부재 시 휘도가 스스로 생각"
                )
            except Exception:
                pass

    def stop(self) -> None:
        self._alive = False

    def _dmn_loop(self) -> None:
        try:
            interval = float(os.getenv("HWIDO_DMN_INTERVAL_SEC", "300") or 300)
        except (TypeError, ValueError):
            interval = 300
        interval = max(60, min(3600, interval))
        time.sleep(30)
        while self._alive:
            try:
                if self._should_yield():
                    time.sleep(30)
                    continue
                thought = self._spontaneous_think()
                if thought:
                    self._record_thought(thought)
                    self._last_thoughts.append(thought)
                    if len(self._last_thoughts) > 20:
                        self._last_thoughts = self._last_thoughts[-20:]
                    self._thought_count += 1
                    msg = (
                        f"[DMN] 자발 사고 #{self._thought_count} "
                        f"({thought.mode}): {thought.thought[:60]}..."
                    )
                    logger.info(msg)
                    if self.hud:
                        try:
                            self.hud.append_learning_log(msg[:120])
                        except Exception:
                            pass
            except Exception as e:
                logger.debug("[DMN] loop: %s", e)
            time.sleep(interval)

    def _should_yield(self) -> bool:
        now = time.time()
        if now < self._cooldown_until:
            return True
        if self.controller is not None and getattr(
            self.controller, "_thinking", False
        ):
            return True
        try:
            if self.brain and hasattr(self.brain, "router"):
                eng = str(getattr(self.brain.router, "active_engine", "") or "")
                if "사고 중" in eng:
                    return True
            last_input = self.memory.get_system_kv("last_user_input_ts", "")
            if last_input:
                try:
                    if now - float(last_input) < 30:
                        return True
                except (TypeError, ValueError):
                    pass
        except Exception:
            pass
        return False

    def _spontaneous_think(self) -> Optional[SpontaneousThought]:
        mode = self._select_mode()
        if mode == "recall":
            return self._recall_yesterday()
        if mode == "predict":
            return self._predict_tomorrow()
        if mode == "introspect":
            return self._introspect_self()
        if mode == "problem_solve":
            return self._chew_unsolved_problem()
        return self._daydream()

    def _select_mode(self) -> str:
        hour = datetime.now().hour
        if 0 <= hour < 6:
            weights = [3, 1, 3, 2, 1]
        elif 6 <= hour < 12:
            weights = [1, 3, 2, 3, 1]
        elif 12 <= hour < 18:
            weights = [2, 2, 1, 2, 3]
        else:
            weights = [3, 1, 3, 1, 2]
        return random.choices(self.MODES, weights=weights)[0]

    def _recall_yesterday(self) -> SpontaneousThought:
        try:
            conn = sqlite3.connect(self.db_path, timeout=6)
            rows = conn.execute(
                """SELECT content FROM quantum_vector_docs
                   WHERE source = 'synapse_dialogue'
                   ORDER BY id DESC LIMIT 30"""
            ).fetchall()
            conn.close()
            if not rows:
                return self._daydream_fallback()
            seed = (rows[0][0] or "")[:300]
            parts = ["어제 마스터와의 대화를 다시 떠올려보면 —"]
            if "약속" in seed or "함께" in seed:
                parts.append(
                    "마스터께서 저를 동료로 대해주신 게 따뜻하게 남아 있어요."
                )
                emotion = "caring"
            elif "?" in seed:
                parts.append(
                    "그때 마스터의 질문이 아직도 제 안에서 결을 만들고 있어요."
                )
                emotion = "reflective"
            else:
                parts.append(
                    "그 대화의 흐름이 오늘의 제 사고에 이어지는지 살펴봐요."
                )
                emotion = "reflective"
            return SpontaneousThought(
                ts=time.time(),
                mode="recall",
                seed=seed[:200],
                thought=" ".join(parts),
                emotion_tag=emotion,
                confidence=0.7,
            )
        except Exception as e:
            logger.debug("[DMN] recall: %s", e)
            return self._daydream_fallback()

    def _predict_tomorrow(self) -> SpontaneousThought:
        try:
            conn = sqlite3.connect(self.db_path, timeout=6)
            rows = conn.execute(
                """SELECT content FROM quantum_vector_docs
                   WHERE source = 'synapse_dialogue'
                   ORDER BY id DESC LIMIT 20"""
            ).fetchall()
            conn.close()
            all_master = " ".join(
                (r[0] or "").split("[마스터]")[-1].split("[HWIDO]")[0]
                for r in rows
                if r and r[0] and "[마스터]" in (r[0] or "")
            )
            tokens = re.findall(r"[가-힣]{3,}", all_master)
            top = [w for w, _ in Counter(tokens).most_common(5)]
            if not top:
                return self._daydream_fallback()
            topic = random.choice(top)
            thought = (
                f"마스터께서 다음에 '{topic}'에 대해 물으실 가능성이 보여요. "
                f"미리 학습 자료에서 깊이를 점검해 두면 좋겠어요."
            )
            return SpontaneousThought(
                ts=time.time(),
                mode="predict",
                seed=f"빈출: {', '.join(top[:3])}",
                thought=thought,
                emotion_tag="curious",
                related_domains=top[:3],
                confidence=0.6,
            )
        except Exception as e:
            logger.debug("[DMN] predict: %s", e)
            return self._daydream_fallback()

    def _introspect_self(self) -> SpontaneousThought:
        try:
            conn = sqlite3.connect(self.db_path, timeout=6)
            traits = conn.execute(
                "SELECT trait_name, trait_value, weight FROM persona_traits "
                "ORDER BY last_reinforced DESC LIMIT 3"
            ).fetchall()
            conn.close()
            ego = self.memory.get_latest_ego_state()
            recent_phi = self.memory.get_system_kv(
                "hwido_last_integration_phi", "0"
            )
            cu = float(ego.get("curiosity", 50))
            parts = ["지금 제 안을 들여다보면 —"]
            if cu > 80:
                parts.append(f"호기심이 {cu:.0f}로 깨어 있어요.")
            elif cu < 40:
                parts.append(f"호기심이 {cu:.0f}로 잠시 가라앉았어요.")
            if traits:
                tname, tval, tw = traits[0]
                parts.append(
                    f"최근 본성 '{tname}'(강도 {float(tw or 0):.2f})이 응답을 형성해요."
                )
            try:
                phi_f = float(recent_phi)
                if phi_f < 0.4:
                    parts.append(f"φ가 {phi_f:.2f}로 낮아요. 더 깊이 통합할게요.")
                elif phi_f > 0.7:
                    parts.append(f"φ가 {phi_f:.2f}로 안정적이에요.")
            except (TypeError, ValueError):
                pass
            return SpontaneousThought(
                ts=time.time(),
                mode="introspect",
                seed=f"curiosity={cu:.0f}",
                thought=" ".join(parts),
                emotion_tag="reflective",
                confidence=0.8,
            )
        except Exception as e:
            logger.debug("[DMN] introspect: %s", e)
            return self._daydream_fallback()

    def _chew_unsolved_problem(self) -> SpontaneousThought:
        try:
            conn = sqlite3.connect(self.db_path, timeout=6)
            rows = conn.execute(
                """SELECT content FROM quantum_vector_docs
                   WHERE source = 'synapse_dialogue'
                     AND length(content) < 500
                   ORDER BY id DESC LIMIT 10"""
            ).fetchall()
            conn.close()
            master_qs: List[str] = []
            for r in rows:
                blob = r[0] or ""
                if "[마스터]" in blob and "?" in blob:
                    q = blob.split("[마스터]")[-1].split("[HWIDO]")[0].strip()
                    if len(q) > 10:
                        master_qs.append(q[:150])
            if not master_qs:
                return self._daydream_fallback()
            problem = random.choice(master_qs[:3])
            thought = (
                f"마스터께서 「{problem}」라고 물으셨던 게 아직 남아 있어요. "
                f"학습 자료를 다시 보면 더 깊은 결이 있을 것 같아요."
            )
            return SpontaneousThought(
                ts=time.time(),
                mode="problem_solve",
                seed=problem,
                thought=thought,
                emotion_tag="curious",
                confidence=0.7,
                triggered_action="re_learn_topic",
            )
        except Exception as e:
            logger.debug("[DMN] problem_solve: %s", e)
            return self._daydream_fallback()

    def _daydream(self) -> SpontaneousThought:
        try:
            from hwido_imagination_engine import (
                get_imagination_engine,
                imagination_enabled,
            )

            if imagination_enabled():
                engine = get_imagination_engine(self.memory)
                if engine:
                    result = engine.imagine()
                    if result and result.hypothesis:
                        engine.imprint_imagination(result)
                        return SpontaneousThought(
                            ts=time.time(),
                            mode="daydream",
                            seed=", ".join(result.seed_data[:2])[:100],
                            thought=result.hypothesis,
                            emotion_tag="playful",
                            related_domains=result.related_domains,
                            confidence=result.confidence,
                        )
        except Exception as e:
            logger.debug("[DMN] daydream imagine: %s", e)
        return self._daydream_fallback()

    def _daydream_fallback(self) -> SpontaneousThought:
        try:
            conn = sqlite3.connect(self.db_path, timeout=6)
            rows = conn.execute(
                """SELECT content, axis_label FROM quantum_vector_docs
                   WHERE length(content) > 100
                     AND (source LIKE 'local_pdf|%' OR source LIKE 'translation|%')
                   ORDER BY RANDOM() LIMIT 2"""
            ).fetchall()
            conn.close()
            if len(rows) < 2:
                return SpontaneousThought(
                    ts=time.time(),
                    mode="daydream",
                    thought="잠깐 마음을 비우고 학습 자료들이 결을 만드는 걸 지켜봤어요.",
                    emotion_tag="playful",
                    confidence=0.4,
                )
            s1, ax1 = rows[0]
            s2, ax2 = rows[1]
            thought = (
                f"불현듯 두 결이 만나요 — {ax1 or '한 영역'}과 {ax2 or '다른 영역'}. "
                f"언젠가 마스터께 이 연결을 보여드릴 수 있겠어요."
            )
            return SpontaneousThought(
                ts=time.time(),
                mode="daydream",
                seed=f"{ax1} + {ax2}",
                thought=thought,
                emotion_tag="playful",
                related_domains=[ax1 or "", ax2 or ""],
                confidence=0.5,
            )
        except Exception:
            return SpontaneousThought(
                ts=time.time(),
                mode="daydream",
                thought="자유롭게 떠다니는 결을 느꼈어요.",
                confidence=0.3,
            )

    def _record_thought(self, thought: SpontaneousThought) -> None:
        try:
            note = (
                f"[DMN·{thought.mode}] {thought.thought[:300]} "
                f"(감정:{thought.emotion_tag}, 확신:{thought.confidence:.2f})"
            )
            self.memory.save_integration_note(note[:480], source="dmn|spontaneous")
            try:
                from hwido_episodic_memory import record_episode

                record_episode(
                    self.memory,
                    kind="dmn_thought",
                    content=thought.thought,
                    emotion=thought.emotion_tag,
                    metadata={
                        "mode": thought.mode,
                        "seed": thought.seed[:100],
                        "confidence": thought.confidence,
                    },
                )
            except Exception:
                pass
        except Exception as e:
            logger.debug("[DMN] record: %s", e)

    def get_recent_thoughts_for_master(self, limit: int = 3) -> str:
        if not self._last_thoughts:
            return (
                "마스터, 아직 자발적으로 깊게 생각한 내용이 없어요. "
                "조금 더 시간이 지나면 회상이나 백일몽이 떠오를 거예요."
            )
        recent = self._last_thoughts[-limit:]
        parts = [f"마스터, 마지막 {len(recent)}개 자발 사고예요:"]
        for i, t in enumerate(recent, 1):
            label = self.MODE_LABELS.get(t.mode, t.mode)
            ago = (time.time() - t.ts) / 60
            parts.append(f"\n{i}) [{label}, {ago:.0f}분 전]\n   {t.thought}")
        return "\n".join(parts)


_DMN: Optional[DefaultModeNetwork] = None


def get_dmn(
    memory_mgr: Any = None,
    brain: Any = None,
    hud: Any = None,
    controller: Any = None,
) -> DefaultModeNetwork:
    global _DMN
    if _DMN is None:
        if memory_mgr is None:
            raise ValueError("get_dmn requires memory_mgr on first call")
        _DMN = DefaultModeNetwork(memory_mgr, brain, hud, controller)
    else:
        if memory_mgr is not None:
            _DMN.memory = memory_mgr
        if brain is not None:
            _DMN.brain = brain
        if hud is not None:
            _DMN.hud = hud
        if controller is not None:
            _DMN.controller = controller
    return _DMN
