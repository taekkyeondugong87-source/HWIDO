# Version Audit — 2026-05-27

## Scope

- Registry source: `hwido_version_registry.py`
- Launcher banner source: `hwido_launcher.py`
- Purpose: compare canonical runtime/version constants against the launcher-facing version text

## Registry Constants

- `HWIDO_BRAND = "MAGNUS Sovereign Lifeform"`
- `HWIDO_UI_PACKAGE = "Quantum HUD EX v25.1"`
- `HWIDO_CORE_VERSION = "v44.0"`

### Feature Manifest

- `core_kernel = v25.0`
- `ui_hud = v25.1`
- `brain_cascade = v34.0b`
- `sovereign_self = v34.0`
- `neural_nexus = v32.16`
- `translation_engine = v32.14`
- `cognitive_processor = v35.0`
- `dmn = v36.0`
- `episodic_memory = v36.0`
- `emotional_resonance = v36.0`
- `mind_controller = v37.0`
- `sentient_imagination = v36.0`
- `six_quotients = v39.0`
- `multiprovider = v40.1`
- `linguistic_embodiment = v42.0`
- `reasoning_embodiment = v43.0`
- `computation_embodiment = v43.0`
- `stock_embodiment = v43.0`
- `self_evolution_diagnostic = v44.0`
- `observability = v44.0`
- `knowledge_graph = v44.0`
- `db_governance = v44.0`
- `embedding_health = v44.0`

## Launcher Banner

`HWIDO v25.0 "MAGNUS Sovereign Lifeform" — Launcher`

## Comparison

### Aligned

- Brand label aligns: `MAGNUS Sovereign Lifeform`
- UI lineage aligns at package level: launcher still implies the legacy v25 family, registry keeps `ui_hud = v25.1`
- `core_kernel = v25.0` in the registry partially explains why the launcher still presents itself as `v25.0`

### Mismatched / Incomplete

- Launcher banner exposes only `v25.0`, while the registry canonical core version is `v44.0`
- Launcher banner does not expose the UI package string `Quantum HUD EX v25.1`
- Launcher banner does not expose the integrated feature matrix `v32.14` through `v44.0`
- The launcher-facing message therefore describes the brand/kernel lineage, not the integrated runtime level

## Practical Interpretation

Current versioning is effectively dual-track:

1. Brand / launcher lineage: `v25.0`
2. Integrated runtime / registry lineage: `Core v44.0`, `UI v25.1`, with feature modules spanning `v32` to `v44`

## Recommendation

No code change applied in this audit. Master decision needed on whether to:

1. Keep the launcher banner as a legacy/brand marker
2. Update the launcher banner to include `Core v44.0`
3. Show both, e.g. `HWIDO v25.0 brand / Core v44.0 runtime`
