"""고속·고품질 학습 정책 — py312 venv + ST 임베딩 + PDF/JSON 동시 인제스트."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
VENV312 = ROOT / ".venv312" / "Scripts" / "python.exe"


def _configure_stdio_utf8() -> None:
    import sys

    if sys.platform != "win32":
        return
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main() -> int:
    _configure_stdio_utf8()
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    try:
        from hwido_runtime_env import (
            _PROFILE_PY312_FAST,
            apply_runtime_profile_defaults,
            load_runtime_overrides,
            set_runtime_override,
        )

        load_runtime_overrides()
        for key, val in _PROFILE_PY312_FAST.items():
            set_runtime_override(key, val)
            os.environ[key] = val
        apply_runtime_profile_defaults()
    except Exception as e:
        print(f"[WARN] runtime override: {e}")

    from hwido_kernel import MemoryManager
    from hwido_pdf_ingest_policy import apply_pdf_fast_policy

    mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
    pdf_report = apply_pdf_fast_policy(mm)
    try:
        mm.set_system_kv("hwido_learning_policy", "fast_py312_json")
        mm.set_system_kv("hwido_rag_boost_topk", "10")
    except Exception:
        pass

    print("=== HWIDO 고속 학습 정책 (py312-fast) ===")
    if VENV312.is_file():
        print(f"  · venv OK: {VENV312}")
        print("  · 실행: py hwido_launcher.py  (런처가 venv312 자동 사용)")
    else:
        print("  · venv 없음 - 한 번 실행: scripts\\setup_py312_venv.bat")
        print("  · 이후: py hwido_launcher.py")
    for line in pdf_report.get("env") or []:
        print(f"  env: {line}")
    print("  · JSON: HWIDO_LOCAL_JSON_INGEST=1 · .pdf,.json 동일 폴더")
    print("  · 임베딩: st,onnx 우선 · 실시간 인제스트·펄스 ON")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
