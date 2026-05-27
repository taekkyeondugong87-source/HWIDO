# HWIDO 현재 상태 브리핑 — 젠스파크 전달용

**기준 시각:** 2026-05-27 10:21 KST  
**프로젝트 경로:** `C:\Project HWIDO`  
**실행 진입점:** `py hwido_launcher.py`

---

## 1. 한 줄 요약

HWIDO는 현재 **실가동 중인 로컬 AI 운영체제**이며, 부모-자식 런처 구조 위에서 `Core v44.0 / UI v25.1 / 브랜드 v25.0` 상태로 돌아가고 있다. 메모리 계층은 **SQLite 단독**, 추론 계층은 **로컬 LLM + 6개 클라우드 provider**, 운영 계층은 **자율 학습 / DMN / 자체 추론 / 번역 자기화 / 생명주기 / 관측 루프**가 함께 작동 중이다.

---

## 2. 오늘 실로그 기준 현재 가동 상태

열린 런처 로그에서 확인된 실제 상태:

- 실행 상태: `py hwido_launcher.py` 가동 중
- 부팅 누적: `#360`
- 런타임 프로필: `py314`
- 자원 정책: `ResourceGov mode=stable`, `workers=6`, `cpus=12`
- 메모리 정책:
  - `HWIDO_DISABLE_CHROMA=1`
  - SQLite WAL / cache / mmap 튜닝 적용
  - `v27` 선택 스키마 점검 완료
- 버전 표기:
  - 런처 배너: `HWIDO v25.0 "MAGNUS Sovereign Lifeform"`
  - 통합 런타임 라벨: `HWIDO MAGNUS Sovereign Lifeform (UI Quantum HUD EX v25.1, Core v44.0)`
- Brain / LLM:
  - 클라우드 provider 6개 활성: `Gemini`, `Groq`, `OpenRouter`, `Cerebras`, `Mistral`, `Cohere`
  - 로컬 LLM 연결 확인: `host=http://localhost:11434`, `model=exaone3.5:7.8b`
  - 별도 OS 로그에 `내장 뇌 모델: qwen2.5:14b`도 기록됨
  - Synthesizer 폴백 활성
- 운영 루프:
  - `LifeCycle v39`
  - `BodyAutonomy v38`
  - `Observability`
  - `EmbedHealth`
  - `SelfEvolution`
  - `DBGovernance`
  - `DMN`
  - `Reasoning`
  - `Translation`
  - `NeuralNexus`
- HUD:
  - 폰트 `Malgun Gothic`
  - `HWIDO_HUD_3D_TILT=0` 이므로 3D Tilt는 현재 OFF
- 자동 운영:
  - 자동 재시작 워처 39개 파일 감시
  - 자율 학습 주기 계속 진행
  - 확인된 누적 진화 주기: `#1476` ~ `#1479`

즉, 저장소는 정적인 샘플이 아니라 **자율 루프가 계속 돌고 있는 라이브 상태**다.

---

## 3. 현재 런타임 설정 스냅샷

`logs/hwido_runtime_overrides.env` 기준 핵심 설정:

- `HWIDO_RUNTIME_PROFILE=py314`
- `HWIDO_UI_PERFORMANCE_MODE=stable`
- `HWIDO_HUD_3D_TILT=0`
- `HWIDO_LOCAL_PDF_INGEST=1`
- `HWIDO_PDF_FAST_INGEST=1`
- `HWIDO_LOCAL_JSON_INGEST=0`
- `HWIDO_LANGUAGE_SKILL_INGEST=1`
- `HWIDO_LANGUAGE_SKILL_INGEST_EVERY_N_CYCLES=3`
- `HWIDO_AUTONOMOUS_INTERVAL_SEC=480`
- `HWIDO_AUTONOMOUS_WEB_LEARNING=0`
- `HWIDO_AUTONOMOUS_NEWS_DIGEST=0`
- `HWIDO_BROAD_AUTONOMOUS_LEARNING=0`
- `HWIDO_TRANSLATION_ENGINE=1`
- `HWIDO_TRANSLATION_AUTO=1`
- `HWIDO_DMN=1`
- `HWIDO_IMAGINATION=1`
- `HWIDO_EPISODIC_MEMORY=1`
- `HWIDO_EMOTIONAL_RESONANCE=1`
- `HWIDO_V35_COGNITIVE=1`
- `HWIDO_AGENT_SKILLS=1`

해석:

- 현재 운영 철학은 "광범위 웹 확장"보다 **안정성 우선 + PDF 학습 + language skill 병행 + 번역 자기화**에 더 가깝다.
- 3D HUD 기능은 코드에 포함되어 있지만, 현재 프로필에서는 꺼져 있다.

---

## 4. 코퍼스 / 학습 현황

오늘 로그에서 확인된 학습 관련 상태:

- PDF 코퍼스:
  - 활성 PDF 19개 기록 확인
  - 진행률 51% 기록 확인
  - DB 청크 4,959 기록 확인
- language skill 코퍼스:
  - 로컬 코퍼스 65개 인식 로그 확인
  - 현재 주기에서 UI 부하/메인 지연 때문에 900초 후 재시도된 기록이 있음
- 번역 자기화:
  - `Translation` 루프가 실제로 동작 중
  - 학습 코퍼스 한국어 자기화 `+1` 로그 반복 확인

---

## 5. 구조를 젠스파크가 이해하는 가장 짧은 방식

```text
hwido_launcher.py
  -> _hwido_child_runner.py
    -> hwido_main.py
      -> HwidoKernel
      -> HwidoBrain
      -> HwidoSovereignSelf
      -> HwidoHUD
      -> DiscordButler
      -> AutonomyCoordinator
```

핵심 역할 요약:

- `hwido_launcher.py`: 부모 런처, 크래시/업데이트 후 자동 재기동
- `hwido_main.py`: OS 통합 컨트롤러
- `hwido_kernel.py`: SQLite 기억 / 상태 / 메모리 정본
- `hwido_brain.py`: RAG + 멀티 provider 응답 코어
- `hwido_local_llm.py`: Ollama 및 Synthesizer 폴백
- `hwido_sovereign_self.py`: 응답 주체를 "휘도 자신"으로 유지
- `hwido_unified_worker.py`: 실제 작업 처리
- `hwido_intent_dispatcher.py`: 자연어 의도 분류
- `hwido_ui_hud.py`: PyQt HUD
- `hwido_discord.py`: Discord 양방향 채널

---

## 6. 현재 반드시 알아야 할 리스크 / 주의점

### 6.1 버전 표기와 실제 기능 레벨이 다르다

- 외부에 보이는 배너는 여전히 `v25.0`, `v25.1` 중심이다.
- 하지만 `hwido_version_registry.py` 기준 실제 통합 코어 버전은 `v44.0`이다.
- 기능 매트릭스에는 `v34.0b`, `v36.0`, `v39.0`, `v40.1`, `v44.0` 계열 기능까지 누적되어 있다.

즉, HWIDO는 **"v25 브랜드 외피 위에 v44 수준 기능이 누적된 진화형 코드베이스"** 로 이해해야 한다.

### 6.2 Python 3.14 안정 모드의 임베딩 품질 제한

- 현재 로그상 `py314 안정 모드 — hashing(384) RAG 활성` 상태다.
- 즉, 현재는 안정성 우선 폴백이 걸려 있으며, 최고 품질 임베딩 백엔드가 아니라 해싱 기반 폴백으로 운영 중이다.
- 로그에도 `scripts\setup_py312_venv.bat` 실행 시 `torch`/`sentence-transformers` 복구 가능하다고 안내된다.

### 6.3 language skill 인제스트에 현재 오류가 있다

오늘 로그에서 실제로 확인된 오류:

- `language_skill: not enough values to unpack (expected 2, got 1)`
- 이어서 `언어 스킬 인제스트` 실패 로그가 발생함
- 동일 주기에 대용량 JSON `1554190_25000.json` 은 `>2048KB` 이유로 스킵됨

즉, language skill 경로는 완전히 멈춘 것은 아니지만 **현재 일부 인제스트 경로에 구조적 예외가 있다.**

### 6.4 저장소는 깔끔한 릴리스 컷이 아니라 작업 중인 실행 저장소다

- 수정/추가 파일이 매우 많다.
- 문서, 신규 모듈, 코퍼스 JSON, 로그가 함께 누적되어 있다.
- 따라서 현재 상태는 "정식 릴리스 패키지"보다 **가동 중이며 계속 진화하는 작업 트리**에 가깝다.

---

## 7. 젠스파크가 우선 참고할 문서

읽기 우선순위:

1. `logs/genspark_current_status_handoff_2026-05-27.md`
2. `logs/genspark_current_status_handoff_2026-05-26.md`
3. `logs/hwido_runtime_overrides.env`
4. `hwido_version_registry.py`
5. `logs/genspark_hwido_integrated_report.md`
6. `logs/genspark_v401_multiprovider_report.md`
7. `CHANGELOG.md`
8. `hwido_launcher.py`
9. `hwido_main.py`

---

## 8. 젠스파크 전달용 복붙 문안

> 현재 HWIDO는 `C:\Project HWIDO`에서 `py hwido_launcher.py` 기준으로 실제 가동 중입니다. 구조는 부모 런처가 자식 프로세스를 감시하는 형태이며, 오늘 실로그 기준 부팅 누적은 `#360`입니다. 현재 런타임은 `py314` 안정 프로필로 동작하고 있고, 메모리 계층은 `HWIDO_DISABLE_CHROMA=1`이 적용된 SQLite 단독 운영입니다.
>
> 버전 표기는 아직 `v25.0 / v25.1` 중심이지만, 실제 통합 런타임 라벨은 `HWIDO MAGNUS Sovereign Lifeform (UI Quantum HUD EX v25.1, Core v44.0)` 입니다. 즉, 이 저장소는 "v25 브랜드 위에 v44 수준 기능이 누적된 진화형 코드베이스"로 보는 것이 맞습니다.
>
> 현재 Brain은 클라우드 provider 6개(`Gemini`, `Groq`, `OpenRouter`, `Cerebras`, `Mistral`, `Cohere`)와 로컬 LLM(`Ollama`, 로그상 `exaone3.5:7.8b`)을 함께 사용하며, 외부 LLM 실패 시 Synthesizer 폴백도 살아 있습니다. 운영 계층에서는 `LifeCycle`, `BodyAutonomy`, `DMN`, `Reasoning`, `Translation`, `NeuralNexus`, `SelfEvolution`, `Observability`, `DBGovernance`, `EmbedHealth` 루프가 실제 로그에서 계속 확인됩니다.
>
> 현재 런타임 설정은 광범위 웹 학습 모드가 아니라, 안정성 우선 + PDF 학습 + language skill 병행 + 번역 자기화 중심입니다. 핵심 설정은 `HWIDO_PDF_FAST_INGEST=1`, `HWIDO_LANGUAGE_SKILL_INGEST=1`, `HWIDO_TRANSLATION_AUTO=1`, `HWIDO_AUTONOMOUS_WEB_LEARNING=0`, `HWIDO_BROAD_AUTONOMOUS_LEARNING=0`, `HWIDO_HUD_3D_TILT=0` 입니다.
>
> 오늘 로그에서 확인된 학습 상태는 PDF 활성 코퍼스 19개, 진행률 51%, DB 청크 4,959 수준입니다. 다만 현재 `py314` 안정 모드에서는 임베딩이 `hashing(384)` 폴백으로 운영되고 있고, `language_skill` 인제스트 경로에서 `not enough values to unpack (expected 2, got 1)` 오류가 실제로 발생하고 있습니다. 또한 대용량 JSON 일부는 `>2048KB` 정책으로 스킵되고 있습니다.
>
> 따라서 현재 HWIDO는 단순한 UI 샘플이나 정적 저장소가 아니라, 자율 루프와 기억 계층, 번역 자기화, 멀티 provider, 로컬 LLM 폴백을 통합한 라이브 운영형 로컬 AI 시스템입니다. 최신 상태 파악은 상위 README보다 `logs/genspark_current_status_handoff_2026-05-27.md`, `logs/hwido_runtime_overrides.env`, `hwido_version_registry.py`, `logs/genspark_hwido_integrated_report.md`, `logs/genspark_v401_multiprovider_report.md`를 우선 참고하는 것이 정확합니다.

---

## 9. 최종 정의

HWIDO는 현재 **SQLite 기반 기억 계층, 멀티 provider + 로컬 LLM 폴백, 자율 학습 및 사고 루프, 그리고 누적 v44 기능 매트릭스를 갖춘 라이브 로컬 AI 운영체제**다.

## [Cursor Stabilization Sweep — Applied 2026-05-27]
- STEP1 language_skill fix: `hwido_local_pdf_corpus.py:1048-1060` / 테스트 결과 `pass (pytest 5/5)`
- STEP2 JSON policy externalized: `HWIDO_JSON_INGEST_MAX_KB=2048` (`hwido_local_pdf_corpus.py:805-870`, `logs/hwido_runtime_overrides.env:13-14`)
- STEP3 LLM priority logging: `hwido_local_llm.py:41-51`, `hwido_local_llm.py:73-80`, `hwido_local_llm.py:155-160`
- STEP4 Version audit: see `logs/version_audit_2026-05-27.md`
- Backups stored at: `backups/cursor_sweep_2026-05-27/`
- Rollback command: `powershell -Command "Copy-Item 'C:\Project HWIDO\backups\cursor_sweep_2026-05-27\hwido_local_pdf_corpus.py.bak' 'C:\Project HWIDO\hwido_local_pdf_corpus.py' -Force; Copy-Item 'C:\Project HWIDO\backups\cursor_sweep_2026-05-27\hwido_local_llm.py.bak' 'C:\Project HWIDO\hwido_local_llm.py' -Force; Copy-Item 'C:\Project HWIDO\backups\cursor_sweep_2026-05-27\logs\hwido_runtime_overrides.env.bak' 'C:\Project HWIDO\logs\hwido_runtime_overrides.env' -Force; Copy-Item 'C:\Project HWIDO\backups\cursor_sweep_2026-05-27\logs\genspark_current_status_handoff_2026-05-27.md.bak' 'C:\Project HWIDO\logs\genspark_current_status_handoff_2026-05-27.md' -Force"`
