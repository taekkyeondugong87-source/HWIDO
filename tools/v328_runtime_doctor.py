"""v32.8 — 런타임 진단 (Python·torch·임베딩 백엔드 처방)."""
from __future__ import annotations

import json
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _build_diagnose_report() -> dict:
    report = {
        "python_version": sys.version,
        "python_version_tuple": list(sys.version_info[:3]),
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "torch_status": "",
        "torch_version": "",
        "sentence_transformers_status": "",
        "onnxruntime_status": "",
        "sklearn_status": "",
        "embedding_backend": "",
        "recommendation": "",
        "winerror_1114_signature": False,
    }

    try:
        import torch  # type: ignore

        report["torch_status"] = "OK"
        report["torch_version"] = str(torch.__version__)
    except Exception as e:
        report["torch_status"] = f"FAIL: {type(e).__name__}: {e}"
        if "1114" in str(e) or "c10.dll" in str(e):
            report["winerror_1114_signature"] = True

    try:
        import sentence_transformers  # type: ignore  # noqa: F401

        report["sentence_transformers_status"] = "OK"
    except Exception as e:
        report["sentence_transformers_status"] = f"FAIL: {type(e).__name__}: {e}"

    try:
        import onnxruntime  # type: ignore

        report["onnxruntime_status"] = f"OK {onnxruntime.__version__}"
    except Exception as e:
        report["onnxruntime_status"] = f"FAIL: {type(e).__name__}: {e}"

    try:
        import sklearn  # type: ignore

        report["sklearn_status"] = f"OK {sklearn.__version__}"
    except Exception as e:
        report["sklearn_status"] = f"FAIL: {type(e).__name__}: {e}"

    try:
        from hwido_local_embeddings import get_status, probe_local_embed

        probe_local_embed()
        report["embedding_backend"] = get_status().get("backend", "")
    except Exception as e:
        report["embedding_backend"] = f"FAIL: {type(e).__name__}: {e}"

    py = tuple(report["python_version_tuple"])
    if py >= (3, 13):
        torch_ok = report["torch_status"].startswith("OK")
        if torch_ok and report["embedding_backend"] not in {"", "hashing", "(none)"}:
            report["recommendation"] = (
                f"Python {py[0]}.{py[1]} 사용 중이지만 v32.8 폴백 체인이 활성화되어 안전합니다. "
                "현재 torch가 작동 중이라 정상 가동 가능. "
                "안정성 강화를 원하면 scripts/setup_py312_venv.bat 로 Python 3.12 venv 권장."
            )
        else:
            report["recommendation"] = (
                f"Python {py[0]}.{py[1]} + PyTorch 공식 지원 외 환경. "
                "scripts/setup_py312_venv.bat 으로 3.12 venv 구성을 권장. "
                "임시 운영은 ONNX 또는 hashing 폴백으로 지속 가능."
            )
    elif report["winerror_1114_signature"]:
        report["recommendation"] = (
            "WinError 1114 — Visual C++ 2015-2022 x64 재설치 후 "
            "py -m pip install --force-reinstall torch 재시도."
        )
    elif report["torch_status"].startswith("FAIL"):
        report["recommendation"] = (
            "PyTorch import 실패. "
            "py -m pip install --force-reinstall torch 또는 ONNX 폴백 전환."
        )
    elif report["sentence_transformers_status"].startswith("FAIL"):
        report["recommendation"] = (
            "sentence-transformers 미설치. "
            "py -m pip install sentence-transformers"
        )
    else:
        report["recommendation"] = "환경 정상 — 임베딩 백엔드 가동 가능."

    return report


def diagnose(*, quiet: bool = False, save_file: bool = True) -> dict:
    """런타임 진단. quiet=True 시 stdout JSON 생략(부팅 노이즈 방지)."""
    report = _build_diagnose_report()
    if save_file:
        logs_dir = ROOT / "logs"
        logs_dir.mkdir(exist_ok=True)
        (logs_dir / "v328_runtime.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    if not quiet:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


if __name__ == "__main__":
    diagnose()
