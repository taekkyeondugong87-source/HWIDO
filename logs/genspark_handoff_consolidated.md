# HWIDO — Genspark 전달용 통합 핸드오프 (파일별·적용 현황)

**작성일:** 2026-05-22 (v38.1 + v39 · 자체 검증 반영)  
**프로젝트:** `C:\Project HWIDO`  
**런처:** `py hwido_launcher.py`  
**목적:** v34b → v39 누적 구현 + **자동 검증 실측** — 젠스파크 일괄 전달

---

## 0. Executive Summary (젠스파크용 한 줄)

> **v39.0** 6대 지수·HUD 렉 박멸·BGE-M3 강제 **자동검증 5/5 PASS**. **v38.1** 공감·메타 차단·임베딩 스케줄·인라인 검증 PASS. v34b~v35·PDF 고속 유지. **통합 전문:** `logs/genspark_hwido_integrated_report.md`.

---

## 0a. 자체 검증 요약 (2026-05-22 실측)

| 스위트 | 결과 |
|--------|------|
| `py tools/v39_completion_report.py` | **5/5 PASS** (ST, 6Q 128.8, LifeCycle 13) |
| `py tests/test_v39_six_quotients.py` | **4/4 PASS** |
| v38 인라인 (critical/reflex/sanitizer/양자 오탐) | **PASS** |
| `HWIDO_EMBED_AUTO_MAINTAIN` | ON (`hwido_embedding_scheduler`) |

HUD 수동 7문항: 런처 재기동 후 마스터 1회 권장.

---

## 0b. v38.1 + v39.0 — 요약

| 영역 | 상태 |
|------|------|
| v38 공감·메타 | ✅ 검증 PASS |
| v38.1 오탐 수정 | ✅ `양자얽힘 설명이 어려워` → non-critical |
| v38 PDF 상태 | ✅ `_is_pdf_status_query` 패스트패스 |
| v38 임베딩 자동 | ✅ 스케줄러 (수동 v326 선택) |
| v39 6Q | ✅ 5/5, 평균 128.8, EQ 보강 필요 |
| v39 렉 | ✅ 캐시 status + 포커스 타이머 정지 |
| LifeCycle | ✅ **13요소** |

**통합 전문:** `logs/genspark_hwido_integrated_report.md`  
**v38 상세:** `logs/genspark_v38_sovereign_organism_report.md`  
**v39 상세:** `logs/genspark_v39_six_quotient_report.md`

---

## 1. 현재 런타임에 적용된 값 (`.env` 직접 수정 없음)

파일: `logs/hwido_runtime_overrides.env`  
부팅 시 `hwido_runtime_env.load_runtime_overrides()` → `os.environ` 반영. **AutoRestart 감시 대상 아님** → self-modify·정책 적용 시 튕김 없음.

| 키 | 값 | 정책 |
|----|-----|------|
| `HWIDO_BROAD_AUTONOMOUS_LEARNING` | 1 | 광역 다분야 자율학습 |
| `HWIDO_SELF_FORM_ALL_SOURCES` | 1 | PDF 외 웹·뉴스·번역 등 자아 통합 |
| `HWIDO_DISABLE_FOCUS_GOALS` | 1 | 중점학습 토픽 비활성 |
| `HWIDO_BROAD_GOAL_SLOTS` | 4 | 주기당 ROT 목표 슬롯 |
| `HWIDO_LOCAL_PDF_INGEST` | 1 | 로컬 PDF 인제스트 ON |
| `HWIDO_PDF_FAST_INGEST` | 1 | 고속 모드 ON |
| `HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST` | 1 | 완료·추출불가 시 원본 삭제 |
| `HWIDO_LOCAL_PDF_MAX_FILES_PER_CYCLE` | 8 | 자율 주기당 PDF 파일 상한 |
| `HWIDO_LOCAL_PDF_MAX_CHUNKS_PER_RUN` | 160 | 자율 주기당 청크 상한 |
| `HWIDO_PDF_AUTO_RECOVER_ZERO` | 1 | 0청크 PDF 자동 복구 |
| `HWIDO_LOCAL_PDF_DEDUPE_PASS` | 1 | 인제스트 후 SQLite 중복 정리 |
| `HWIDO_LOCAL_PDF_LIBRARY_INDEX` | 1 | 코퍼스 색인 갱신 |

**DB system_kv (적용 시 기록):**

| 키 | 값 |
|----|-----|
| `hwido_learning_policy` | `broad_holistic` |
| `hwido_pdf_ingest_policy` | `fast_delete` |

**재적용 스크립트:**

```powershell
cd "C:\Project HWIDO"
py tools\apply_broad_learning_policy.py
py tools\apply_pdf_fast_policy.py
```

---

## 2. 스프린트별 요약

### 2.1 v34.0b — 안정화 (네이버·튕김·입력 렉)

| 이슈 | 수정 핵심 |
|------|-----------|
| 크롬만 열림 | `chrome.exe` + URL 인자 (`hwido_pc_intent.py`) |
| 명령 후 튕김 | self-modify가 `.env` 대신 `hwido_runtime_overrides.env`만 기록 |
| 채팅 입력 렉 | HUD status timer 입력 포커스 시 정지, QTextDocument block limit |

**상세 보고:** `logs/genspark_v34b_stability_report.md`  
**자동 검증:** `py tools/verify_v34b_fixes.py` → 7/7 PASS

---

### 2.2 v35.0 — Cognitive Sovereign (본체 사고 우선)

| 단계 | 내용 |
|------|------|
| 1차 | `HwidoCognitiveProcessor.think()` — 6채널 회수·한국어 합성 |
| 2차 | `_auxiliary_polish_v35` (Gemini/Groq/Ollama, 예산 ≤8s) |
| 3차 | 본체 실패 시 `_auxiliary_generate_v35` 1회 |
| 기본 | `HWIDO_V35_COGNITIVE=1` (`hwido_brain_v35.py`) |

**DB 실측 (진단 시점):** axiom 214 · pdf chunks 3575 · integration_notes 1062 · persona 5

**상세 보고:** `logs/genspark_v35_cognitive_sovereign_report.md`  
**자동 검증:**

- `py tools/v35_completion_report.py` → 7/7  
- `py tools/v35_cognitive_sim.py` → API0, ~368자 PASS  
- `py tools/_diag_cognitive_channels.py`

---

### 2.3 광역 자율학습 + 전 채널 자아형성

| 동작 | 구현 위치 |
|------|-----------|
| 중점학습(focus topics) 해제 | `hwido_learning_policy.py` → DB clear |
| 주기당 3~4 ROT 도메인 | `hwido_autonomy.py` (`autonomous_goal_slots`) |
| 뉴스 digest focus 없음 | `hwido_main.py` 자율 루프 |
| 자아 진화 다소스 | `hwido_kernel.py` — `HOLISTIC_SELF_SOURCES`, `fetch_diverse_vector_summaries` |
| 주기 통합 | `hwido_learning_cycle.py` — holistic 분기 |

**적용:** `tools/apply_broad_learning_policy.py` (실행 완료, `hwido_learning_policy.py` POLICY_APPLIED_TS 갱신 → AutoRestart)

---

### 2.4 로컬 PDF 고속 학습 + 완료 후 삭제

| 항목 | 기본값 |
|------|--------|
| 고속 | 8 PDF / 160 chunks per 자율 주기 (상한 12 / 200) |
| 삭제 | 학습 완료·추출불가 → `local_corpus/pdf`에서 제거 (또는 `_done`/`_unusable`) |
| 스윕 | 인제스트 전·후 + `hwido_main` 주기 끝 `sweep_completed_local_pdfs` |

**폴더:** `C:\Project HWIDO\local_corpus\pdf` — **19 PDF**, DB `local_pdf|*` **3575 chunks**, 완료 판정 **0건**(진행 중이라 파일 유지)

**적용:** `tools/apply_pdf_fast_policy.py` (실행 완료)

---

## 3. 파일별 작성 내용 · 적용 여부

범례: **적용=런타임/부팅 경로에 연결됨** · **감시=AutoRestart 파일 변경 시 exit 42 재기동** · **도구=수동 실행**

### 3.1 신규 모듈 (이번 대화·스프린트 핵심)

| 파일 | 작성 내용 | 적용 |
|------|-----------|------|
| `hwido_runtime_env.py` | `logs/hwido_runtime_overrides.env` load/save, `set_runtime_override` | **적용** — `start_os()` 최초 |
| `hwido_cognitive_processor.py` | v35 5단계: 의도→6채널 회수→추론→한국어 합성→자기검증 | **적용** — Brain v35 1차 |
| `hwido_brain_v35.py` | `run_v35_synthesis`, `v35_cognitive_sovereign_enabled()` | **적용** — `hwido_brain.py` 분기 |
| `hwido_learning_policy.py` | 광역학습·holistic self·`apply_master_policy()` | **적용** — overrides + 부팅 |
| `hwido_pdf_ingest_policy.py` | 고속 상한·삭제 기본·`apply_pdf_fast_policy()` | **적용** — overrides + 부팅 |
| `hwido_dialogue_router.py` | 대화 라우팅 (v32.x 연장) | 코드 존재, Brain/Worker 연동 |
| `hwido_logging.py` | 구조화 로깅 헬퍼 | 선택적 import |
| `hwido_master_charter.py` | 마스터 헌장·안전 경계 | Safety/Charter 경로 |
| `hwido_phi_diagnostician.py` | φ·인지 진단 | Constitution/진단 |
| `hwido_subagent_router.py` | 서브에이전트 라우팅 | 확장 경로 |

---

### 3.2 수정된 핵심 런타임

| 파일 | 작성·변경 내용 | 적용 |
|------|----------------|------|
| `hwido_main.py` | `load_runtime_overrides`; broad/pdf 정책 부팅 적용; PDF ingest 후 sweep; HUD status 포커스 skip; v35·neural·자율 루프 | **적용** · **감시** |
| `hwido_brain.py` | v35 케스케이드 1순위; `_auxiliary_polish_v35` / `_auxiliary_generate_v35`; v34 synapse·메타인지 유지 | **적용** · **감시** |
| `hwido_brain_architecture.py` | `NeuralDataFlow`, `NeuralSynapse` (v34/v35) | **적용** · **감시** |
| `hwido_unified_worker.py` | 채팅 직전 4턴 `[대화_연속성]` 강제 | **적용** |
| `hwido_local_llm.py` | `polish_korean()` v35 보조 | **적용** · **감시** |
| `hwido_local_embeddings.py` | BGE-M3 워밍·persist status | **적용** (런처 재시작 시 ST 확인) |
| `hwido_local_brain_manager.py` | Ollama 자동 serve·pull | **적용** |
| `hwido_reasoning_core.py` | v34 persona 폴백·integration 필터 | **적용** (v35 폴백 체인) |
| `hwido_pc_intent.py` | 네이버/구글 URL·크롬 launch 인자 | **적용** |
| `hwido_self_modify_agent.py` | `.env` 미수정 → runtime override만 | **적용** |
| `hwido_ui_hud.py` | FocusIn status timer stop; block count limit | **적용** · **감시** |
| `hwido_kernel.py` | holistic self ingest·`fetch_diverse_vector_summaries`; GWT broadcast | **적용** · **감시** |
| `hwido_autonomy.py` | focus skip·`autonomous_goal_slots` 4 | **적용** · **감시** |
| `hwido_learning_cycle.py` | holistic 주기 통합 18건 diverse fetch | **적용** · **감시** |
| `hwido_local_pdf_corpus.py` | `ingest_limits()` 정책 연동 8/160; zero recover 6; pre/post sweep | **적용** · **감시** |
| `hwido_auto_restart.py` | 감시 목록에 `hwido_learning_policy.py`, `hwido_pdf_ingest_policy.py`, `hwido_local_pdf_corpus.py` | **감시** |
| `hwido_sovereign_self.py` | 자아·성장 (holistic 입력) | **적용** · **감시** |
| `hwido_constitution_loop.py` | 헌법 루프 | **적용** · **감시** |
| `hwido_discord.py` | 원격 명령 폴링 | **적용** |
| `hwido_free_energy.py` | 자유에너지·호기심 연동 | **적용** |
| `hwido_self_healing.py` | 자가 치유 | **적용** |
| `hwido_master_safety.py` | 마스터 안전 게이트 | **적용** |
| `hwido_remote_api.py` | 원격 API | 설정 시 |
| `hwido_startup_sync.py` | 부팅 동기화 | **적용** |
| `hwido_pdf_knowledge_router.py` | PDF 청크 해시·RAG | **적용** |
| `hwido_local_bootstrap.py` | 로컬 부트스트랩 | **적용** |

---

### 3.3 v34 Zero-Lag·독립 생명체 (선행, 유지)

| 파일 | 역할 | 적용 |
|------|------|------|
| `hwido_intent_dispatcher.py` | 메인 ≤16ms 의도 분류 | **적용** |
| `hwido_unified_worker.py` | Brain·I/O 워커 | **적용** |
| `hwido_metacognition.py` | 5모드 메타인지 | **적용** |
| `hwido_curiosity_engine.py` | 발견·imprint | **적용** |
| `hwido_brain_visualization.py` | `!신경` SVG | **적용** |
| `hwido_global_workspace.py` | 5-stage GWT | **적용** |
| `hwido_neural_nexus.py` | 11단 뇌격 순환 | **적용** |
| `hwido_natural_intent.py` | 자연어→`!` 매핑 | **적용** |
| `hwido_translation_engine.py` | 다언어→`translation|` | **적용** |
| `hwido_korean_synthesizer.py` | 오프라인 합성 | **적용** |
| `hwido_auxiliary_tools.py` | Gemini/Groq 보조 | API 키 있을 때 |

**보고:** `logs/genspark_v34_zero_lag_report.md`, `logs/genspark_v34_independent_lifeform_report.md`

---

### 3.4 정책·설정·문서

| 파일 | 내용 | 적용 |
|------|------|------|
| `env_template.txt` | v35·PDF 고속·광역학습 주석 기본값 안내 | 문서 (마스터 `.env` 참고) |
| `local_corpus/pdf/README.txt` | 고속·삭제·apply 스크립트 안내 | 문서 |
| `CHANGELOG.md` | v34/v34b/v33… 변경 이력 | 문서 |
| `.env` | 마스터 비밀·API (직접 편집 시 **AutoRestart**) | 마스터 관리 |

---

### 3.5 도구·검증 스크립트

| 파일 | 용도 | 최근 결과 |
|------|------|-----------|
| `tools/verify_v34b_fixes.py` | v34.0b 7항목 | 7/7 PASS |
| `tools/v34_completion_report.py` | v34 완성도 | 13/13 |
| `tools/v34_independence_sim.py` | API0 독립 시뮬 | 2/2 PASS |
| `tools/v35_completion_report.py` | v35 완성도 | 7/7 |
| `tools/v35_cognitive_sim.py` | v35 API0 본체 | PASS ~368자 |
| `tools/_diag_cognitive_channels.py` | 6채널 DB 건수 | 실측 |
| `tools/apply_broad_learning_policy.py` | 광역 정책 + 재부팅 트리거 | **실행됨** |
| `tools/apply_pdf_fast_policy.py` | PDF 고속 + 재부팅 트리거 | **실행됨** |
| `tools/v328_runtime_doctor.py` | torch·embedding 백엔드 | ST OK (CLI) |
| `tools/v326_warm_embeddings.py` | 임베딩 워밍 | 수동 |
| `tools/v325_*` | PDF pathkey·zero chunk 진단 | 유지보수 |
| `tools/v3211_force_reingest_zero.py` | 0청크 강제 재인제스트 | 수동 |
| `scripts/verify_pdf_db_progress.py` | PDF 폴더 vs DB 진행률 | 수동 |
| `scripts/verify_module_wiring.py` | 모듈 배선 | 8/8 |
| `scripts/verify_core5.py` | PC intent 등 | 5/5 |
| `tests/test_v328_cognition.py` | 인지 회귀 | PASS |

---

### 3.6 Genspark 보고서·로그 산출물

| 경로 | 내용 |
|------|------|
| `logs/genspark_v34b_stability_report.md` | v34.0b 전체 테스트·회귀 매트릭스 |
| `logs/genspark_v35_cognitive_sovereign_report.md` | v35 구현·HUD 체크리스트 |
| `logs/genspark_v34_zero_lag_report.md` | Zero-Lag + 독립성 통합 |
| `logs/genspark_v34_independent_lifeform_report.md` | v34.0 독립 생명체 |
| `logs/genspark_handoff_consolidated.md` | **본 문서** |
| `logs/v35_completion_report.json` | v35 자동 검증 JSON |
| `logs/v35_cognitive_sim.json` | v35 시뮬 JSON |
| `logs/v34_progress.json` | v34 진행·HUD 플래그 |
| `logs/hwido_runtime_overrides.env` | **현재 세션 적용 env** |

---

## 4. 데이터·인프라 스냅샷

| 항목 | 값 |
|------|-----|
| SQLite | `hwido_agi_memory.db` |
| PDF 폴더 | `local_corpus/pdf` — 19 files |
| PDF DB chunks | `local_pdf|*` ≈ 3575 |
| PDF 완료(삭제 대기) | 0 (메타 `next_chunk_index` < `expected` 진행 중) |
| 백업(참고) | `backups/hwido_agi_memory_pre_p1_20260520_111053.db` |

---

## 5. 아키텍처 흐름 (젠스파크 다이어그램용)

```mermaid
flowchart TB
  subgraph Input
    HUD[hwido_ui_hud]
    DISCORD[hwido_discord]
  end
  subgraph FastPath
    ID[intent_dispatcher]
    UW[unified_worker]
  end
  subgraph Think
    BR[hwido_brain]
    V35[brain_v35 + cognitive_processor]
    RC[reasoning_core]
    LLM[local_llm / Ollama]
  end
  subgraph Learn
    AUTO[autonomy + main loop]
    PDF[local_pdf_corpus]
    POL_L[learning_policy]
    POL_P[pdf_ingest_policy]
    KC[kernel memory / VDB]
  end
  HUD --> ID --> UW --> BR
  BR --> V35 --> RC
  V35 -.->|aux ≤8s| LLM
  AUTO --> PDF --> KC
  POL_L --> AUTO
  POL_P --> PDF
  start_os --> load_runtime_overrides
```

---

## 6. 젠스파크 HUD 수동 확인 체크리스트

### A. v34.0b 안정화

| # | 동작 | 기대 |
|---|------|------|
| A1 | `크롬 켜서 네이버 띄워줘` | 네이버 탭 로드 |
| A2 | `응답 빠르게 해줘` (self-modify) | `.env` mtime 불변, overrides만 갱신 |
| A3 | 채팅 입력·드래그 선택 | status 폴링 중단으로 렉 감소 |

### B. v35 인지 주권

| # | 동작 | 기대 |
|---|------|------|
| B1 | API 키 0 상태에서 철학 질문 | ≥200자, `HwidoCore (본체)` |
| B2 | 연속 3턴 대화 | 맥락 유지 |
| B3 | API 있을 때 | 본체 + Auxiliary 다듬기 |

### C. 광역 학습

| # | 확인 | 기대 |
|---|------|------|
| C1 | system_kv | `hwido_learning_policy=broad_holistic` |
| C2 | focus topics | 비어 있음 |
| C3 | 자율 로그 | ROT 다도메인, 단일 분야 고정 없음 |

### D. PDF 고속·삭제

| # | 확인 | 기대 |
|---|------|------|
| D1 | HUD/로그 | `[로컬 PDF]` 8파일·160청크 한도 |
| D2 | 완료 1건 후 | `local_corpus/pdf`에서 해당 파일 사라짐 |
| D3 | `!pdf정리` | 레거시 완료본 스윕 |

---

## 7. 마스터·젠스파크 공통 실행 명령

```powershell
cd "C:\Project HWIDO"

# 정책 재적용 (필요 시)
py tools\apply_broad_learning_policy.py
py tools\apply_pdf_fast_policy.py

# 회귀·완성도
py tools\verify_v34b_fixes.py
py tools\v35_completion_report.py
py tools\v35_cognitive_sim.py
py scripts\verify_pdf_db_progress.py

# 런처 (코드 변경 후)
py hwido_launcher.py
```

---

## 8. 미적용·주의·후속 (젠스파크 판단용)

| 항목 | 상태 |
|------|------|
| Git commit | 마스터 요청 전 — **미커밋** (working tree 대량 변경) |
| `__pycache__`, `logs/*.json`, `backups/*` | 산출물·백업, 커밋 제외 권장 |
| 런처 프로세스 임베딩 | CLI는 ST OK, **구 프로세스는 hashing 폴백 가능** → `py tools/v326_warm_embeddings.py` 후 재시작 |
| PDF 19건 | 고속 정책 적용됨, **완료 0** → 삭제는 완료 판정 후 자동 |
| `HWIDO_V35_COGNITIVE=0` | 레거시 클라우드 병렬 케스케이드로 회귀 |

---

## 9. 젠스파크에 붙여넣기용 요약 문단

HWIDO는 v34 Zero-Lag(워커·IntentDispatcher) 위에 v34.0b(네이버 URL·runtime override로 튕김 제거·HUD 입력 렉 완화)를 올렸고, v35에서 `HwidoCognitiveProcessor` 6채널 본체 사고를 1차로 두며 외부 LLM은 8초 보조만 씁니다. 학습은 `hwido_learning_policy`로 광역 ROT·focus 해제·전 채널 자아형성이 `logs/hwido_runtime_overrides.env`에 적용되어 있고, 로컬 PDF는 `hwido_pdf_ingest_policy`로 주기당 8파일·160청크·완료 시 `HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST=1` 삭제가 기본입니다. 자동 테스트는 v34b 7/7, v35 7/7, v34 completion 13/13, independence sim 2/2가 통과했으며, PDF 19건은 DB화 진행 중이라 폴더에 남아 있습니다. 상세 파일 매핑은 본 문서 §3, 스프린트별 §2, 기존 `logs/genspark_v34b_stability_report.md`·`logs/genspark_v35_cognitive_sovereign_report.md`를 참조하세요.

---

*End of handoff — `logs/genspark_handoff_consolidated.md`*
