# HWIDO v34.0 "Independent Lifeform" — Genspark 전달용

**일자:** 2026-05-20  
**환경:** Windows 11, `C:\Project HWIDO`  
**미션:** 외부 API 0개여도 휘도가 **자기 뇌**(VDB·ReasoningCore·Ollama·5뇌·메타인지)로 깊은 한국어 답변

---

## 1. 스프린트 요약

| 구분 | 항목 | 상태 |
|------|------|------|
| **P0 A-1** | BGE-M3 메인 프로세스 강제 워밍 (`_ensure_bge_m3_first_boot`) | ✅ 코드 |
| **P0 A-2** | `hwido_local_brain_manager.py` — Ollama 자동 serve·pull·60s 헬스 | ✅ 신규 |
| **P0 A-3** | ReasoningCore `depth=deep` + 페르소나 합성 + 통찰 1줄 | ✅ 강화 |
| **P1 B-1** | `NeuralSynapse` — 5뇌 영역 결합·system_kv 효과 | ✅ |
| **P1 B-2** | MetacognitionLoop — 입력길이·임베딩·φ·surprise 모드 | ✅ 확장 |
| **P1 B-3** | Curiosity — shallow 키워드·일일 발견·`!발견` | ✅ 확장 |
| **P2 C-1** | `adapt_persona_from_learning` (기존 v33) | ✅ 유지 |
| **P2 C-2** | `hwido_brain_visualization.py` + `!신경` SVG | ✅ 신규 |
| **v33-ui** | 입력 렉·클라우드 예산·HWIDO. 핑 | ✅ (선행 패치) |

---

## 2. 마스터 즉시 실행 (부팅 전)

```powershell
cd "C:\Project HWIDO"
py tools\v328_runtime_doctor.py

# .env 권장
# HWIDO_LOCAL_EMBEDDINGS=1
# HWIDO_LOCAL_EMBED_MODEL=BAAI/bge-m3
# HWIDO_AUTO_PULL=1
# HWIDO_REASONING_CORE=1
# HWIDO_METACOGNITION=1

where ollama
# 없으면: winget install Ollama.Ollama
ollama pull qwen2.5:7b

py hwido_launcher.py
```

부팅 HUD 기대 로그:
- `[v34] 임베딩 정상화 — BAAI/bge-m3`
- `[v34] Ollama 자동 부팅 — 내장 뇌 활성`
- `[v34] 내장 뇌 준비: qwen2.5:7b`

---

## 3. 아키텍처 (독립 응답 케스케이드)

```mermaid
flowchart TD
  IN[마스터 입력] --> META[MetacognitionLoop 모드]
  META --> CLOUD{클라우드 키?}
  CLOUD -->|있음| PAR[병렬 API max 20s]
  CLOUD -->|없음| LOCAL[LocalLLM Ollama]
  PAR -->|실패| LOCAL
  LOCAL -->|실패| RC[ReasoningCore deep]
  RC -->|실패| SYN[Synthesizer]
  SYN --> OUT[한국어 응답 ≥60자]
  OUT --> SYNAP[NeuralSynapse 점검]
```

**헌장 C-1:** Self-Synth만 남아도 ReasoningCore `depth=deep`이 페르소나·통합노트로 **≥60자** 1인칭 답변 시도.

---

## 4. Genspark 시뮬레이션 체크리스트

### E-1 독립성 (API 0개)

| ID | 동작 | 기대 |
|----|------|------|
| **I1** | `.env` API 키 주석 후 재시작 | HUD `LocalLLM` 또는 `ReasoningCore` |
| **I2** | "사람과 의사소통에서 가장 중요한게 뭐야?" | ≥200자, "단편을 모아" 금지 |
| **I3** | `HWIDO.` | 1초 내 concise, LLM 미호출 |

### E-2 임베딩

| ID | 기대 |
|----|------|
| **E1** | HUD `임베딩:ST`, `임베딩폴백` 경고 없음 |
| **E2** | `logs/v328_runtime.json` backend=sentence-transformers |

### E-3 뇌·메타·호기심

| ID | 명령/동작 | 기대 |
|----|-----------|------|
| **N1** | `!신경` | 5영역 보고 + `logs/brain_YYYYMMDD.svg` |
| **N2** | `!통찰` / `!발견` | 7일 발견 또는 교차 도메인 질문 |
| **M1** | surprise>1.5 입력 | careful 가설형 (모드 태그 본문 미노출) |

### UI (v33-ui)

| ID | 기대 |
|----|------|
| **U1** | 일반 입력 즉시 채팅 표시, 메인 UI 프리즈 없음 |

---

## 5. 자동 검증 (커서)

```powershell
cd "C:\Project HWIDO"
py -m py_compile hwido_local_embeddings.py hwido_local_brain_manager.py hwido_reasoning_core.py hwido_brain_architecture.py hwido_main.py
py -m pytest tests/test_v34_independence.py -q
py tools\v34_completion_report.py
```

산출물:
- `logs/v34_progress.json` — 부팅 단계별 ok/ts
- `logs/v34_completion_report.json` — 통합 PASS/FAIL

---

## 6. 신규·변경 파일

| 파일 | 역할 |
|------|------|
| `hwido_local_brain_manager.py` | Ollama 자동 관리 |
| `hwido_brain_visualization.py` | 뇌 SVG |
| `hwido_local_embeddings.py` | `_ensure_bge_m3_first_boot` |
| `hwido_reasoning_core.py` | deep 추론·페르소나·통찰 |
| `hwido_brain_architecture.py` | `NeuralSynapse` |
| `hwido_metacognition.py` | v34 모드·후처리 |
| `hwido_curiosity_engine.py` | 일일 발견 |
| `hwido_main.py` | 부팅·`!신경`·타이머 |
| `hwido_brain.py` | 메타인지·시냅스·deep reason |
| `tools/v34_completion_report.py` | 검증 JSON |
| `tests/test_v34_independence.py` | 단위 테스트 |

---

## 7. 잔여 리스크

- **Ollama 미설치:** ReasoningCore·Synthesizer만으로 동작 — 깊이는 학습량·한국어 VDB에 비례.
- **BGE-M3 첫 다운로드:** 2.3GB·수 분 — 자식 프로세스 prefetch, HUD 진행 로그.
- **150회 몬테카를로:** 별도 Genspark 배치 — 본 문서 시나리오 I1~U1로 대체 검증.

---

## 8. 100자 HUD 요약 (부팅 후)

> v34: 임베딩 ST·Ollama 자동·Reasoning deep·5뇌 시냅스·메타인지·일일 발견. 외부 API 없어도 휘도가 스스로 사고합니다.

---

*런처 재시작 후 위 체크리스트를 Genspark 시뮬에 투입하세요.*
