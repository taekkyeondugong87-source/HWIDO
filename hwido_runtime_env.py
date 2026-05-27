"""세션 환경 오버라이드 — .env 미변경으로 AutoRestart 튕김 방지."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OVERRIDES_PATH = ROOT / "logs" / "hwido_runtime_overrides.env"

# Python 3.12 venv — ST/onnx 품질 + 고속 PDF·실시간 임베딩
_PROFILE_PY312_FAST: dict[str, str] = {
    "HWIDO_RUNTIME_PROFILE": "py312-fast",
    "HWIDO_USE_PY312_VENV": "1",
    "HWIDO_EMBED_ORDER": "st,onnx,hash",
    "HWIDO_EMBED_REJECT_HASHING": "1",
    "HWIDO_LOCAL_EMBEDDINGS": "1",
    "HWIDO_EMBED_AUTO_MAINTAIN": "1",
    "HWIDO_EMBED_REALTIME_ON_INGEST": "1",
    "HWIDO_EMBED_PULSE_WITH_LEARNING": "1",
    "HWIDO_EMBED_PARALLEL_WITH_LEARNING": "1",
    "HWIDO_EMBED_INGEST_WORKERS": "4",
    "HWIDO_EMBED_PULSE_BATCH": "120",
    "HWIDO_EMBED_PULSE_INTERVAL_SEC": "45",
    "HWIDO_EMBED_TICK_SEC": "90",
    "HWIDO_EMBED_WARM_INTERVAL_SEC": "600",
    "HWIDO_EMBED_WARM_BATCH_SIZE": "400",
    "HWIDO_CORPUS_LEVERAGE": "1.2",
    "HWIDO_VDB_BASE_LIMIT": "8",
    "HWIDO_PDF_FAST_INGEST": "1",
    "HWIDO_LOCAL_PDF_MAX_FILES_PER_CYCLE": "10",
    "HWIDO_LOCAL_PDF_MAX_CHUNKS_PER_RUN": "280",
    "HWIDO_LOCAL_JSON_INGEST": "1",
    "HWIDO_LOCAL_CORPUS_EXTENSIONS": ".pdf,.json",
    "HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST": "1",
    "HWIDO_AUTO_RECOVERY": "1",
    "HWIDO_AUTO_RECOVERY_PDF": "1",
    "HWIDO_AUTO_RECOVERY_EMBED": "1",
}

# Python 3.14 (torch/onnx DLL 실패) — hashing 고정·부팅 부하 최소화
_PROFILE_PY314_STABLE: dict[str, str] = {
    "HWIDO_RUNTIME_PROFILE": "py314",
    "HWIDO_EMBED_ORDER": "hash",
    "HWIDO_EMBED_REJECT_HASHING": "0",
    "HWIDO_AUTO_EMBED_RECOVERY": "0",
    "HWIDO_EMBED_SKIP_DOCTOR_RELOAD": "1",
    "HWIDO_EMBED_BOOT_WARM": "0",
    "HWIDO_BGE_M3_BOOT_PREFETCH": "0",
    "HWIDO_EMBED_QUIET_HASHING": "1",
    "HWIDO_EMBED_DOCTOR_INTERVAL_SEC": "86400",
    "HWIDO_EMBED_TICK_SEC": "900",
    "HWIDO_EMBED_BOOT_DELAY_SEC": "15",
    "HWIDO_EMBED_AUTO_MAINTAIN": "1",
    "HWIDO_ZERO_TOUCH_BOOT": "1",
    "HWIDO_HUD_STATUS_TICK_MS": "4000",
    "HWIDO_POST_INPUT_COOLDOWN_SEC": "45",
    "HWIDO_DMN_INTERVAL_SEC": "420",
    "HWIDO_DMN_BOOT_DELAY_SEC": "45",
    "HWIDO_GEMINI_TIMEOUT_SEC": "35",
    "HWIDO_GROQ_TIMEOUT_SEC": "12",
    "HWIDO_EMBED_DOCTOR_QUIET": "1",
    "HWIDO_SELF_HEALING_TICK_SEC": "180",
    "HWIDO_AUTO_RECOVERY": "1",
    "HWIDO_AUTO_RECOVERY_PDF": "1",
    "HWIDO_AUTO_RECOVERY_EMBED": "1",
    "HWIDO_AUTO_RECOVERY_PDF": "0",
    "HWIDO_EMBED_REALTIME_ON_INGEST": "0",
    "HWIDO_EMBED_PULSE_WITH_LEARNING": "0",
    "HWIDO_EMBED_PARALLEL_WITH_LEARNING": "0",
    "HWIDO_EMBED_PULSE_INTERVAL_SEC": "600",
    "HWIDO_EMBED_PULSE_BATCH": "40",
    "HWIDO_LOCAL_PDF_MAX_FILES_PER_CYCLE": "8",
    "HWIDO_LOCAL_PDF_MAX_CHUNKS_PER_RUN": "160",
    "HWIDO_PY314_MAX_FILES": "8",
    "HWIDO_PY314_MAX_CHUNKS": "160",
    "HWIDO_LOCAL_CORPUS_EXTENSIONS": ".pdf",
    "HWIDO_LOCAL_JSON_INGEST": "0",
    "HWIDO_AUTONOMOUS_INTERVAL_SEC": "300",
    "HWIDO_LOCAL_JSON_SKIP_OVER_BYTES": "2097152",
    "HWIDO_LOCAL_JSON_MAX_BYTES": "1048576",
    "HWIDO_LOCAL_JSON_MAX_CHARS": "120000",
    "HWIDO_CORPUS_LEVERAGE": "1.15",
    "HWIDO_VDB_BASE_LIMIT": "6",
    "HWIDO_UI_PERFORMANCE_MODE": "stable",
    "HWIDO_HUD_3D_TILT": "0",
    "HWIDO_HUD_UI_POLL_MS": "200",
    "HWIDO_HUD_STATUS_TICK_MS": "8000",
    "HWIDO_HUD_STATUS_BOOT_DELAY_MS": "12000",
    "HWIDO_BOOT_GRACE_SEC": "90",
    "HWIDO_BOOT_STATUS_HEAVY_SEC": "20",
    "HWIDO_MIND_BOOT_DELAY_SEC": "2",
    "HWIDO_EMBED_MAINT_BOOT_DELAY_MS": "120000",
    "HWIDO_MAIN_LAG_WARN_MS": "2200",
    "HWIDO_MAIN_LAG_DEFER_MS": "2800",
    "HWIDO_MAIN_LAG_WARN_COOLDOWN_SEC": "180",
    "HWIDO_LEARNING_METRICS_REBUILD_SEC": "15",
    "HWIDO_TASK_QUEUE_POLL_MS": "5000",
    "HWIDO_HEAL_MAIN_LAG_MS": "1800",
    "HWIDO_HEAL_MAIN_LAG_COOLDOWN_SEC": "600",
    "HWIDO_HUD_FAST_FONT": "1",
    "HWIDO_EVOLUTION_ENGINE": "0",
    "HWIDO_BROAD_AUTONOMOUS_LEARNING": "0",
}


def runtime_profile() -> str:
    return (os.getenv("HWIDO_RUNTIME_PROFILE") or "").strip().lower()


def _resolve_profile_name() -> str:
    prof = runtime_profile()
    if prof in ("py314", "py314-stable", "hashing-stable"):
        return "py314"
    if prof in ("py312", "py312-fast", "fast", "st-fast"):
        return "py312-fast"
    if prof in ("", "auto"):
        venv312 = ROOT / ".venv312" / "Scripts" / "python.exe"
        if venv312.is_file() and os.getenv("HWIDO_USE_PY312_VENV", "1").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        ):
            return "py312-fast"
        if sys.version_info >= (3, 14):
            return "py314"
    return prof or "default"


def is_py314_stable_profile() -> bool:
    return _resolve_profile_name() == "py314"


def apply_runtime_profile_defaults() -> str:
    """프로필 키를 os.environ에 반영. 반환: 활성 프로필명."""
    name = _resolve_profile_name()
    if name == "py314":
        for key, val in _PROFILE_PY314_STABLE.items():
            os.environ[key] = val
    elif name == "py312-fast":
        for key, val in _PROFILE_PY312_FAST.items():
            os.environ[key] = val
    return name


def load_runtime_overrides() -> None:
    """부팅 시 .env 다음에 적용 (override=True), 이후 런타임 프로필."""
    if OVERRIDES_PATH.is_file():
        merged: dict[str, str] = {}
        try:
            for line in OVERRIDES_PATH.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                merged[k.strip()] = v.strip().strip('"').strip("'")
            for k, v in merged.items():
                os.environ[k] = v
        except Exception:
            try:
                from dotenv import load_dotenv

                load_dotenv(OVERRIDES_PATH, override=True)
            except Exception:
                pass
    apply_runtime_profile_defaults()


def set_runtime_override(key: str, value: str) -> None:
    """즉시 os.environ + 영구 오버라이드 파일 (AutoRestart 미감시)."""
    os.environ[key] = value
    OVERRIDES_PATH.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    if OVERRIDES_PATH.is_file():
        lines = OVERRIDES_PATH.read_text(encoding="utf-8").splitlines()
    updated = False
    out: list[str] = []
    for line in lines:
        s = line.strip()
        if s.startswith(f"{key}="):
            out.append(f"{key}={value}")
            updated = True
        else:
            out.append(line)
    if not updated:
        out.append(f"{key}={value}")
    OVERRIDES_PATH.write_text("\n".join(out) + "\n", encoding="utf-8")
