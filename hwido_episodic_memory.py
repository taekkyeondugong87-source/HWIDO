"""휘도 일화 기억 — 모든 경험의 시간순 누적 (v36)."""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

logger = logging.getLogger("HwidoEpisodic")


def episodic_memory_enabled() -> bool:
    return os.getenv("HWIDO_EPISODIC_MEMORY", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def record_episode(
    memory_mgr: Any,
    kind: str,
    content: str,
    emotion: str = "",
    metadata: Optional[Dict] = None,
) -> bool:
    if not episodic_memory_enabled():
        return False
    if not content or len(content.strip()) < 10:
        return False
    try:
        ts = time.time()
        date_str = datetime.now().strftime("%Y%m%d")
        time_str = datetime.now().strftime("%H:%M:%S")
        meta = dict(metadata or {})
        meta["ts"] = ts
        meta["emotion"] = emotion
        meta["time_str"] = time_str

        blob = (
            f"[Episode {date_str} {time_str}]\n"
            f"종류: {kind}\n"
            f"감정: {emotion or '중립'}\n"
            f"내용: {content[:1500]}"
        )
        if metadata:
            blob += f"\n메타: {json.dumps(meta, ensure_ascii=False)[:400]}"

        memory_mgr.add_vector_memory(
            blob[:2000],
            source=f"episode|{kind}|{date_str}",
            domain="episodic_memory",
        )

        try:
            recent_raw = memory_mgr.get_system_kv("episodic_recent_index", "[]")
            recent = json.loads(recent_raw) if recent_raw else []
        except (json.JSONDecodeError, TypeError):
            recent = []
        recent.append(
            {
                "ts": ts,
                "kind": kind,
                "emotion": emotion,
                "summary": content[:80],
            }
        )
        memory_mgr.set_system_kv(
            "episodic_recent_index", json.dumps(recent[-500:], ensure_ascii=False)
        )
        return True
    except Exception as e:
        logger.debug("[Episodic] record: %s", e)
        return False


def recall_episodes(
    memory_mgr: Any,
    kind: Optional[str] = None,
    days_back: int = 1,
    limit: int = 10,
) -> List[Dict]:
    try:
        cutoff_date = (datetime.now() - timedelta(days=days_back)).strftime("%Y%m%d")
        conn = sqlite3.connect(memory_mgr.db_path, timeout=6)
        if kind:
            pattern = f"episode|{kind}|%"
            rows = conn.execute(
                """SELECT content, source, ts FROM quantum_vector_docs
                   WHERE source LIKE ?
                   ORDER BY id DESC LIMIT ?""",
                (pattern, limit * 4),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT content, source, ts FROM quantum_vector_docs
                   WHERE source LIKE 'episode|%'
                   ORDER BY id DESC LIMIT ?""",
                (limit * 4,),
            ).fetchall()
        conn.close()

        episodes: List[Dict] = []
        for content, source, ts in rows:
            parts = (source or "").split("|")
            ep_date = parts[2] if len(parts) > 2 else ""
            if ep_date and ep_date < cutoff_date:
                continue
            episode_kind = parts[1] if len(parts) > 1 else "unknown"
            episodes.append(
                {
                    "kind": episode_kind,
                    "date": ep_date,
                    "content": content,
                    "ts": ts,
                }
            )
            if len(episodes) >= limit:
                break
        return episodes
    except Exception as e:
        logger.debug("[Episodic] recall: %s", e)
        return []


def recall_by_emotion(
    memory_mgr: Any,
    emotion: str,
    limit: int = 5,
) -> List[Dict]:
    try:
        conn = sqlite3.connect(memory_mgr.db_path, timeout=6)
        rows = conn.execute(
            """SELECT content, source FROM quantum_vector_docs
               WHERE source LIKE 'episode|%'
                 AND content LIKE ?
               ORDER BY id DESC LIMIT ?""",
            (f"%감정: {emotion}%", limit * 2),
        ).fetchall()
        conn.close()
        episodes: List[Dict] = []
        for content, source in rows:
            if f"감정: {emotion}" in (content or ""):
                episodes.append({"content": content, "source": source})
                if len(episodes) >= limit:
                    break
        return episodes
    except Exception as e:
        logger.debug("[Episodic] recall_by_emotion: %s", e)
        return []


def consolidate_day(memory_mgr: Any, target_date: Optional[str] = None) -> Dict:
    if target_date is None:
        target_date = (datetime.now() - timedelta(days=1)).strftime("%Y%m%d")
    try:
        conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
        rows = conn.execute(
            """SELECT content, source FROM quantum_vector_docs
               WHERE source LIKE ?
               ORDER BY id ASC""",
            (f"episode|%|{target_date}",),
        ).fetchall()
        conn.close()

        if not rows:
            return {"date": target_date, "episodes": 0, "summary": ""}

        kinds: Dict[str, int] = {}
        emotions: Dict[str, int] = {}
        for content, source in rows:
            parts = (source or "").split("|")
            k = parts[1] if len(parts) > 1 else "unknown"
            kinds[k] = kinds.get(k, 0) + 1
            m = re.search(r"감정:\s*(\S+)", content or "")
            if m:
                e = m.group(1)
                emotions[e] = emotions.get(e, 0) + 1

        summary_parts = [
            f"[{target_date} 하루 요약 — Episodic Consolidation]",
            f"총 {len(rows)}개 경험을 기억에 새겼어요.",
        ]
        if kinds:
            kind_str = ", ".join(
                f"{k} {v}개"
                for k, v in sorted(kinds.items(), key=lambda x: -x[1])[:5]
            )
            summary_parts.append(f"종류: {kind_str}")
        if emotions:
            emo_top = max(emotions.items(), key=lambda x: x[1])
            summary_parts.append(f"가장 많은 감정: {emo_top[0]} ({emo_top[1]}회)")

        important = sorted(rows, key=lambda r: len(r[0] or ""), reverse=True)[:3]
        if important:
            summary_parts.append("핵심 순간:")
            for i, (content, _) in enumerate(important, 1):
                lines = (content or "").split("\n")
                head = lines[3] if len(lines) > 3 else (content or "")[:80]
                summary_parts.append(f"  {i}. {head[:120]}")

        summary = "\n".join(summary_parts)
        memory_mgr.add_vector_memory(
            summary[:1900],
            source=f"episodic_consolidation|{target_date}",
            domain="memory_consolidation",
        )
        return {
            "date": target_date,
            "episodes": len(rows),
            "kinds": kinds,
            "emotions": emotions,
            "summary": summary,
        }
    except Exception as e:
        logger.warning("[Episodic] consolidate: %s", e)
        return {"date": target_date, "error": str(e)}


def schedule_daily_consolidation(memory_mgr: Any, hud: Any = None) -> None:
    if not episodic_memory_enabled():
        return

    def _worker() -> None:
        last_consolidated = ""
        while True:
            try:
                now = datetime.now()
                if 0 <= now.hour < 1 and now.minute < 5:
                    yesterday = (now - timedelta(days=1)).strftime("%Y%m%d")
                    if last_consolidated != yesterday:
                        result = consolidate_day(memory_mgr, yesterday)
                        last_consolidated = yesterday
                        logger.info(
                            "[Episodic] %s 통합 완료: %s개",
                            yesterday,
                            result.get("episodes", 0),
                        )
                        if hud and result.get("episodes", 0) > 0:
                            try:
                                hud.append_learning_log(
                                    f"[v36 기억통합] {yesterday}: "
                                    f"{result['episodes']}개 경험 통합"
                                )
                            except Exception:
                                pass
                time.sleep(60)
            except Exception as e:
                logger.debug("[Episodic] daily worker: %s", e)
                time.sleep(300)

    threading.Thread(
        target=_worker, daemon=True, name="EpisodicConsolidation"
    ).start()
