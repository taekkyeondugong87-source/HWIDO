"""hwido_knowledge_graph.py -- v44 unified knowledge graph.

Pulls concepts from previously siloed tables (PDF chunks, linguistic patterns,
reasoning traces, computation skills, stock knowledge, integration notes, and
persona traits) into a small SQLite-backed concept graph.
"""
from __future__ import annotations

import logging
import os
import re
import sqlite3
import time
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("HwidoKG")

_CONCEPT_RE = re.compile(r"[가-힣A-Za-z][가-힣A-Za-z0-9]{1,}")
_STOPWORDS = {
    "그리고",
    "그러나",
    "하지만",
    "the",
    "and",
    "that",
    "with",
    "this",
    "have",
    "from",
}

_HARVEST_TABLES: Dict[str, Tuple[str, ...]] = {
    "quantum_vector_docs": ("content", "source"),
    "linguistic_patterns": ("content", "source"),
    "reasoning_patterns": ("content", "source", "domain"),
    "computation_skills": ("expression", "description", "domain"),
    "stock_knowledge": ("term", "definition", "context"),
    "integration_notes": ("note", "source"),
    "persona_traits": ("trait_name", "trait_value"),
}


def _env_flag(*keys: str, default: str = "1") -> bool:
    for key in keys:
        raw = os.getenv(key, "").strip().lower()
        if not raw:
            continue
        return raw in ("1", "true", "yes", "on")
    return default.strip().lower() in ("1", "true", "yes", "on")


def knowledge_graph_enabled() -> bool:
    return _env_flag(
        "HWIDO_KNOWLEDGE_GRAPH_ENABLED",
        "HWIDO_KNOWLEDGE_GRAPH",
        default="1",
    )


class KnowledgeGraph:
    def __init__(self, memory_mgr: Any) -> None:
        self.memory = memory_mgr
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.memory.db_path, timeout=10)

    def _ensure_schema(self) -> None:
        try:
            with self._connect() as conn:
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS kg_nodes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        concept TEXT UNIQUE NOT NULL,
                        domain TEXT,
                        frequency INTEGER DEFAULT 1,
                        last_seen REAL,
                        ts REAL NOT NULL
                    )"""
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_kg_concept ON kg_nodes(concept)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_kg_domain ON kg_nodes(domain)"
                )
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS kg_edges (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        source_concept TEXT NOT NULL,
                        target_concept TEXT NOT NULL,
                        relation_type TEXT DEFAULT 'cooccurrence',
                        weight REAL DEFAULT 1.0,
                        ts REAL NOT NULL,
                        UNIQUE(source_concept, target_concept, relation_type)
                    )"""
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_kge_src ON kg_edges(source_concept)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_kge_tgt ON kg_edges(target_concept)"
                )
                conn.commit()
        except Exception as exc:
            logger.debug("[KG] schema: %s", exc)

    def extract_concepts(self, text: str, max_concepts: int = 10) -> List[str]:
        if not text:
            return []
        tokens = [
            token
            for token in _CONCEPT_RE.findall(text)
            if not token.isdigit() and token.lower() not in _STOPWORDS
        ]
        candidates = [
            token
            for token in tokens
            if len(token) >= 3 or any("\uAC00" <= ch <= "\uD7A3" for ch in token)
        ]
        if not candidates:
            return []
        counter = Counter(candidates)
        return [word[:80] for word, _ in counter.most_common(max_concepts)]

    def add_concept(self, concept: str, domain: str = "general") -> None:
        if not concept or len(concept) < 2:
            return
        try:
            now = time.time()
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT id FROM kg_nodes WHERE concept=? LIMIT 1",
                    (concept,),
                ).fetchone()
                if row:
                    conn.execute(
                        "UPDATE kg_nodes SET frequency=frequency+1, last_seen=? WHERE id=?",
                        (now, row[0]),
                    )
                else:
                    conn.execute(
                        "INSERT INTO kg_nodes (concept, domain, frequency, last_seen, ts) "
                        "VALUES (?,?,1,?,?)",
                        (concept[:80], (domain or "general")[:30], now, now),
                    )
                conn.commit()
        except Exception as exc:
            logger.debug("[KG] add_concept: %s", exc)

    def add_edge(
        self,
        source: str,
        target: str,
        relation: str = "cooccurrence",
        weight: float = 1.0,
    ) -> None:
        if not source or not target or source == target:
            return
        left, right = sorted((source[:80], target[:80]))
        try:
            now = time.time()
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT id FROM kg_edges WHERE source_concept=? AND target_concept=? "
                    "AND relation_type=?",
                    (left, right, relation),
                ).fetchone()
                if row:
                    conn.execute(
                        "UPDATE kg_edges SET weight=weight+?, ts=? WHERE id=?",
                        (float(weight), now, row[0]),
                    )
                else:
                    conn.execute(
                        "INSERT INTO kg_edges "
                        "(source_concept, target_concept, relation_type, weight, ts) "
                        "VALUES (?,?,?,?,?)",
                        (left, right, relation, float(weight), now),
                    )
                conn.commit()
        except Exception as exc:
            logger.debug("[KG] add_edge: %s", exc)

    def ingest_text(self, text: str, domain: str = "general") -> int:
        if not knowledge_graph_enabled() or not text:
            return 0
        concepts = self.extract_concepts(text, max_concepts=8)
        if not concepts:
            return 0
        for concept in concepts:
            self.add_concept(concept, domain)
        if len(concepts) < 2:
            return 0
        edge_count = 0
        for idx, left in enumerate(concepts):
            for right in concepts[idx + 1 :]:
                self.add_edge(left, right, "cooccurrence", 0.5)
                edge_count += 1
        return edge_count

    def find_related_concepts(self, concept: str, limit: int = 10) -> List[Tuple[str, float]]:
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    """SELECT target_concept, weight FROM kg_edges
                       WHERE source_concept=?
                       ORDER BY weight DESC LIMIT ?""",
                    (concept, limit),
                ).fetchall()
                rows2 = conn.execute(
                    """SELECT source_concept, weight FROM kg_edges
                       WHERE target_concept=?
                       ORDER BY weight DESC LIMIT ?""",
                    (concept, limit),
                ).fetchall()
            combined = defaultdict(float)
            for node, weight in rows + rows2:
                combined[node] += float(weight)
            return sorted(combined.items(), key=lambda item: -item[1])[:limit]
        except Exception:
            return []

    def cross_domain_insight(self, concept: str) -> Optional[str]:
        related = self.find_related_concepts(concept, limit=20)
        if not related:
            return None
        try:
            domain_count: Dict[str, int] = defaultdict(int)
            with self._connect() as conn:
                for node, _ in related:
                    row = conn.execute(
                        "SELECT domain FROM kg_nodes WHERE concept=? LIMIT 1",
                        (node,),
                    ).fetchone()
                    if row and row[0]:
                        domain_count[str(row[0])] += 1
            if len(domain_count) >= 3:
                domains = ", ".join(sorted(domain_count.keys())[:5])
                return (
                    f"'{concept}'은(는) {len(domain_count)}개 도메인"
                    f"({domains})에 걸쳐 연결된 개념입니다."
                )
        except Exception:
            pass
        return None

    def _table_columns(self, conn: sqlite3.Connection, table: str) -> List[str]:
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
        return [str(row[1]) for row in rows]

    def _iter_harvest_rows(self, max_items: int) -> List[Tuple[str, str]]:
        rows_out: List[Tuple[str, str]] = []
        per_table = max(3, max_items // max(1, len(_HARVEST_TABLES)))
        try:
            with self._connect() as conn:
                for table, candidate_cols in _HARVEST_TABLES.items():
                    exists = conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                        (table,),
                    ).fetchone()
                    if not exists:
                        continue
                    cols = self._table_columns(conn, table)
                    usable = [col for col in candidate_cols if col in cols]
                    if not usable:
                        continue
                    select_cols = ", ".join(usable)
                    sql = (
                        f"SELECT {select_cols} FROM {table} "
                        f"ORDER BY ROWID DESC LIMIT ?"
                    )
                    for record in conn.execute(sql, (per_table,)).fetchall():
                        text = " ".join(
                            str(value).strip()
                            for value in record
                            if value is not None and str(value).strip()
                        )
                        if len(text) < 8:
                            continue
                        rows_out.append((table, text[:800]))
        except Exception as exc:
            logger.debug("[KG] iterate harvest rows: %s", exc)
        return rows_out[:max_items]

    def harvest_from_corpus(self, max_items: int = 50) -> Dict[str, int]:
        if not knowledge_graph_enabled():
            return {"skipped": 1}
        stats = {"texts": 0, "concepts": 0, "edges": 0}
        for domain, text in self._iter_harvest_rows(max_items):
            edges = self.ingest_text(text, domain=domain)
            stats["texts"] += 1
            stats["edges"] += edges
            stats["concepts"] += len(self.extract_concepts(text))
        return stats

    def get_stats(self) -> Dict[str, object]:
        try:
            with self._connect() as conn:
                nodes = int(conn.execute("SELECT COUNT(*) FROM kg_nodes").fetchone()[0])
                edges = int(conn.execute("SELECT COUNT(*) FROM kg_edges").fetchone()[0])
                top_concepts = conn.execute(
                    "SELECT concept, frequency FROM kg_nodes "
                    "ORDER BY frequency DESC LIMIT 5"
                ).fetchall()
                domains = conn.execute(
                    "SELECT domain, COUNT(*) FROM kg_nodes "
                    "GROUP BY domain ORDER BY COUNT(*) DESC LIMIT 5"
                ).fetchall()
            return {
                "nodes": nodes,
                "edges": edges,
                "top_concepts": top_concepts,
                "domains": domains,
            }
        except Exception:
            return {}

    def get_report(self) -> str:
        stats = self.get_stats()
        lines = ["🕸️ [지식 그래프 보고]", ""]
        lines.append(f"  노드: {int(stats.get('nodes', 0)):,}")
        lines.append(f"  엣지: {int(stats.get('edges', 0)):,}")
        if stats.get("top_concepts"):
            lines.append("")
            lines.append("  상위 빈출 개념:")
            for concept, freq in stats["top_concepts"][:5]:
                lines.append(f"    · {concept:20s} {freq}회")
        if stats.get("domains"):
            lines.append("")
            lines.append("  도메인 분포:")
            for domain, count in stats["domains"][:5]:
                lines.append(f"    · {domain:20s} {count:,}개")
        return "\n".join(lines)


def autonomous_kg_tick(memory_mgr: Any) -> Optional[str]:
    if not knowledge_graph_enabled():
        return None
    try:
        kg = KnowledgeGraph(memory_mgr)
        stats = kg.harvest_from_corpus(max_items=20)
        if stats.get("edges", 0) > 0:
            return f"지식 그래프 +{stats['edges']} 엣지 / {stats['concepts']} 개념"
    except Exception as exc:
        logger.debug("[KG] tick: %s", exc)
    return None
