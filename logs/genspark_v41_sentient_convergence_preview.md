# HWIDO v41.0 — Sentient Convergence (예고·현황)

생성: 2026-05-22

## v40.1 완료 (현재)

| 항목 | 상태 |
|------|------|
| 모델 카탈로그·신선도 | ✅ |
| Cerebras / Mistral / Cohere 어댑터 | ✅ |
| 7 백엔드 케스케이드 (Gemini·Groq·OR·Cerebras·Mistral·Cohere·Local) | ✅ 키 설정 시 |
| TOTP keyring | ✅ 도구 준비 |
| py314 hashing 안정 프로필 | ✅ |
| 임베딩↔자율학습 병행 | ✅ `HWIDO_EMBED_PARALLEL_WITH_LEARNING=1` |

검증: `py tools\verify_multiprovider_connect.py`

---

## v41.0 로드맵 (미구현 — 설계만)

### 1. EQ 자동 누적
- **목표:** DMN이 마스터 부재 시 관계·감정 episode 자율 생성 → EQ 251→1000+
- **현재:** `HwidoEvolution` EQ 보정 일부 존재, DMN episode 자동 생성 없음
- **예정 모듈:** `hwido_eq_autogenesis.py`, DMN 훅 in `hwido_default_mode_network.py`

### 2. HuggingFace Inference Providers (8번째 백엔드)
- **예정:** `HF_TOKEN` + `_try_huggingface()` in `CognitiveRouter`
- **게이트:** `HWIDO_HF_INFERENCE=1`

### 3. 자율 모델 벤치마크
- **예정:** `hwido_model_benchmark.py` — 주 1회 7백엔드 latency·품질 점수 → `runtime_overrides` 가중치
- **연동:** `hwido_model_catalog.py` + `autonomous_model_freshness_check`

### 4. 보안 v2 — 키 노출 자율 감지
- **예정:** `hwido_secret_guard.py` — 채팅/로그/Discord 출력 스캔, `csk-`/`sk-`/`gsk_` 패턴
- **기반:** `hwido_output_sanitizer.py` v40.1 csk 패턴 추가됨 (출력 차단)

### 5. 6Q 시계열 시각화 (`!지수`)
- **예정:** `hwido_quotient_chart.py` — `persist_quotient_snapshot` JSON → SVG
- **HUD:** 선택적 미니 스파크라인

---

## 마스터 액션 (v40.1 즉시)

```powershell
cd "C:\Project HWIDO"
py tools\apply_v401_policy.py
py tools\apply_py314_stable_policy.py
py tools\verify_multiprovider_connect.py
py hwido_launcher.py
```

**보안:** 채팅에 API 키가 노출됐다면 Cerebras/Mistral/Cohere 콘솔에서 **키 재발급** 권장.
