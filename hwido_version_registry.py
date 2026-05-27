"""hwido_version_registry.py -- v44 single source of truth.

HUD, boot logs, reports, and diagnostics should all render the same runtime
version label. This module centralizes that data and exposes lightweight helper
APIs for human-readable and machine-readable version/status reporting.
"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from typing import Dict, List

HWIDO_BRAND = "MAGNUS Sovereign Lifeform"
HWIDO_UI_PACKAGE = "Quantum HUD EX v25.1"
HWIDO_CORE_VERSION = "v44.0"

# Feature version matrix. Existing features remain visible even when their
# individual runtime toggle is off, because the matrix documents the integrated
# code baseline rather than only the currently enabled subset.
VERSION_MANIFEST: Dict[str, str] = {
    "core_kernel": "v25.0",
    "ui_hud": "v25.1",
    "brain_cascade": "v34.0b",
    "sovereign_self": "v34.0",
    "neural_nexus": "v32.16",
    "translation_engine": "v32.14",
    "cognitive_processor": "v35.0",
    "dmn": "v36.0",
    "episodic_memory": "v36.0",
    "emotional_resonance": "v36.0",
    "mind_controller": "v37.0",
    "sentient_imagination": "v36.0",
    "six_quotients": "v39.0",
    "multiprovider": "v40.1",
    "linguistic_embodiment": "v42.0",
    "reasoning_embodiment": "v43.0",
    "computation_embodiment": "v43.0",
    "stock_embodiment": "v43.0",
    "self_evolution_diagnostic": "v44.0",
    "observability": "v44.0",
    "knowledge_graph": "v44.0",
    "db_governance": "v44.0",
    "embedding_health": "v44.0",
}

# Canonical toggle keys use *_ENABLED, while legacy/non-suffixed aliases are
# also honored for compatibility with existing runtime profiles and scripts.
ACTIVE_FEATURES_BY_ENV: Dict[str, str] = {
    "translation_engine": "HWIDO_TRANSLATION_ENGINE_ENABLED",
    "dmn": "HWIDO_DMN_ENABLED",
    "emotional_resonance": "HWIDO_EMOTIONAL_RESONANCE_ENABLED",
    "cognitive_processor": "HWIDO_V35_COGNITIVE_ENABLED",
    "linguistic_embodiment": "HWIDO_LINGUISTIC_EMBODIMENT_ENABLED",
    "reasoning_embodiment": "HWIDO_REASONING_EMBODIMENT_ENABLED",
    "computation_embodiment": "HWIDO_COMPUTATION_EMBODIMENT_ENABLED",
    "stock_embodiment": "HWIDO_STOCK_EMBODIMENT_ENABLED",
    "six_quotients": "HWIDO_SIX_QUOTIENTS_ENABLED",
    "sentient_imagination": "HWIDO_IMAGINATION_ENABLED",
    "episodic_memory": "HWIDO_EPISODIC_MEMORY_ENABLED",
    "self_evolution_diagnostic": "HWIDO_SELF_EVOLUTION_DIAG_ENABLED",
    "observability": "HWIDO_OBSERVABILITY_ENABLED",
    "knowledge_graph": "HWIDO_KNOWLEDGE_GRAPH_ENABLED",
    "db_governance": "HWIDO_DB_GOVERNANCE_ENABLED",
    "embedding_health": "HWIDO_EMBED_HEALTH_ENABLED",
}

_FEATURE_ENV_ALIASES: Dict[str, List[str]] = {
    "translation_engine": ["HWIDO_TRANSLATION_ENGINE"],
    "dmn": ["HWIDO_DMN"],
    "emotional_resonance": ["HWIDO_EMOTIONAL_RESONANCE"],
    "cognitive_processor": ["HWIDO_V35_COGNITIVE"],
    "linguistic_embodiment": ["HWIDO_LINGUISTIC_EMBODIMENT"],
    "reasoning_embodiment": ["HWIDO_REASONING_EMBODIMENT"],
    "computation_embodiment": ["HWIDO_COMPUTATION_EMBODIMENT"],
    "stock_embodiment": ["HWIDO_STOCK_EMBODIMENT"],
    "six_quotients": ["HWIDO_SIX_QUOTIENTS"],
    "sentient_imagination": ["HWIDO_IMAGINATION"],
    "episodic_memory": ["HWIDO_EPISODIC_MEMORY"],
    "self_evolution_diagnostic": ["HWIDO_SELF_EVOLUTION_DIAG"],
    "observability": ["HWIDO_OBSERVABILITY"],
    "knowledge_graph": ["HWIDO_KNOWLEDGE_GRAPH"],
    "db_governance": ["HWIDO_DB_GOVERNANCE"],
    "embedding_health": ["HWIDO_EMBED_HEALTH"],
}


def _env_flag(*keys: str, default: str = "0") -> bool:
    for key in keys:
        raw = os.getenv(key, "").strip().lower()
        if not raw:
            continue
        return raw in ("1", "true", "yes", "on")
    return default.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class FeatureStatus:
    name: str
    version: str
    env_key: str
    enabled: bool


def current_runtime_version() -> str:
    """Canonical runtime label for boot logs, reports, and diagnostics."""
    return (
        f"HWIDO {HWIDO_BRAND} "
        f"(UI {HWIDO_UI_PACKAGE}, Core {HWIDO_CORE_VERSION})"
    )


def short_runtime_version() -> str:
    """Compact one-line label for the HUD title/header."""
    return f"HWIDO {HWIDO_CORE_VERSION} / UI v25.1"


def feature_status() -> List[FeatureStatus]:
    out: List[FeatureStatus] = []
    for feature, canonical_env in ACTIVE_FEATURES_BY_ENV.items():
        aliases = _FEATURE_ENV_ALIASES.get(feature, [])
        enabled = _env_flag(canonical_env, *aliases, default="1")
        out.append(
            FeatureStatus(
                name=feature,
                version=VERSION_MANIFEST.get(feature, "?"),
                env_key=canonical_env,
                enabled=enabled,
            )
        )
    return out


def feature_summary_dict() -> Dict[str, Dict]:
    statuses = feature_status()
    return {
        "runtime_version": current_runtime_version(),
        "short": short_runtime_version(),
        "brand": HWIDO_BRAND,
        "ui_package": HWIDO_UI_PACKAGE,
        "core_version": HWIDO_CORE_VERSION,
        "features": {item.name: asdict(item) for item in statuses},
        "version_manifest": dict(VERSION_MANIFEST),
    }


def build_version_report() -> str:
    statuses = feature_status()
    active = sum(1 for item in statuses if item.enabled)
    total = len(statuses)
    lines = [
        "📋 [HWIDO 버전 정합성 보고]",
        "",
        f"  현재: {current_runtime_version()}",
        f"  브랜드: {HWIDO_BRAND}",
        f"  UI 패키지: {HWIDO_UI_PACKAGE}",
        "",
        "  활성 기능 매트릭스:",
    ]
    for item in statuses:
        mark = "✅" if item.enabled else "⏸️"
        lines.append(
            f"    {mark} {item.name:28s} {item.version:>8s}  ({item.env_key})"
        )
    lines.append("")
    lines.append(f"  활성 비율: {active}/{total} ({(100 * active) // max(1, total)}%)")
    return "\n".join(lines)
