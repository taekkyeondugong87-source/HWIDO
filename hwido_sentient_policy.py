"""v36 Sentient Imagination 런타임 정책."""
from __future__ import annotations

import logging
import os
import time
from typing import Any, Tuple

logger = logging.getLogger("HwidoSentientPolicy")

POLICY_APPLIED_TS = "2026-05-22T02:30:21Z"


def v36_env_pairs() -> Tuple[Tuple[str, str], ...]:
    return (
        ("HWIDO_DMN", "1"),
        ("HWIDO_DMN_INTERVAL_SEC", "300"),
        ("HWIDO_IMAGINATION", "1"),
        ("HWIDO_EPISODIC_MEMORY", "1"),
        ("HWIDO_EMOTIONAL_RESONANCE", "1"),
        ("HWIDO_V35_COGNITIVE", "1"),
    )


def apply_sentient_policy(memory_mgr: Any = None) -> dict:
    report: dict = {"env": [], "kv": []}
    try:
        from hwido_runtime_env import set_runtime_override

        for key, val in v36_env_pairs():
            set_runtime_override(key, val)
            os.environ[key] = val
            report["env"].append(f"{key}={val}")
    except Exception as e:
        logger.warning("[SentientPolicy] override: %s", e)
        for key, val in v36_env_pairs():
            os.environ[key] = val
            report["env"].append(f"{key}={val}")

    if memory_mgr is not None:
        for kv_key, kv_val in (
            ("hwido_sentient_policy", "v36_imagination"),
            ("hwido_v36_since", str(int(time.time()))),
        ):
            try:
                memory_mgr.set_system_kv(kv_key, kv_val)
                report["kv"].append(f"{kv_key}={kv_val}")
            except Exception:
                pass

    global POLICY_APPLIED_TS
    POLICY_APPLIED_TS = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return report
