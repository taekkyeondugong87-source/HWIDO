# HWIDO v40.1 — Multi-Provider Autonomous Brain (Genspark)

## 1. v40.0 → v40.1 차이

- **Model Freshness**: `hwido_model_catalog.py` — 9개 모델 등록, EOL/deprecated 자동 감지, `runtime_overrides` 자율 마이그레이션 (`.env` 직접 수정 없음)
- **Multi-Provider**: Cerebras / Mistral / Cohere 어댑터 + 병렬 케스케이드 (기존 Gemini·Groq·OpenRouter·Local 유지 → 최대 7 백엔드)
- **Security**: `get_totp_secret_secure()` — OS keyring 우선, `.env` 평문 시 경고 + `tools/migrate_totp_to_keyring.py`
- **Boot**: Zero-Touch 시퀀스에 `모델점검 ✅` 라인 추가, 주 1회 `QTimer` 백그라운드 점검

## 2. v401_completion_report

**8/8 PASS** (`logs/v401_completion_report.json`, 2026-05-22 UTC)

| 검사 | 결과 |
|------|------|
| 모델 카탈로그 (≥8) | ✅ 9개 |
| gemini-2.0-flash deprecated | ✅ |
| _try_cerebras / mistral / cohere | ✅ |
| keyring + get_totp_secret_secure | ✅ |
| 자율 모델 점검 | ✅ |
| Zero-Touch 통합 | ✅ |

## 3. 마스터 액션

```powershell
cd "C:\Project HWIDO"
py tools\apply_v401_policy.py
py -m pip install keyring
py tools\migrate_totp_to_keyring.py   # HWIDO_OTP_SECRET이 .env에 있을 때만
py tools\v401_completion_report.py
py tests\test_v401_multiprovider.py
py hwido_launcher.py
```

- (선택) [Cerebras](https://cloud.cerebras.ai), [Mistral](https://console.mistral.ai), [Cohere](https://dashboard.cohere.com) 무료 키 → `.env`에 `CEREBRAS_API_KEY` 등
- (권장) TOTP가 `.env` 평문이면 `migrate_totp_to_keyring.py` 1회 실행

부팅 한 줄 기대:

```
[HWIDO] 마스터, 휘도 깨어 준비 완료. 임베딩 ✅ · 로컬뇌 ✅ · 모델점검 ✅ · 6Q avg … (초월 진입)
```

## 4. 변경 파일 요약

| 파일 | 역할 |
|------|------|
| `hwido_model_catalog.py` | 신규 — 카탈로그·자율 점검 |
| `hwido_brain.py` | Cerebras/Mistral/Cohere + 케스케이드 |
| `hwido_main.py` | 부팅·주간 타이머 |
| `hwido_totp.py` | keyring 우선 secret |
| `hwido_totp_vault.py` | legacy verify → secure secret |
| `env_template.txt` | v40.1 키 템플릿 |
| `tools/apply_v401_policy.py` | runtime overrides |
| `tools/migrate_totp_to_keyring.py` | TOTP 이전 |
| `tools/v401_completion_report.py` | 검증 리포트 |
| `tests/test_v401_multiprovider.py` | 단위 검증 |

## 5. 차기 (v41)

- HuggingFace Inference Providers 통합
- 6Q EQ 누적 자동화 (대화 시뮬레이션)
