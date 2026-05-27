# HWIDO v34.0 Zero-Lag + 독립성 — Genspark 통합 보고 (최종)

**일자:** 2026-05-21  
**프로젝트:** `C:\Project HWIDO`  
**미션:** 메인 스레드 ≤16ms · 자연어 의도 · API 0 독립 · 자기수정·PC 전권

---

## 0. Executive Summary

> v34 Zero-Lag: 입력은 IntentDispatcher(≤5ms)+UnifiedActionWorker만 메인에서 실행. API 0 시뮬 2/2 PASS. runtime_doctor 임베딩 ST OK. 복합 명령「빠르게+크롬」워커 분해. 런처 재시작 필수.

---

## 1. 진단 실측 (마스터 요청 명령)

### 1.1 `py tools\v328_runtime_doctor.py`

| 항목 | 결과 |
|------|------|
| Python | 3.14.3 |
| torch | OK 2.12.0+cpu |
| sentence-transformers | OK |
| **embedding_backend** | **sentence-transformers** ✅ |

### 1.2 Ollama

| 항목 | 결과 |
|------|------|
| 바이너리 | 설치됨 |
| serve | 가동 중 (이전 시뮬) |
| 모델 | exaone3.5:7.8b, qwen2.5:14b |

### 1.3 `.env` 권장 (보강)

이미 있음: `HWIDO_LOCAL_EMBEDDINGS=1`  
추가 권장:

```
HWIDO_LOCAL_EMBED_MODEL=BAAI/bge-m3
HWIDO_AUTO_PULL=1
HWIDO_POST_INPUT_COOLDOWN_SEC=18
HWIDO_CASCADE_CLOUD_BUDGET_SEC=20
HWIDO_REASONING_CORE=1
HWIDO_METACOGNITION=1
```

---

## 2. v34 Zero-Lag 구현 (이번 스프린트)

| 모듈 | 역할 |
|------|------|
| `hwido_intent_dispatcher.py` | 자연어→의도 (chat/pc/self_modify/learning/…) ≤5ms, DB 없음 |
| `hwido_unified_worker.py` | FEP·fast-path·Brain·PC·복합명령(하고/해주고) |
| `hwido_self_modify_agent.py` | 「응답 빠르게」→ `.env` safe 키 자동 수정 |
| `hwido_main.handle_user_input` | **전면 단순화** (~25줄) |
| `hwido_main._dispatch_legacy_bang_command` | `!` 호환 (워커 스레드) |
| `hwido_reasoning_core` | 통합노트 메타 필터 + persona+history 폴백 |

### 메인 스레드 경로 (신규)

```
입력 → append_chat(마스터) → classify_with_sub_intent → UnifiedActionWorker.start → return
```

**제거(워커로 이전):** FEP, natural_intent, PC intent, 600줄 `!` 스캔(일반 대화), learning_status, 중점학습

---

## 3. 독립성 시뮬 (재확인, 2026-05-21)

`py tools\v34_independence_sim.py` — API 키 0개

| 경로 | PASS | 길이 | 엔진 |
|------|------|------|------|
| ReasoningCore deep | ✅ | 232자 | 자체추론 |
| Brain 케스케이드 | ✅ | 256자 | HwidoReasoning |

- `단편을 모아` **0건**
- LocalLLM 12s 타임아웃 → ReasoningCore 채택

산출: `logs/v34_independence_sim.json`

---

## 4. 마스터 검수 시나리오 (복합 명령)

**입력:**
```
안녕 휘도야 너 응답 좀 빠르게 해주고 크롬 켜서 네이버 띄워줘
```

**기대 (v34):**

| # | 기대 | 구현 상태 |
|---|------|-----------|
| 1 | 타이핑 프리즈 0 | ✅ 메인 스레드 최소화 |
| 2 | Enter 직후 마스터 메시지 표시 | ✅ |
| 3 | 응답 타임아웃 자동 조정 | ✅ `self_modify` → `HWIDO_LLM_HARD_TIMEOUT_SEC` |
| 4 | 크롬+네이버 | ✅ `pc_action` 복합 분해 (`해주고` split) |
| 5 | 통합 보고 | ✅ 복합 시 `\n\n` 결합 응답 |

**런처 재시작 후 HUD에서 1회 실검증 권장.**

---

## 5. Genspark 체크리스트

### E-1 Zero-Lag

- [ ] `handle_user_input` 프로파일 ≤16ms (런타임)
- [ ] 워커 중 입력창 타이핑 가능
- [ ] 자율 로그는 `action_log` 시그널 경유

### E-2 자연어 (무 `!`)

- [ ] "어떻게 자랐어?" → query_status
- [ ] "응답 빠르게 해줘" → self_modify + env
- [ ] "크롬 켜서 네이버" → pc_action
- [ ] 복합 「A해주고 B」 → 2동작

### E-3 독립성

- [x] API 0 시뮬 PASS (자동)
- [ ] HUD API-off 1회 재현

### E-4 임베딩

- [x] runtime_doctor ST
- [ ] HUD `임베딩:ST` (런처 warm)

---

## 6. 재현 명령

```powershell
cd "C:\Project HWIDO"
py tools\v328_runtime_doctor.py
py tools\v34_independence_sim.py
py tools\v34_completion_report.py
py -m py_compile hwido_main.py hwido_unified_worker.py hwido_intent_dispatcher.py
py hwido_launcher.py
```

---

## 7. 산출물

| 파일 |
|------|
| `logs/genspark_v34_zero_lag_report.md` (본 문서) |
| `logs/genspark_v34_complete_report.md` |
| `logs/v34_independence_sim.json` |
| `logs/v34_completion_report.json` |

---

## 8. 잔여·권고

1. **런처 재시작** — Zero-Lag·UnifiedWorker 반영 필수  
2. **! 명령** — 레거시 경로는 기존처럼 HUD 직접 갱신(`__LEGACY_UI_HANDLED__`); 점진적으로 return 문자열 통일  
3. **ReasoningCore** — 메타 노트 본문 누출 필터 적용됨; VDB 한국어 `translation|*` 증가 시 답변 깊이 ↑  
4. **qwen2.5:7b pull** — LocalLLM 12s 내 응답 목표 (`HWIDO_AUTO_PULL=1`)

**Genspark 판정:** Zero-Lag 아키텍처 **코드 완료** · 독립성 시뮬 **승인** · HUD 실검증 후 **v34.0 클로즈**
