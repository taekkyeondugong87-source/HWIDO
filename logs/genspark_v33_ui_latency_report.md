# HWIDO v33 — 입력 렉·응답 품질 개선 + Genspark 전달용

**일자:** 2026-05-20  
**환경:** Windows 11, `C:\Project HWIDO`, 런처 `py hwido_launcher.py`  
**보고 목적:** 마스터 HUD 증상(입력 렉, Self-Synth·임베딩폴백, LLM 전멸)에 대한 원인·패치·검증 시나리오

---

## 1. 마스터 증상 (스크린샷·로그 기준)

| 증상 | HUD/로그 신호 | 1차 원인 |
|------|----------------|----------|
| 프롬프트 입력 시 심한 렉 | CPU/RAM 60%+, 자율 OA 학습 로그 동시 진행 | Qt **메인 스레드**에서 FEP DB·대화 fast-path·수백 개 `!` 분기 스캔 후 워커 기동 |
| 답변 불원활 | `엔진: Self-Synth (no LLM)`, Gemini/Groq/OpenRouter 무응답 | API 키/네트워크·Ollama 미기동 → 케스케이드가 Self-Synth·offline_fallback까지 장시간 대기 |
| RAG 품질 저하 | `⚠️ 임베딩폴백` | 런처 프로세스에서 ST(BGE-M3) 미 warm → hashing RAG |

---

## 2. 이번 패치 (v33.0-ui-latency)

### 2.1 입력 렉 — `hwido_main.py`

- **FEP `record_prediction_error`**, **`try_dialogue_fast_path`** 를 메인 스레드에서 제거 → **`AGIWorker.run()`** 선행 처리.
- 일반 대화(`!` 아님)는 **PC/본성 각인/학습상태/중점학습** 처리 후 즉시 **`_start_chat_worker()`** — 600+ 줄 `!` 명령 스캔 생략.
- 워커 기동 시 메인 스레드에서 **`_refresh_hud_status()`·학습 로그** 제거 (입력 직후 UI만 갱신).
- **`HWIDO_POST_INPUT_COOLDOWN_SEC`** 기본 **18초** — 자율 학습·DB 유지보수가 입력 직후 CPU/DB 점유 완화.
- HUD: **`_thinking` 중 `check_cognition_health` 45초 간격**, **`get_learning_domains()` 생략**.

### 2.2 응답 지연 — `hwido_brain.py`

- 클라우드 병렬 발화에 **`HWIDO_CASCADE_CLOUD_BUDGET_SEC`** (기본 20s) — 예산 초과 시 Local/Reasoning/Synth로 조기 폴백.
- 클라우드 키 없을 때 로그: Local/Reasoning/Synth 직행.

### 2.3 짧은 호출 — `hwido_dialogue_router.py`

- **`HWIDO.` / `휘도.`** → 즉시 `"마스터, 여기 있어요..."` (워커 내 fast-path, LLM 미사용).

---

## 3. 마스터가 해야 할 운영 조치 (응답 품질)

1. **`.env` 확인:** `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY` 유효 여부.
2. **로컬 LLM:** `ollama serve` + `HWIDO_LOCAL_LLM=1` (선택).
3. **임베딩:** 런처 재시작 후 HUD에 **`임베딩:ST`** 확인. 별도 warm:
   ```powershell
   cd "C:\Project HWIDO"
   py tools\v326_warm_embeddings.py
   ```
4. **CPU 여유:** 장시간 대화 시 `HWIDO_VERBOSE_AUTONOMOUS_HUD=0`, 자율 주기 `HWIDO_AUTONOMOUS_INTERVAL_SEC=120` 권장.

---

## 4. Genspark 시뮬레이션 체크리스트

### UI·지연 (신규)

| ID | 동작 | 기대 |
|----|------|------|
| **U1** | `HWIDO.` 입력 | 1초 내 짧은 응답, Self-Synth 미표시 |
| **U2** | 일반 질문 1건 | 입력 직후 채팅창 즉시 표시, 메인 UI 프리즈 없음 |
| **U3** | 응답 생성 중 자율 로그 | `[자율 학습] 마스터 응답 중 — 양보` 또는 cooldown 18s 내 학습 미가동 |

### 인지·한국어 (v32.14~v33)

| ID | 동작 | 기대 |
|----|------|------|
| **K1** | `!한국어상태` | `translation\|*` 건수 표시 |
| **K2** | `!번역` / 자연어 "번역 가속" | 큐 처리 로그 |
| **N1** | `뇌격` HUD | Neural Nexus 단계 표시 (`HWIDO_NEURAL_NEXUS=1`) |

### PDF·자연어 (v32.16~17)

| ID | 동작 | 기대 |
|----|------|------|
| **P1** | "pdf 학습 다한거 정리" | `!pdf정리` 매핑, 완료 PDF만 삭제 |
| **P2** | `!pdf학습` | 백그라운드 인제스트, HUD 프리즈 없음 |

### LLM·임베딩

| ID | 동작 | 기대 |
|----|------|------|
| **L1** | API 키 정상 | HUD 엔진 Gemini/Groq/OpenRouter 중 하나 |
| **L2** | 키 전멸 + Ollama off | 20s 내 ReasoningCore 또는 정직 offline 메시지 (45s+ 고정 템플릿 금지) |
| **E1** | warm 후 | `임베딩폴백` 경고 소거, RAG 한국어 단편 회수 |

---

## 5. 자동 검증 (커서)

```powershell
cd "C:\Project HWIDO"
py -m py_compile hwido_main.py hwido_brain.py hwido_dialogue_router.py
py -c "from hwido_dialogue_router import try_dialogue_fast_path; print(try_dialogue_fast_path('HWIDO.', None))"
py tools\v33_completion_report.py
```

---

## 6. 누적 기능 맵 (Genspark 맥락)

| 버전 | 핵심 |
|------|------|
| v32.14~15 | 다국어 학습 + `translation\|*` 한국어 RAG 우선 |
| v32.16 | Neural Nexus 11단계, 마스터 부재 학습 지시 오분류 수정 |
| v32.16b | PDF 학습 완료 후 `local_corpus\pdf` 스윕 삭제 |
| v32.17 | 자연어 → `!` 명령 매핑 |
| v33.0 | 호기심·메타인지·한국어 합성기, 임베딩 기본 ON |
| **v33-ui** | **입력 렉·클라우드 예산·HWIDO. 핑** |

---

## 7. 잔여 리스크

- **API 3종 장기 장애:** Self-Synth 문장은 짧고 직접적일 수 있음 → 키·Ollama 복구가 최우선.
- **임베딩:** warm 스크립트는 **별도 프로세스** — 반드시 **런처와 동일 프로세스**에서 ST 로드 필요.
- **P2 시각화 (`!신경` GIF):** 미구현 — 별도 스프린트.

---

*본 문서는 Genspark·마스터 공동 검증용입니다. 패치 반영 후 **런처 재시작**이 필요합니다.*
