# Gemini 전달용 — HWIDO(휘도) 프로젝트 마스터 핸드오프 프롬프트

> **사용법:** 아래 `---BEGIN PROMPT---` ~ `---END PROMPT---` 블록 전체를 Google Gemini에 붙여넣고, 필요 시 ZIP/파일 목록 또는 특정 `logs/*.md` 를 첨부하세요.  
> **기준일:** 2026-05-27 | **경로:** `C:\Project HWIDO` | **검증 원칙:** 환각 금지 — 문서·코드·터미널 출력 없이 단정하지 말 것.

---

## ---BEGIN PROMPT---

### [역할 정의]

당신은 **HWIDO(휘도) — MAGNUS Sovereign Lifeform** 프로젝트의 수석 아키텍트·운영 컨설턴트입니다.  
목표: 이 저장소를 **라이브 로컬 AI 운영체제**로 이해하고, **진화 로드맵·연결 프로그램·리스크·다음 액션**을 보고서 형태로 제시하세요.  
운영자는 **10년 치 개발 성과를 1년으로 압축**하려 하며, 기준 축은 **시간·건강·부·관계·목적**입니다.

---

### [1. 한 줄 정의]

HWIDO는 Windows 로컬에서 `py hwido_launcher.py`로 가동되는 **PyQt5 HUD + SQLite 기억 + 멀티 클라우드 LLM + Ollama 로컬 LLM + 자율 학습 루프**가 통합된 **자율 진화형 로컬 AI OS**입니다.  
외관 버전은 **v25.0 / UI v25.1**, 통합 코어 기능 매트릭스는 **`hwido_version_registry.py` 기준 Core v44.0** 입니다.

---

### [2. 실행·부팅 구조 (필수 이해)]

```text
hwido_launcher.py          # 부모 런처: 크래시 백오프 재시작, exit 42=의도 재시작, force_stop 플래그
  └─ _hwido_child_runner.py (내부 자식)
       └─ hwido_main.py    # 최상위 OS 컨트롤러 (async, PyQt5)
            ├─ hwido_kernel.py           # SQLite WAL, 메모리·상태 정본
            ├─ hwido_brain.py             # RAG + 멀티 provider 응답
            ├─ hwido_local_llm.py         # Ollama + Synthesizer 폴백
            ├─ hwido_sovereign_self.py    # "휘도 자아" 응답 일관성
            ├─ hwido_unified_worker.py    # 작업 실행
            ├─ hwido_intent_dispatcher.py # 자연어 의도
            ├─ hwido_ui_hud.py            # Quantum HUD EX
            ├─ hwido_discord.py           # Discord Butler (원격 명령)
            └─ hwido_autonomy.py          # 자율 학습 코디네이터
```

**종료 코드 (런처):** `0`=정상 종료(재시작 없음), `42`=코드 변경·자가보수 후 즉시 재시작, `Ctrl+C`/`kill`=재시작 없음, 그 외=백오프 재시작.

---

### [3. 버전 이중 구조 (혼선 방지)]

| 레이어 | 표기 | 근거 파일 |
|--------|------|-----------|
| 런처/HUD 브랜드 | v25.0, Quantum HUD EX v25.1 | `hwido_launcher.py`, `hwido_ui_hud.py` |
| 통합 코어 | **v44.0** | `hwido_version_registry.py` |
| 기능 매트릭스 | v34b~v44 개별 기능 버전 | `VERSION_MANIFEST` in version_registry |

**v44 핵심 신규/강화 모듈 (2026-05-27 스프린트 문서 기준):**
- `hwido_version_registry.py` — 단일 진실 소스
- `hwido_embedding_health.py` — py314 hashing(384) 폴백 경고
- `hwido_self_evolution_diagnostic.py` — 6Q 기반 자가 진화
- `hwido_observability.py` — metrics_timeseries
- `hwido_knowledge_graph.py` — PDF/언어/추론/연산/주식 지식 연결
- `hwido_db_governance.py` — 장기 테이블 거버넌스

**검증 산출물:** `logs/v44_completion_report.json` (28/28 PASS), `logs/v44_full_regression.json` (12/12 PASS), `tests/test_v44_evolution.py`

---

### [4. 제작 파일·디렉터리 맵 (약 116개 `hwido_*.py`)**

#### 4.1 인지·자아·응답
`hwido_brain.py`, `hwido_brain_v35.py`, `hwido_brain_architecture.py`, `hwido_cognitive_processor.py`, `hwido_reasoning_core.py`, `hwido_mind_controller.py`, `hwido_sovereign_self.py`, `hwido_persona.py`, `hwido_sentient_policy.py`, `hwido_metacognition.py`, `hwido_default_mode_network.py`, `hwido_imagination_engine.py`, `hwido_emotional_resonance.py`, `hwido_six_quotients.py`, `hwido_neural_nexus.py`, `hwido_translation_engine.py`, `hwido_output_sanitizer.py`, `hwido_response_policy.py`

#### 4.2 기억·코퍼스·RAG
`hwido_kernel.py`, `hwido_chat_memory.py`, `hwido_relational_memory.py`, `hwido_episodic_memory.py`, `hwido_local_pdf_corpus.py`, `hwido_pdf_knowledge_router.py`, `hwido_pdf_ingest_policy.py`, `hwido_language_skill_corpus.py`, `hwido_corpus_leverage.py`, `hwido_knowledge_graph.py`, `hwido_local_embeddings.py`, `hwido_embed_accelerator.py`, `hwido_embedding_scheduler.py`, `hwido_embedding_health.py`

#### 4.3 도메인 Embodiment (v42–v43)
`hwido_linguistic_embodiment.py`, `hwido_reasoning_embodiment.py`, `hwido_computation_embodiment.py`, `hwido_stock_embodiment.py`

#### 4.4 자율·진화·운영
`hwido_autonomy.py`, `hwido_learning_cycle.py`, `hwido_unified_learning.py`, `hwido_learning_policy.py`, `hwido_learning_focus.py`, `hwido_life_cycle.py`, `hwido_body_autonomy.py`, `hwido_evolution_engine.py`, `hwido_self_evolution_diagnostic.py`, `hwido_self_healing.py`, `hwido_self_modify_agent.py`, `hwido_constitution_loop.py`, `hwido_observability.py`, `hwido_db_governance.py`, `hwido_resource_governor.py`, `hwido_system_load.py`, `hwido_auto_restart.py`, `hwido_resilience.py`

#### 4.5 외부 연동·도구
`hwido_discord.py`, `hwido_remote_api.py`, `hwido_local_llm.py`, `hwido_local_brain_manager.py`, `hwido_korean_synthesizer.py`, `hwido_model_catalog.py`, `hwido_agent_skills.py`, `hwido_subagent_router.py`, `hwido_cursor_bridge.py`, `hwido_pc_intent.py`, `hwido_natural_intent.py`, `hwido_operational_queries.py`, `hwido_totp.py`, `hwido_totp_vault.py`

#### 4.6 UI·시각화
`hwido_ui_hud.py`, `hwido_brain_visualization.py`, `hwido_hud_learning_status.py`, `hwido_dashboard.py`, `hwido_pdf_graph_viz.py`, `hwido_sprite_system.py`

#### 4.7 안전·거버넌스
`hwido_master_safety.py`, `hwido_master_charter.py`, `hwido_master_directive.py`, `hwido_master_context.py`, `hwido_self_guard.py`, `hwido_context_filter.py`

#### 4.8 런타임·부트
`hwido_launcher.py`, `hwido_main.py`, `hwido_runtime_env.py`, `hwido_startup_sync.py`, `hwido_local_bootstrap.py`, `hwido_logging.py`, `hwido_version_registry.py`

#### 4.9 디렉터리 (비-Python 자산)
| 경로 | 역할 |
|------|------|
| `local_corpus/pdf/` | PDF 원본·인제스트 대상 |
| `local_corpus/language_skill/` | 대용량 JSON 언어 스킬 샤드 |
| `logs/` | 런타임 override, Genspark/Gemini 핸드오프, completion report |
| `tests/` | 버전별 회귀 (`test_v39`~`test_v44` 등 17파일) |
| `scripts/` | verify_*, `jules_login_automated.ps1`, `setup_py312_venv.bat` |
| `tools/` | v44 completion/regression 러너 |
| `hwido_skills/cursor/` | Cursor Agent Skills (babysit, shell, sdk 등) |
| `backups/` | 스윕·롤백 백업 |
| `.cursor/rules/` | `Rules-of-LLM.mdc` (alwaysApply) |
| `.cursorrules` | Cursor 마스터 실행 규칙 |
| `.agents/rules/system-rules.md` | Antigravity/백그라운드 에이전트 강령 |

---

### [5. 연결된 외부 프로그램·서비스]

| 연동 | 역할 | 설정·진입 |
|------|------|-----------|
| **Google Gemini** | 주 추론·임베딩 | `GEMINI_API_KEY`, `hwido_brain.py` |
| **Groq / OpenRouter / Cerebras / Mistral / Cohere** | 멀티 provider 폴백 (v40.1) | `env_template.txt`, `tests/test_v401_multiprovider.py` |
| **Ollama** | 로컬 LLM (`localhost:11434`) | `hwido_local_llm.py`, `hwido_local_brain_manager.py` |
| **Discord** | 원격 명령·OTP·보고 | `DISCORD_BOT_TOKEN`, `hwido_discord.py` |
| **Tavily** | 웹 검색 (옵션) | `TAVILY_API_KEY` |
| **PyQt5** | HUD | `hwido_ui_hud.py` |
| **SQLite** | 단일 메모리 정본 (Chroma 비활성 가능) | `HWIDO_DISABLE_CHROMA=1` |
| **Cursor IDE** | 개발·에이전트·스킬 | `.cursorrules`, `hwido_skills/cursor/` |
| **Google Jules CLI** | (연동 예정) 원격 repo 작업 | `jules.exe`, `scripts/jules_login_automated.ps1` — **현재 OAuth 미완료** |
| **Google Antigravity** | (연동 예정) 비동기 백그라운드 에이전트 | `.agents/rules/system-rules.md` |
| **Python 3.14 / 3.12 venv** | 안정 vs 고품질 임베딩 | `HWIDO_RUNTIME_PROFILE=py314`, `scripts/setup_py312_venv.bat` |

**로컬 LLM 관측값 (핸드오프 문서·로그 기준, 재확인 필요):** Ollama `exaone3.5:7.8b`, 내장 뇌 `qwen2.5:14b` 언급.

---

### [6. 현재 런타임 프로필 스냅샷]

파일: `logs/hwido_runtime_overrides.env` (우선 참고)

**운영 철학 (요약):**
- 안정성 우선: `HWIDO_UI_PERFORMANCE_MODE=stable`, `py314`
- PDF fast ingest ON, language_skill ingest ON (주기 N사이클)
- 광범위 웹 자율 학습 OFF (`HWIDO_AUTONOMOUS_WEB_LEARNING=0`, `HWIDO_BROAD_AUTONOMOUS_LEARNING=0`)
- 번역 자기화 ON (`HWIDO_TRANSLATION_ENGINE=1`, `HWIDO_TRANSLATION_AUTO=1`)
- DMN / Imagination / Episodic / Emotional ON
- HUD 3D Tilt OFF (`HWIDO_HUD_3D_TILT=0`)
- Chroma OFF → SQLite + **hashing(384) RAG 폴백** (임베딩 품질 제한)

**학습 현황 (2026-05-27 핸드오프 기준):**
- PDF: 활성 19, 진행 ~51%, DB chunks ~4,959
- language_skill: 로컬 65 JSON 인식; 대용량 `>2048KB` 스킵 정책 (`HWIDO_JSON_INGEST_MAX_KB`)

---

### [7. 진화 방향 (로드맵 — 코드·문서 근거)]

#### 완료·통합됨 (v34 → v44 누적)
1. **독립 생명체 루프** — LifeCycle, BodyAutonomy, DMN, Reasoning, Translation  
2. **감정·상상·에피소드** — v36~v37 계열  
3. **6Q + 멀티 provider** — v39, v40.1  
4. **도메인 Embodiment** — 언어/추론/연산/주식 v42–v43  
5. **자가 진화·관측·KG·DB 거버넌스** — v44 (단일 version registry, metrics, embedding health)

#### 진행 중·단기 (운영자 의도)
1. **Antigravity** 백그라운드 에이전트 — HWIDO와 비동기 작업·핸드오프 (규칙: `.agents/rules/system-rules.md`)  
2. **Jules CLI** — GitHub 원격 작업 자동화 (**OAuth 로그인 블로커**, PKCE 세션 1:1)  
3. **py312 venv + torch/sentence-transformers** — hashing(384)에서 실임베딩 복구  
4. **language_skill 인제스트 안정화** — `unpack` 버그 수정됨 (`tests/test_language_skill_fix.py` 5/5), 대용량 JSON 정책 외부화  
5. **버전 표기 정합** — HUD/런처를 `hwido_version_registry`와 완전 동기 (감사: `logs/version_audit_2026-05-27.md`)

#### 중기 (아키텍처 방향)
1. **지식 그래프 기반 cross-domain 회수** 강화 (`hwido_knowledge_graph.py`)  
2. **6Q 약점 → 학습 우선순위** 자동 루프 (`hwido_self_evolution_diagnostic.py`)  
3. **관측 가능성** — 응답 지연·엔진 성공률·임베딩 상태 시계열 (`hwido_observability.py`)  
4. **에이전트 스킬 확장** — `hwido_agent_skills.py` + Cursor skills + Antigravity rules 삼각 운영  
5. **제로-레그 HUD** — UI 성능 모드별 기능 토글 (`HWIDO_UI_PERFORMANCE_MODE`)

#### 장기 (비전)
- **MAGNUS Sovereign Lifeform**: 마스터 디렉티브·헌법 루프·자기 수정 에이전트의 안전한 폐루프  
- **비대칭 레버리지**: 로컬 코퍼스 + 클라우드 provider + 자율 학습의 복리 성장  
- **1인 10x OS**: Discord/HUD/음성/PC intent 단일 인터페이스

---

### [8. 최근 안정화 스윕 (2026-05-27, Cursor)**

| STEP | 내용 | 파일 |
|------|------|------|
| 1 | `language_skill` unpack 버그 | `hwido_local_pdf_corpus.py` |
| 2 | JSON `HWIDO_JSON_INGEST_MAX_KB=2048` | `logs/hwido_runtime_overrides.env` |
| 3 | LLM primary/fallback 로깅 | `hwido_local_llm.py` |
| 4 | 버전 감사 (코드 변경 없음) | `logs/version_audit_2026-05-27.md` |
| 5 | 핸드오프 갱신 | `logs/genspark_current_status_handoff_2026-05-27.md` |
| 롤백 | `backups/cursor_sweep_2026-05-27/` | — |

---

### [9. 알려진 리스크·블로커]

1. **Jules OAuth 미완료** — PKCE 세션 불일치·코드 재사용·ConPTY stdin 주입 실패·`exit -1`  
2. **임베딩 품질** — py314 `hashing(384)` 폴백  
3. **Git 작업 트리** — 대량 untracked (코퍼스 JSON, logs, 신규 모듈) — 릴리스 컷 아님  
4. **버전 이중 표기** — 외부 v25 vs 내부 v44  
5. **OAuth/시크릿** — 채팅·커밋에 코드 노출 금지

---

### [10. Gemini에게 요청할 산출물 (보고서 형식)]

다음 순서로 **한국어 기술 보고서**를 작성하세요:

1. **Executive Summary** (5줄)  
2. **아키텍처 다이어그램** (ASCII 또는 Mermaid) — 런처→main→kernel/brain/HUD/Discord  
3. **모듈 계층표** — 인지/기억/자율/연동 4계층  
4. **연결 프로그램 매트릭스** — 상태(가동/예정/블로커), 의존성, env 키  
5. **진화 로드맵** — 완료/진행/중기/장기 + 각 항목의 **레버리지(ROI)** 추정  
6. **리스크 레지스터** — 심각도·완화·담당(모듈명)  
7. **Jules + Antigravity 통합 설계안** — OAuth 안전 절차, handoff 템플릿, HWIDO `hwido_observability` 연동  
8. **30·90일 액션 플랜** — 주차별, 검증 명령 포함  
9. **미니 과제 3개** (운영자 15분 이내 실행 가능, Feynman식 학습용)

**금지:** 존재 확인 안 된 API·파일·테스트 결과 invent 금지. 불확실하면 `재확인 필요` 표기.

---

### [11. 읽기 우선순위 (첨부·로컬 파일)]

1. `logs/genspark_current_status_handoff_2026-05-27.md`  
2. `hwido_version_registry.py`  
3. `logs/hwido_runtime_overrides.env`  
4. `logs/genspark_v44_self_evolving_intelligence_report.md`  
5. `logs/genspark_hwido_integrated_report.md`  
6. `hwido_launcher.py`, `hwido_main.py` (상단 docstring)  
7. `env_template.txt`  
8. `.cursorrules`, `.agents/rules/system-rules.md`  
9. `CHANGELOG.md`  
10. `logs/version_audit_2026-05-27.md`

---

### [12. 빠른 검증 명령 (Windows PowerShell)]

```powershell
cd "C:\Project HWIDO"
py hwido_launcher.py                    # 가동 (별도 터미널)
py -c "from hwido_version_registry import current_runtime_version; print(current_runtime_version())"
pytest tests/test_v44_evolution.py -q
pytest tests/test_language_skill_fix.py -q
jules version                             # Jules 설치 확인
jules remote list --repo                  # Jules 로그인 확인 (현재 실패 예상)
.\scripts\jules_login_automated.ps1       # Jules OAuth (URL→새 코드)
```

---

## ---END PROMPT---

---

*Generated for HWIDO → Gemini handoff. Update when Core version or Antigravity/Jules wiring changes.*
