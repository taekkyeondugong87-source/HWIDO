"""현재 학습 집중 — 로컬 PDF·JSON + 한국어 자기화, 웹/arXiv·뉴스 자율학습 OFF."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OVERRIDES = ROOT / "logs" / "hwido_runtime_overrides.env"


def _configure_stdio_utf8() -> None:
    if sys.platform != "win32":
        return
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _write_overrides() -> None:
    lines = [
        "# HWIDO 학습 집중 — local_corpus/pdf 우선",
        "# py tools/apply_learning_focus_policy.py 후 런처 재시작",
        "",
        "HWIDO_LEARNING_FOCUS_MODE=1",
        "HWIDO_UI_PERFORMANCE_MODE=stable",
        "HWIDO_RUNTIME_PROFILE=py314",
        "HWIDO_HUD_3D_TILT=0",
        "HWIDO_HUD_STATUS_TICK_MS=8000",
        "HWIDO_LOCAL_PDF_INGEST=1",
        "HWIDO_PDF_FAST_INGEST=1",
        "HWIDO_LOCAL_CORPUS_EXTENSIONS=.pdf",
        "HWIDO_LOCAL_JSON_INGEST=0",
        "HWIDO_LOCAL_PDF_MAX_FILES_PER_CYCLE=8",
        "HWIDO_LOCAL_PDF_MAX_CHUNKS_PER_RUN=160",
        "HWIDO_PY314_MAX_FILES=8",
        "HWIDO_PY314_MAX_CHUNKS=160",
        "HWIDO_LANGUAGE_SKILL_INGEST=1",
        "HWIDO_LANGUAGE_SKILL_INGEST_EVERY_N_CYCLES=3",
        "HWIDO_AUTONOMOUS_INTERVAL_SEC=480",
        "HWIDO_AUTONOMOUS_WEB_LEARNING=0",
        "HWIDO_AUTONOMOUS_NEWS_DIGEST=0",
        "HWIDO_BROAD_AUTONOMOUS_LEARNING=0",
        "HWIDO_TRANSLATION_ENGINE=1",
        "HWIDO_TRANSLATION_AUTO=1",
        "HWIDO_TRANSLATION_BATCH_SIZE=6",
        "HWIDO_EMBED_REALTIME_ON_INGEST=0",
        "HWIDO_EMBED_PULSE_WITH_LEARNING=0",
        "HWIDO_EMBED_PARALLEL_WITH_LEARNING=0",
        "HWIDO_AUTO_RECOVERY_PDF=0",
        "HWIDO_EVOLUTION_ENGINE=0",
        "HWIDO_DEFER_HEAVY_SEC=900",
        "",
    ]
    OVERRIDES.parent.mkdir(parents=True, exist_ok=True)
    OVERRIDES.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    _configure_stdio_utf8()
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    _write_overrides()
    try:
        from hwido_runtime_env import load_runtime_overrides
        from hwido_learning_policy import apply_learning_focus_policy
        from hwido_kernel import MemoryManager

        load_runtime_overrides()
        mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
        report = apply_learning_focus_policy(mm)
        try:
            from hwido_system_load import set_defer_heavy_learning

            set_defer_heavy_learning(mm, seconds=300.0, reason="learning_focus_boot")
        except Exception:
            pass
    except Exception as e:
        print(f"[WARN] {e}")
        return 1

    print("=== HWIDO 학습 집중 모드 ===")
    print(f"  overrides: {OVERRIDES}")
    for line in report.get("env") or []:
        print(f"  {line}")
    print("  · 로컬 PDF+JSON 인제스트 (2파일/48청크/8분)")
    print("  · 번역 자기화 ON · 웹/arXiv/뉴스 자율학습 OFF")
    print("  · 런처 재시작: py hwido_launcher.py")
    print("  · 진행 확인: !pdf진행 | !한국어상태")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
