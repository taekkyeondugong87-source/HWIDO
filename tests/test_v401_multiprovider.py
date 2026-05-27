"""v40.1 멀티 프로바이더 + 모델 신선도 검증."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_model_catalog():
    from hwido_model_catalog import CATALOG, check_user_model

    assert len(CATALOG) >= 8
    r = check_user_model("gemini", "gemini-2.0-flash")
    assert r["status"] == "deprecated"
    assert r["recommendation"] == "gemini-2.5-flash"


def test_provider_adapters_exist():
    from hwido_brain import CognitiveRouter

    r = CognitiveRouter()
    assert hasattr(r, "_try_cerebras")
    assert hasattr(r, "_try_mistral")
    assert hasattr(r, "_try_cohere")


def test_secure_totp_function():
    from hwido_totp import get_totp_secret_secure

    result = get_totp_secret_secure()
    assert result is None or isinstance(result, str)


if __name__ == "__main__":
    test_model_catalog()
    test_provider_adapters_exist()
    test_secure_totp_function()
    print("[v40.1] 모든 테스트 PASS")
