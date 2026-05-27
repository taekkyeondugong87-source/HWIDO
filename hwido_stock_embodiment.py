"""hwido_stock_embodiment.py — v43 주식 체화 엔진."""
from __future__ import annotations

import logging
import os
import sqlite3
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

logger = logging.getLogger("HwidoStockEmbody")

_STOCK_TERMS = {
    "valuation": [
        "PER",
        "PBR",
        "PSR",
        "PCR",
        "EV/EBITDA",
        "EPS",
        "BPS",
        "주가수익비율",
        "주가순자산비율",
        "자기자본이익률",
    ],
    "technical": [
        "이동평균선",
        "MACD",
        "RSI",
        "볼린저밴드",
        "스토캐스틱",
        "지지선",
        "저항선",
        "추세선",
        "거래량",
        "골든크로스",
        "데드크로스",
        "캔들",
    ],
    "fundamental": [
        "매출액",
        "영업이익",
        "당기순이익",
        "ROE",
        "ROA",
        "부채비율",
        "유동비율",
        "배당수익률",
        "자기자본",
        "총자산",
        "현금흐름",
    ],
    "market": [
        "코스피",
        "코스닥",
        "코넥스",
        "KOSPI200",
        "KOSDAQ150",
        "시가총액",
        "유동주식",
        "외국인지분율",
        "기관매수",
        "외국인매수",
        "개인매수",
    ],
    "risk": [
        "변동성",
        "베타",
        "샤프지수",
        "최대낙폭",
        "VaR",
        "분산투자",
        "포트폴리오",
        "리밸런싱",
        "손절매",
        "익절매",
        "스탑로스",
    ],
    "macro": [
        "금리",
        "환율",
        "인플레이션",
        "GDP",
        "물가지수",
        "기준금리",
        "양적완화",
        "테이퍼링",
        "FOMC",
        "한국은행",
        "기재부",
    ],
}


def stock_embodiment_enabled() -> bool:
    return os.getenv("HWIDO_STOCK_EMBODIMENT", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def stock_yfinance_enabled() -> bool:
    return os.getenv("HWIDO_STOCK_YFINANCE", "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def ensure_stock_schema(db_path: str) -> bool:
    for attempt in range(4):
        try:
            conn = sqlite3.connect(db_path, timeout=8)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS stock_knowledge (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    term_type TEXT NOT NULL,
                    term TEXT NOT NULL,
                    definition TEXT,
                    context TEXT,
                    source TEXT DEFAULT '',
                    frequency INTEGER DEFAULT 1,
                    last_used REAL DEFAULT 0,
                    ts REAL NOT NULL
                )"""
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_sk_term ON stock_knowledge(term)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_sk_type ON stock_knowledge(term_type)"
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS market_observations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT,
                    observation_type TEXT,
                    content TEXT,
                    sentiment REAL DEFAULT 0,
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
            logger.debug("[StockEmbody] schema: %s", e)
            return False
        except Exception as e:
            logger.debug("[StockEmbody] schema: %s", e)
            return False
    return False


@dataclass
class StockKnowledge:
    term_type: str
    term: str
    definition: str = ""
    context: str = ""
    source: str = ""


class StockEmbodimentEngine:
    def __init__(self, memory_mgr: Any) -> None:
        self.memory = memory_mgr
        self.db_path = memory_mgr.db_path
        ensure_stock_schema(self.db_path)
        self._seed_default_terms()

    def _seed_default_terms(self) -> None:
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            count = conn.execute(
                "SELECT COUNT(*) FROM stock_knowledge"
            ).fetchone()[0]
            if count > 0:
                conn.close()
                return
            for term_type, terms in _STOCK_TERMS.items():
                for term in terms:
                    conn.execute(
                        """INSERT INTO stock_knowledge
                           (term_type, term, definition, source, frequency, last_used, ts)
                           VALUES (?,?,?,'seed',1,?,?)""",
                        (term_type, term, "", time.time(), time.time()),
                    )
            conn.commit()
            conn.close()
            logger.info("[StockEmbody] 기본 용어 시드 완료")
        except Exception as e:
            logger.debug("[StockEmbody] seed: %s", e)

    def extract_stock_knowledge(
        self, text: str, source: str = "unknown"
    ) -> List[StockKnowledge]:
        knowledge: List[StockKnowledge] = []
        if not text:
            return knowledge

        for term_type, terms in _STOCK_TERMS.items():
            for term in terms:
                if term in text:
                    idx = text.find(term)
                    start = max(0, idx - 30)
                    end = min(len(text), idx + len(term) + 50)
                    context = text[start:end]
                    knowledge.append(
                        StockKnowledge(
                            term_type=term_type,
                            term=term,
                            context=context,
                            source=source,
                        )
                    )
                    if len(knowledge) >= 30:
                        break
            if len(knowledge) >= 30:
                break

        return knowledge

    def store_knowledge(self, knowledge: List[StockKnowledge]) -> int:
        if not knowledge:
            return 0
        stored = 0
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            for k in knowledge:
                row = conn.execute(
                    "SELECT id FROM stock_knowledge WHERE term=? LIMIT 1",
                    (k.term,),
                ).fetchone()
                if row:
                    conn.execute(
                        "UPDATE stock_knowledge "
                        "SET frequency=frequency+1, last_used=? WHERE id=?",
                        (time.time(), row[0]),
                    )
                else:
                    conn.execute(
                        """INSERT INTO stock_knowledge
                           (term_type, term, definition, context, source,
                            frequency, last_used, ts)
                           VALUES (?,?,?,?,?,1,?,?)""",
                        (
                            k.term_type,
                            k.term[:50],
                            k.definition[:300],
                            k.context[:300],
                            (k.source or "")[:80],
                            time.time(),
                            time.time(),
                        ),
                    )
                    stored += 1
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug("[StockEmbody] store: %s", e)
        return stored

    def get_stock_quote(self, symbol: str) -> Optional[Dict[str, Any]]:
        if not stock_yfinance_enabled():
            return None
        try:
            import yfinance as yf

            ticker = yf.Ticker(symbol)
            info = ticker.info
            return {
                "symbol": symbol,
                "name": info.get("longName", ""),
                "price": info.get("currentPrice")
                or info.get("regularMarketPrice"),
                "change_pct": info.get("regularMarketChangePercent"),
                "volume": info.get("volume"),
                "per": info.get("trailingPE"),
                "market_cap": info.get("marketCap"),
                "currency": info.get("currency", ""),
                "source": "yfinance",
            }
        except ImportError:
            logger.debug("[StockEmbody] yfinance 미설치")
            return None
        except Exception as e:
            logger.debug("[StockEmbody] quote: %s", e)
            return None

    def detect_stock_query(self, text: str) -> Optional[str]:
        if not text:
            return None
        triggers = (
            "주식",
            "주가",
            "코스피",
            "코스닥",
            "종목",
            "투자",
            "매수",
            "매도",
            "PER",
            "PBR",
            "배당",
            "포트폴리오",
            "리스크",
            "수익률",
            "시장",
        )
        text_lower = text.lower()
        if any(t in text or t.lower() in text_lower for t in triggers):
            return "stock"
        return None

    def harvest_from_corpus_batch(self, max_items: int = 50) -> Dict[str, int]:
        if not stock_embodiment_enabled():
            return {"skipped": 1}
        stats = {"sources": 0, "terms_new": 0, "terms_total": 0}
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            rows = conn.execute(
                """SELECT content, source FROM quantum_vector_docs
                   WHERE source LIKE 'local_pdf|%'
                      OR source LIKE 'translation|%'
                      OR source LIKE 'language_skill|%'
                      OR source LIKE 'rss%'
                   ORDER BY id DESC LIMIT ?""",
                (max_items,),
            ).fetchall()
            conn.close()

            for content, src in rows:
                if not content:
                    continue
                knowledge = self.extract_stock_knowledge(
                    content, (src or "")[:40]
                )
                stats["terms_total"] += len(knowledge)
                stats["sources"] += 1
                stats["terms_new"] += self.store_knowledge(knowledge)
        except Exception as e:
            logger.debug("[StockEmbody] harvest: %s", e)
        return stats

    def get_corpus_stats(self) -> Dict[str, int]:
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            stats = {}
            for ttype in (
                "valuation",
                "technical",
                "fundamental",
                "market",
                "risk",
                "macro",
            ):
                row = conn.execute(
                    "SELECT COUNT(*) FROM stock_knowledge WHERE term_type=?",
                    (ttype,),
                ).fetchone()
                stats[ttype] = int(row[0]) if row else 0
            conn.close()
            return stats
        except Exception:
            return {}


def autonomous_stock_tick(memory_mgr: Any, cycle: int = 0) -> Optional[str]:
    if not stock_embodiment_enabled():
        return None
    try:
        every = max(
            1,
            int(os.getenv("HWIDO_EMBODIMENT_HARVEST_INTERVAL", "3") or 3),
        )
        if cycle > 0 and cycle % every != 0:
            return None
        engine = StockEmbodimentEngine(memory_mgr)
        stats = engine.harvest_from_corpus_batch(max_items=30)
        if stats.get("terms_new", 0) > 0:
            return (
                f"주식 용어 +{stats['terms_new']} "
                f"(총 {stats.get('terms_total', 0)})"
            )
    except Exception as e:
        logger.debug("[StockEmbody] tick: %s", e)
    return None
