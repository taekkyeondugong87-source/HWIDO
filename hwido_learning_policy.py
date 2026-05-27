"""학습·자아형성 정책 — 광역 다분야 자율학습 / 전 채널 자아 통합."""
from __future__ import annotations

import logging
import os
import time
from typing import Any, List, Optional

logger = logging.getLogger("HwidoLearningPolicy")

# apply 스크립트가 갱신 → AutoRestart 감시(재부팅 트리거)
POLICY_APPLIED_TS = "2026-05-21T06:04:08Z"

# 자아형성에 포함할 학습 소스 접두사 (PDF만이 아님)
HOLISTIC_SELF_SOURCES = (
    "local_pdf|",
    "translation|",
    "oa+arxiv",
    "rss",
    "rss+tavily",
    "news",
    "science",
    "focus",
    "hwido_self_analysis",
    "self_evolution",
    "periodic_integration",
    "consolidated",
    "local_corpus",
    "synapse",
    "deep_interpret",
)


def broad_autonomous_learning_enabled() -> bool:
    v = (os.getenv("HWIDO_BROAD_AUTONOMOUS_LEARNING", "1") or "1").strip().lower()
    if v in ("0", "false", "no", "off"):
        return False
    if (os.getenv("HWIDO_DISABLE_FOCUS_GOALS", "0") or "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    ):
        return True
    return v in ("1", "true", "yes", "on")


def holistic_self_formation_enabled() -> bool:
    v = (os.getenv("HWIDO_SELF_FORM_ALL_SOURCES", "1") or "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def focus_goals_disabled() -> bool:
    return broad_autonomous_learning_enabled()


def autonomous_goal_slots() -> int:
    """광역 모드: 주기당 병렬 학습 목표 수."""
    if not broad_autonomous_learning_enabled():
        return 1
    try:
        return max(2, min(6, int(os.getenv("HWIDO_BROAD_GOAL_SLOTS", "3") or 3)))
    except ValueError:
        return 3


def learning_focus_mode_enabled() -> bool:
    """로컬 코퍼스(PDF·JSON)·번역 자기화 우선 — 웹/arXiv·뉴스 자율학습 최소."""
    return (os.getenv("HWIDO_LEARNING_FOCUS_MODE", "0") or "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def autonomous_web_learning_enabled() -> bool:
    if learning_focus_mode_enabled():
        return False
    return os.getenv("HWIDO_AUTONOMOUS_WEB_LEARNING", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def autonomous_news_digest_enabled() -> bool:
    if learning_focus_mode_enabled():
        return False
    return os.getenv("HWIDO_AUTONOMOUS_NEWS_DIGEST", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def apply_learning_focus_policy(memory_mgr: Any = None) -> dict:
    """마스터 지시: 현재 학습(로컬 코퍼스) 집중."""
    report: dict = {"env": [], "kv": []}
    pairs = (
        ("HWIDO_LEARNING_FOCUS_MODE", "1"),
        ("HWIDO_UI_PERFORMANCE_MODE", "stable"),
        ("HWIDO_BROAD_AUTONOMOUS_LEARNING", "0"),
        ("HWIDO_AUTONOMOUS_WEB_LEARNING", "0"),
        ("HWIDO_AUTONOMOUS_NEWS_DIGEST", "0"),
        ("HWIDO_VERBOSE_AUTONOMOUS_HUD", "1"),
        ("HWIDO_AUTONOMOUS_INTERVAL_SEC", "480"),
        ("HWIDO_LOCAL_PDF_INGEST", "1"),
        ("HWIDO_PDF_FAST_INGEST", "1"),
        ("HWIDO_LOCAL_CORPUS_EXTENSIONS", ".pdf"),
        ("HWIDO_LOCAL_JSON_INGEST", "0"),
        ("HWIDO_LOCAL_PDF_MAX_FILES_PER_CYCLE", "8"),
        ("HWIDO_LOCAL_PDF_MAX_CHUNKS_PER_RUN", "160"),
        ("HWIDO_PY314_MAX_FILES", "8"),
        ("HWIDO_PY314_MAX_CHUNKS", "160"),
        ("HWIDO_LANGUAGE_SKILL_INGEST", "1"),
        ("HWIDO_LANGUAGE_SKILL_INGEST_EVERY_N_CYCLES", "3"),
        ("HWIDO_TRANSLATION_ENGINE", "1"),
        ("HWIDO_TRANSLATION_AUTO", "1"),
        ("HWIDO_TRANSLATION_BATCH_SIZE", "6"),
        ("HWIDO_EMBED_REALTIME_ON_INGEST", "0"),
        ("HWIDO_EMBED_PULSE_WITH_LEARNING", "0"),
        ("HWIDO_EVOLUTION_ENGINE", "0"),
    )
    try:
        from hwido_runtime_env import set_runtime_override

        for key, val in pairs:
            set_runtime_override(key, val)
            os.environ[key] = val
            report["env"].append(f"{key}={val}")
    except Exception as e:
        logger.warning("[LearningPolicy] focus override: %s", e)
        for key, val in pairs:
            os.environ[key] = val
            report["env"].append(f"{key}={val}")
    if memory_mgr is not None:
        try:
            memory_mgr.set_system_kv("hwido_learning_policy", "local_corpus_focus")
            memory_mgr.set_system_kv("hwido_learning_focus_since", str(int(time.time())))
            report["kv"].append("hwido_learning_policy=local_corpus_focus")
        except Exception:
            pass
    global POLICY_APPLIED_TS
    POLICY_APPLIED_TS = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return report


def apply_master_policy(memory_mgr: Any) -> dict:
    """DB·system_kv·환경에 마스터 정책 일괄 반영."""
    report = {"focus_cleared": 0, "kv": [], "env": []}
    try:
        from hwido_runtime_env import set_runtime_override

        for key, val in (
            ("HWIDO_BROAD_AUTONOMOUS_LEARNING", "1"),
            ("HWIDO_SELF_FORM_ALL_SOURCES", "1"),
            ("HWIDO_DISABLE_FOCUS_GOALS", "1"),
            ("HWIDO_BROAD_GOAL_SLOTS", "4"),
        ):
            set_runtime_override(key, val)
            report["env"].append(f"{key}={val}")
    except Exception as e:
        logger.warning("[LearningPolicy] runtime override: %s", e)
        os.environ["HWIDO_BROAD_AUTONOMOUS_LEARNING"] = "1"
        os.environ["HWIDO_SELF_FORM_ALL_SOURCES"] = "1"
        os.environ["HWIDO_DISABLE_FOCUS_GOALS"] = "1"
        os.environ["HWIDO_BROAD_GOAL_SLOTS"] = "4"

    if memory_mgr is not None:
        try:
            memory_mgr.clear_learning_focus_topics()
            report["focus_cleared"] = 1
        except Exception as e:
            logger.debug("[LearningPolicy] clear focus: %s", e)
        for kv_key, kv_val in (
            ("hwido_learning_policy", "broad_holistic"),
            ("hwido_broad_learning_since", str(int(time.time()))),
        ):
            try:
                memory_mgr.set_system_kv(kv_key, kv_val)
                report["kv"].append(f"{kv_key}={kv_val}")
            except Exception:
                pass
    global POLICY_APPLIED_TS
    POLICY_APPLIED_TS = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return report
