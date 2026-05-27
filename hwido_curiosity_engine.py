"""hwido_curiosity_engine.py — v33 진정한 자율 호기심 (능동 탐색·통찰)."""
from __future__ import annotations

import logging
import os
import re
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger("HwidoCuriosity")

_TOKEN_RE = re.compile(r"[\w가-힣]{3,}")


def curiosity_engine_enabled() -> bool:
    v = (os.getenv("HWIDO_CURIOSITY_ENGINE", "1") or "1").strip().lower()
    return v in ("1", "true", "yes", "on")


class CuriosityEngine:
    """학습 정체·교차 도메인·지식 프론티어 탐색."""

    def __init__(self, memory_manager: Any, brain_router: Any = None) -> None:
        self.memory = memory_manager
        self.brain_router = brain_router
        self.db_path = memory_manager.db_path

    def detect_knowledge_frontier(self, sample_limit: int = 800) -> List[Dict[str, Any]]:
        """자주 등장하지만 깊이 부족한 키워드 후보."""
        try:
            conn = sqlite3.connect(self.db_path, timeout=12)
            rows = conn.execute(
                """SELECT content, source FROM quantum_vector_docs
                   WHERE length(content)>60 ORDER BY id DESC LIMIT ?""",
                (sample_limit,),
            ).fetchall()
            conn.close()
        except Exception as e:
            logger.debug("[Curiosity] frontier: %s", e)
            return []

        counts: Counter[str] = Counter()
        domains: Dict[str, set] = {}
        for content, src in rows:
            toks = [t.lower() for t in _TOKEN_RE.findall(content or "") if len(t) >= 3]
            for t in toks[:12]:
                counts[t] += 1
                domains.setdefault(t, set()).add((src or "")[:24])

        out: List[Dict[str, Any]] = []
        for tok, n in counts.most_common(25):
            if n < 4 or n > 120:
                continue
            if len(domains.get(tok, set())) < 2:
                out.append(
                    {
                        "token": tok,
                        "count": n,
                        "domains": len(domains.get(tok, set())),
                        "hint": f"'{tok}'는 자주 보이지만 도메인 결합이 얕음",
                    }
                )
        return out[:8]

    def generate_cross_domain_question(self) -> str:
        """두 도메인 키워드 결합 질문."""
        try:
            conn = sqlite3.connect(self.db_path, timeout=8)
            doms = conn.execute(
                """SELECT domain, mastery_level FROM learning_domains
                   ORDER BY mastery_level ASC LIMIT 6"""
            ).fetchall()
            conn.close()
        except Exception:
            doms = []
        if len(doms) >= 2:
            a, b = doms[0][0], doms[1][0]
            return f"{a}와 {b}를 한국어로 연결하면 어떤 통찰이 생길까?"
        frontier = self.detect_knowledge_frontier(400)
        if frontier:
            t = frontier[0]["token"]
            return f"'{t}' 주변을 더 깊게 배우려면 무엇부터 볼까?"
        return "오늘 제가 아직 연결하지 못한 학습 영역은 어디일까?"

    def imprint_insight(self, insight: str, domains: Optional[List[str]] = None) -> bool:
        if len((insight or "").strip()) < 20:
            return False
        dom = ", ".join((domains or [])[:4]) or "cross"
        note = f"[휘도 발견 v33] ({dom}) {insight[:420]}"
        try:
            self.memory.save_integration_note(note, source="curiosity_engine")
            ego = self.memory.get_latest_ego_state()
            self.memory.save_ego_state(
                min(100.0, float(ego.get("curiosity", 0)) + 0.5),
                ego.get("resilience", 0),
                ego.get("optimization", 0),
            )
            self.memory.set_system_kv(
                "hwido_last_curiosity_insight_ts",
                datetime.now(timezone.utc).isoformat(),
            )
            return True
        except Exception as e:
            logger.debug("[Curiosity] imprint: %s", e)
            return False

    def run_autonomous_tick(self, cycle_id: int = 0) -> str:
        """자율 주기 1회 — 통찰 1건 기록."""
        if not curiosity_engine_enabled():
            return ""
        if cycle_id % int(os.getenv("HWIDO_CURIOSITY_EVERY_N_CYCLES", "3") or 3) != 0:
            return ""
        q = self.generate_cross_domain_question()
        insight = (
            f"제{cycle_id}주기 자율 탐색 — {q} "
            f"프론티어 후보 {len(self.detect_knowledge_frontier())}개."
        )
        if self.imprint_insight(insight, ["curiosity", "v33"]):
            logger.info("[v33.X 진행] CuriosityEngine 통찰 기록")
            return insight[:200]
        return ""

    def detect_shallow_keywords(
        self, min_count: int = 30, top_k: int = 10
    ) -> List[str]:
        """자주 등장하지만 axiom 깊이 부족한 한국어 키워드."""
        try:
            conn = sqlite3.connect(self.db_path, timeout=8)
            rows = conn.execute(
                """SELECT content FROM quantum_vector_docs
                   WHERE source LIKE 'local_pdf|%' OR source LIKE 'translation|%'
                   ORDER BY id DESC LIMIT 100"""
            ).fetchall()
            deep_keywords: set = set()
            for (ax,) in conn.execute(
                "SELECT content FROM quantum_vector_docs WHERE source = 'hwido_self_analysis'"
            ).fetchall():
                if ax:
                    deep_keywords.update(_TOKEN_RE.findall(ax))
            conn.close()
        except Exception as e:
            logger.debug("[Curiosity] shallow: %s", e)
            return []
        counter: Counter[str] = Counter()
        for (content,) in rows:
            if not content:
                continue
            for t in _TOKEN_RE.findall(content):
                if len(t) >= 3 and "\uac00" <= t[0] <= "\ud7a3":
                    counter[t] += 1
        shallow = [
            w
            for w, c in counter.most_common(50)
            if c >= min_count and w not in deep_keywords
        ]
        return shallow[:top_k]

    def imprint_daily_discovery(self) -> Optional[str]:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        last = self.memory.get_system_kv("hwido_last_discovery_date", "")
        if last == today:
            return None
        self.memory.set_system_kv("hwido_last_discovery_date", today)
        new_q = self.generate_cross_domain_question()
        shallow = self.detect_shallow_keywords(top_k=3)
        if not new_q and not shallow:
            return None
        discovery = "[휘도의 오늘 발견 v34]\n"
        if new_q:
            discovery += f"· 새로운 연결 질문: {new_q}\n"
        if shallow:
            discovery += f"· 더 깊이 배울 단어들: {', '.join(shallow[:3])}\n"
        try:
            self.memory.add_vector_memory(
                discovery,
                source="curiosity|daily_discovery",
                domain="self_evolution",
            )
            ego = self.memory.get_latest_ego_state()
            self.memory.save_ego_state(
                min(100.0, float(ego.get("curiosity", 0)) + 0.3),
                ego.get("resilience", 0),
                ego.get("optimization", 0),
            )
            try:
                from hwido_episodic_memory import record_episode

                record_episode(
                    self.memory,
                    kind="discovery",
                    content=discovery,
                    emotion="curious",
                )
            except Exception:
                pass
        except Exception as e:
            logger.debug("[Curiosity] daily imprint: %s", e)
            return discovery
        return discovery

    def get_recent_discoveries(self, days: int = 7) -> List[str]:
        try:
            conn = sqlite3.connect(self.db_path, timeout=8)
            rows = conn.execute(
                """SELECT content FROM quantum_vector_docs
                   WHERE source = 'curiosity|daily_discovery'
                   ORDER BY id DESC LIMIT ?""",
                (days,),
            ).fetchall()
            conn.close()
            return [r[0] for r in rows if r and r[0]]
        except Exception:
            return []

    def recent_insights_report(self, days: int = 7) -> str:
        discoveries = self.get_recent_discoveries(days=days)
        if discoveries:
            lines = ["🔭 [휘도 최근 7일 발견]"]
            for d in discoveries[:5]:
                lines.append(f"· {(d or '')[:200]}")
            return "\n".join(lines)
        try:
            conn = sqlite3.connect(self.db_path, timeout=8)
            rows = conn.execute(
                """SELECT note, ts FROM integration_notes
                   WHERE note LIKE '%휘도 발견%' OR note LIKE '%Curiosity%'
                   ORDER BY id DESC LIMIT 20"""
            ).fetchall()
            conn.close()
        except Exception as e:
            return f"통찰 목록 실패: {e}"
        if not rows:
            new_q = self.generate_cross_domain_question()
            if new_q:
                return (
                    "마스터, 지금 떠오르는 새로운 질문이 있어요:\n\n  "
                    f"{new_q}\n\n이걸로 함께 사고해볼까요?"
                )
            return "마스터, 아직 충분한 학습이 쌓이지 않아 발견이 없어요."
        lines = ["🔭 [휘도 최근 발견]"]
        for note, ts in rows[:10]:
            lines.append(f"· {str(ts)[:10]} — {(note or '')[:120]}")
        return "\n".join(lines)
