"""v37 단일 마음 — 3 Layer 조율 (Reflex / Reasoning / Autonomy)."""
from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from typing import Any, Dict, Optional

logger = logging.getLogger("HwidoMind")


class MindController:
    def __init__(self, kernel: Any, brain: Any, hud: Any = None):
        self.kernel = kernel
        self.brain = brain
        self.hud = hud
        self.memory = kernel.memory_manager
        self._dmn = None
        self._imagination = None

    def get_dmn(self):
        if self._dmn is None:
            try:
                from hwido_default_mode_network import get_dmn

                self._dmn = get_dmn(self.memory, self.brain, self.hud)
            except ImportError:
                pass
        return self._dmn

    def get_imagination(self):
        if self._imagination is None:
            try:
                from hwido_imagination_engine import get_imagination_engine

                self._imagination = get_imagination_engine(self.memory)
            except ImportError:
                pass
        return self._imagination

    def classify_and_route(self, user_input: str) -> str:
        try:
            from hwido_context_filter import classify_input_layer

            return classify_input_layer(user_input)
        except Exception:
            return "reasoning"

    def imprint_episode(
        self,
        user_input: str,
        response: str,
        layer: str,
        emotion: str = "",
    ) -> None:
        try:
            from hwido_episodic_memory import record_episode

            record_episode(
                self.memory,
                kind="dialogue",
                content=f"[마스터] {user_input}\n[휘도] {response}",
                emotion=emotion,
                metadata={"layer": layer},
            )
        except Exception:
            pass

    def trigger_emotional_imprint(self, user_input: str, response: str) -> str:
        try:
            from hwido_emotional_resonance import (
                detect_emotion,
                imprint_emotional_moment,
            )

            emotion, conf = detect_emotion(user_input)
            if conf >= 0.5:
                imprint_emotional_moment(
                    self.memory, user_input, response, emotion, conf
                )
            return emotion
        except Exception:
            return ""

    def get_status_report(self) -> Dict:
        return {
            "dmn_enabled": self.get_dmn() is not None,
            "imagination_enabled": self.get_imagination() is not None,
            "memory_axiom_count": self._count_axioms(),
            "episode_count_today": self._count_today_episodes(),
        }

    def _count_axioms(self) -> int:
        try:
            conn = sqlite3.connect(self.memory.db_path, timeout=4)
            row = conn.execute(
                "SELECT COUNT(*) FROM quantum_vector_docs WHERE length(content) > 20"
            ).fetchone()
            conn.close()
            return int(row[0]) if row else 0
        except Exception:
            return 0

    def _count_today_episodes(self) -> int:
        try:
            today = datetime.now().strftime("%Y%m%d")
            conn = sqlite3.connect(self.memory.db_path, timeout=4)
            row = conn.execute(
                "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE ?",
                (f"episode|%|{today}",),
            ).fetchone()
            conn.close()
            return int(row[0]) if row else 0
        except Exception:
            return 0


_MIND: Optional[MindController] = None


def get_mind(
    kernel: Any = None, brain: Any = None, hud: Any = None
) -> Optional[MindController]:
    global _MIND
    if kernel is not None and brain is not None:
        _MIND = MindController(kernel, brain, hud)
    elif _MIND is not None:
        if hud is not None:
            _MIND.hud = hud
    return _MIND
