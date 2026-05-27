"""hwido_computation_embodiment.py — v43 연산 체화 엔진."""
from __future__ import annotations

import ast
import logging
import operator
import os
import re
import sqlite3
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

logger = logging.getLogger("HwidoComputeEmbody")

_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

_MATH_PATTERNS = {
    "arithmetic": r"[\d\.\,]+\s*[\+\-\*×÷\/]\s*[\d\.\,]+",
    "equation": r"[a-zA-Z][\s\d\+\-\*\/=]{2,}",
    "percentage": r"[\d\.\,]+\s*[%퍼센트]",
    "currency_krw": r"[\d\.\,]+\s*(원|만원|억원|조원|KRW|krw)",
    "currency_usd": r"\$\s*[\d\.\,]+|[\d\.\,]+\s*(달러|USD|usd)",
    "ratio": r"[\d\.\,]+\s*:\s*[\d\.\,]+",
    "scientific": r"[\d\.]+\s*[eE]\s*[\+\-]?\d+",
    "korean_number": r"[일이삼사오육칠팔구십백천만억조]+",
}


def computation_embodiment_enabled() -> bool:
    return os.getenv("HWIDO_COMPUTATION_EMBODIMENT", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def ensure_computation_schema(db_path: str) -> bool:
    for attempt in range(4):
        try:
            conn = sqlite3.connect(db_path, timeout=8)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS computation_skills (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    skill_type TEXT NOT NULL,
                    expression TEXT NOT NULL,
                    description TEXT,
                    domain TEXT DEFAULT 'general',
                    source TEXT DEFAULT '',
                    verified INTEGER DEFAULT 0,
                    frequency INTEGER DEFAULT 1,
                    last_used REAL DEFAULT 0,
                    ts REAL NOT NULL
                )"""
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_cs_type "
                "ON computation_skills(skill_type)"
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS calculation_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    expression TEXT NOT NULL,
                    result TEXT NOT NULL,
                    method TEXT,
                    ts REAL NOT NULL
                )"""
            )
            conn.commit()
            conn.close()
            return True
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() and attempt < 3:
                time.sleep(0.4 * (attempt + 1))
                continue
            logger.debug("[ComputeEmbody] schema: %s", e)
            return False
        except Exception as e:
            logger.debug("[ComputeEmbody] schema: %s", e)
            return False
    return False


class SafeCalculator:
    @staticmethod
    def evaluate(expression: str) -> Optional[float]:
        if not expression or len(expression) > 200:
            return None
        try:
            clean = expression.strip()
            clean = clean.replace(",", "").replace(" ", "")
            clean = clean.replace("×", "*").replace("÷", "/")
            clean = re.sub(
                r"(\d+(?:\.\d+)?)\s*%",
                lambda m: f"({m.group(1)}/100)",
                clean,
            )
            clean = re.sub(
                r"(\d+)억",
                lambda m: f"({m.group(1)}*100000000)",
                clean,
            )
            clean = re.sub(
                r"(\d+)만",
                lambda m: f"({m.group(1)}*10000)",
                clean,
            )
            clean = re.sub(
                r"(\d+)천",
                lambda m: f"({m.group(1)}*1000)",
                clean,
            )

            tree = ast.parse(clean, mode="eval")
            return SafeCalculator._eval_node(tree.body)
        except (SyntaxError, ValueError, TypeError, ZeroDivisionError) as e:
            logger.debug("[SafeCalc] eval fail: %s", e)
            return None

    @staticmethod
    def _eval_node(node: Any) -> float:
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)):
                return float(node.value)
            raise ValueError("non-numeric constant")
        if isinstance(node, ast.BinOp):
            op_func = _SAFE_OPS.get(type(node.op))
            if op_func is None:
                raise ValueError("operator not allowed")
            return op_func(
                SafeCalculator._eval_node(node.left),
                SafeCalculator._eval_node(node.right),
            )
        if isinstance(node, ast.UnaryOp):
            op_func = _SAFE_OPS.get(type(node.op))
            if op_func is None:
                raise ValueError("unary operator not allowed")
            return op_func(SafeCalculator._eval_node(node.operand))
        raise ValueError(f"unsupported node: {type(node).__name__}")


@dataclass
class ComputationSkill:
    skill_type: str
    expression: str
    description: str = ""
    domain: str = "general"
    source: str = ""


class ComputationEmbodimentEngine:
    def __init__(self, memory_mgr: Any) -> None:
        self.memory = memory_mgr
        self.db_path = memory_mgr.db_path
        self.calc = SafeCalculator()
        ensure_computation_schema(self.db_path)

    def extract_math_patterns(
        self, text: str, source: str = "unknown"
    ) -> List[ComputationSkill]:
        skills: List[ComputationSkill] = []
        if not text:
            return skills

        for skill_type, pattern in _MATH_PATTERNS.items():
            for match in re.finditer(pattern, text):
                expr = match.group(0).strip()
                if len(expr) < 3 or len(expr) > 100:
                    continue
                skills.append(
                    ComputationSkill(
                        skill_type=skill_type,
                        expression=expr,
                        source=source,
                    )
                )
                if len(skills) >= 20:
                    break

        return skills

    def store_skills(self, skills: List[ComputationSkill]) -> int:
        if not skills:
            return 0
        stored = 0
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            for s in skills:
                norm = re.sub(r"\s+", " ", s.expression.strip())[:200]
                verified = 0
                if s.skill_type == "arithmetic":
                    result = self.calc.evaluate(norm)
                    verified = 1 if result is not None else 0
                row = conn.execute(
                    "SELECT id FROM computation_skills "
                    "WHERE skill_type=? AND expression=? LIMIT 1",
                    (s.skill_type, norm),
                ).fetchone()
                if row:
                    conn.execute(
                        "UPDATE computation_skills "
                        "SET frequency=frequency+1, last_used=? WHERE id=?",
                        (time.time(), row[0]),
                    )
                else:
                    conn.execute(
                        """INSERT INTO computation_skills
                           (skill_type, expression, description, domain, source,
                            verified, frequency, last_used, ts)
                           VALUES (?,?,?,?,?,?,1,?,?)""",
                        (
                            s.skill_type,
                            norm,
                            s.description,
                            s.domain,
                            (s.source or "")[:80],
                            verified,
                            time.time(),
                            time.time(),
                        ),
                    )
                    stored += 1
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug("[ComputeEmbody] store: %s", e)
        return stored

    def calculate_in_response(self, expression: str) -> Optional[Dict[str, Any]]:
        if not computation_embodiment_enabled():
            return None
        result = self.calc.evaluate(expression)
        if result is None:
            return None
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            conn.execute(
                "INSERT INTO calculation_history "
                "(expression, result, method, ts) VALUES (?,?,?,?)",
                (expression[:200], str(result), "ast_safe", time.time()),
            )
            conn.commit()
            conn.close()
        except Exception:
            pass
        return {
            "expression": expression,
            "result": result,
            "verified": True,
            "method": "ast_safe",
        }

    def detect_calculation_request(self, text: str) -> Optional[str]:
        if not text:
            return None
        triggers = ("계산", "얼마", "몇", "총", "합계", "평균", "+", "-", "*", "/")
        if not any(t in text for t in triggers):
            return None
        for pattern in (
            _MATH_PATTERNS["arithmetic"],
            _MATH_PATTERNS["percentage"],
        ):
            match = re.search(pattern, text)
            if match:
                return match.group(0).strip()
        nums = re.findall(r"[\d\.\,]+\s*[\+\-\*×÷\/]\s*[\d\.\,]+", text)
        if nums:
            return nums[0].strip()
        return None

    def harvest_from_corpus_batch(self, max_items: int = 50) -> Dict[str, int]:
        if not computation_embodiment_enabled():
            return {"skipped": 1}
        stats = {"sources": 0, "skills_new": 0, "skills_total": 0}
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            rows = conn.execute(
                """SELECT content, source FROM quantum_vector_docs
                   WHERE source LIKE 'local_pdf|%'
                      OR source LIKE 'translation|%'
                      OR source LIKE 'language_skill|%'
                   ORDER BY id DESC LIMIT ?""",
                (max_items,),
            ).fetchall()
            conn.close()

            for content, src in rows:
                if not content:
                    continue
                skills = self.extract_math_patterns(content, (src or "")[:40])
                stats["skills_total"] += len(skills)
                stats["sources"] += 1
                stats["skills_new"] += self.store_skills(skills)
        except Exception as e:
            logger.debug("[ComputeEmbody] harvest: %s", e)
        return stats

    def get_corpus_stats(self) -> Dict[str, int]:
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            stats = {}
            for stype in (
                "arithmetic",
                "percentage",
                "currency_krw",
                "currency_usd",
                "equation",
            ):
                row = conn.execute(
                    "SELECT COUNT(*) FROM computation_skills WHERE skill_type=?",
                    (stype,),
                ).fetchone()
                stats[stype] = int(row[0]) if row else 0
            verified_row = conn.execute(
                "SELECT COUNT(*) FROM computation_skills WHERE verified=1"
            ).fetchone()
            stats["verified"] = int(verified_row[0]) if verified_row else 0
            conn.close()
            return stats
        except Exception:
            return {}


def autonomous_computation_tick(
    memory_mgr: Any, cycle: int = 0
) -> Optional[str]:
    if not computation_embodiment_enabled():
        return None
    try:
        every = max(
            1,
            int(os.getenv("HWIDO_EMBODIMENT_HARVEST_INTERVAL", "3") or 3),
        )
        if cycle > 0 and cycle % every != 0:
            return None
        engine = ComputationEmbodimentEngine(memory_mgr)
        stats = engine.harvest_from_corpus_batch(max_items=30)
        if stats.get("skills_new", 0) > 0:
            return (
                f"연산 스킬 +{stats['skills_new']} "
                f"(총 {stats.get('skills_total', 0)})"
            )
    except Exception as e:
        logger.debug("[ComputeEmbody] tick: %s", e)
    return None
