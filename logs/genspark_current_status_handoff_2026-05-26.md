# HWIDO 현재 상태 정리 및 젠스파크 전달용 문안

**작성 시각:** 2026-05-26  
**기준 프로젝트 경로:** `C:\Project HWIDO`  
**실행 기준:** `py hwido_launcher.py`  
**목적:** 현재 HWIDO의 실제 가동 상태, 최신 런타임 설정, 핵심 파일 역할, 최근 버전 진화 흐름을 젠스파크가 빠르게 파악하도록 전달

---

## 1. 한눈에 보는 현재 상태

- HWIDO는 현재 **실행 중**이다.
- 현재 실행 진입점은 `hwido_launcher.py`이며, 열린 터미널 기준으로 `py hwido_launcher.py`로 부팅되어 있다.
- 런타임 로그상 현재 세션은 **Python 3.14 안정 프로필(py314)** 기반으로 동작 중이다.
- 메모리 계층은 현재 **SQLite 중심 단독 운영**으로 보이며, 로그에 `HWIDO_DISABLE_CHROMA=1`가 찍혀 있다.
- 로컬 뇌(Ollama)와 다중 클라우드 LLM이 함께 활성화된 상태다.
- UI는 `hwido_ui_hud.py` 기준 **v25.1 3D Tilt Edition** 헤더를 갖고 있으나, 실제 기능 누적은 `v32`~`v43` 계열까지 확장되어 있다.
- 즉, 현재 저장소는 **"v25.x 브랜드 위에 v32~v43 기능이 계속 증축된 진화형 코드베이스"** 로 보는 것이 가장 정확하다.

---

## 2. 현재 실행 로그 기준 실상

열린 실행 로그에서 확인된 현재 상태는 다음과 같다.

- 런처 배너: `HWIDO v25.0 "MAGNUS Sovereign Lifeform"`
- 자원 정책: `ResourceGov mode=stable`
- 기억 계층:
  - SQLite WAL/캐시/mmap 튜닝 적용
  - `HWIDO_DISABLE_CHROMA=1`로 Chroma 비활성
  - `v27` 선택 스키마 점검 완료
- Brain:
  - `HwidoBrain v25.0` 코어 가동
  - 클라우드 API 6개 활성: `Gemini`, `Groq`, `OpenRouter`, `Cerebras`, `Mistral`, `Cohere`
  - 연속성 복원, 기억망 동기화 완료
- Local LLM:
  - Ollama 연결
  - 로그상 활성 모델: `exaone3.5:7.8b`
- 운영 계층:
  - `AutonomyCoordinator` 가동
  - `HwidoSovereignSelf` 가동
  - 자동 재시작 워처 39개 파일 감시
  - 자율 학습 주기 동작 중
- UI/HUD:
  - 폰트는 `Malgun Gothic`
  - `HWIDO_HUD_3D_TILT=0`으로 현재 3D Tilt는 꺼진 상태
- 코퍼스:
  - PDF 활성 코퍼스 19개
  - 로그상 진행률 51%
  - DB 청크 4,959 기록 시점 확인
- 자율 루프:
  - 누적 진화 주기 1467회, 1468회 로그 확인
  - DMN 자발 사고, Reasoning, Translation, NeuralNexus 순환 로그가 실제로 출력됨

정리하면, HWIDO는 현재 "정지된 샘플 저장소"가 아니라 **실제로 자율 주기와 메모리 저장, 추론, 자기화 번역, 코퍼스 스캔이 계속 돌아가는 라이브 상태**다.

---

## 3. 현재 런타임 정책 요약

현재 `logs/hwido_runtime_overrides.env` 기준 설정은 **안정성 우선 + PDF 우선 + 언어스킬 병행** 쪽으로 맞춰져 있다.

핵심 포인트:

- `HWIDO_RUNTIME_PROFILE=py314`
- `HWIDO_UI_PERFORMANCE_MODE=stable`
- `HWIDO_HUD_3D_TILT=0`
- `HWIDO_PDF_FAST_INGEST=1`
- `HWIDO_LOCAL_CORPUS_EXTENSIONS=.pdf`
- `HWIDO_LOCAL_JSON_INGEST=0`
- `HWIDO_LANGUAGE_SKILL_INGEST=1`
- `HWIDO_LANGUAGE_SKILL_INGEST_EVERY_N_CYCLES=3`
- `HWIDO_BROAD_AUTONOMOUS_LEARNING=0`
- `HWIDO_AUTONOMOUS_WEB_LEARNING=0`
- `HWIDO_AUTONOMOUS_NEWS_DIGEST=0`
- `HWIDO_TRANSLATION_ENGINE=1`
- `HWIDO_TRANSLATION_AUTO=1`
- `HWIDO_DMN=1`
- `HWIDO_IMAGINATION=1`
- `HWIDO_EPISODIC_MEMORY=1`
- `HWIDO_EMOTIONAL_RESONANCE=1`
- `HWIDO_V35_COGNITIVE=1`

중요한 해석:

- 과거 일부 보고서에서는 broad autonomous learning이 켜진 상태를 설명하지만,
  **현재 실제 런타임 스냅샷은 보다 보수적인 focus mode** 에 가깝다.
- 즉 지금은 "웹/뉴스 무한 확장"보다는 **PDF 학습 + 언어스킬 코퍼스 + 번역 자기화 + 안정적 UI 운용**에 더 무게가 실려 있다.

---

## 4. 아키텍처 핵심 요약

현재 구조를 가장 짧게 표현하면 다음과 같다.

```text
hwido_launcher.py
  -> _hwido_child_runner.py
    -> hwido_main.start_os()
      -> HwidoOSController
        -> HwidoKernel
        -> HwidoBrain
        -> HwidoSovereignSelf
        -> HwidoHUD
        -> DiscordButler
        -> AutonomyCoordinator
        -> UnifiedActionWorker / IntentDispatcher
```

해석:

- `hwido_launcher.py`는 부모 런처다.
- 실제 OS/HUD/자율 운영은 자식 프로세스에서 돈다.
- 입력은 HUD/Discord에서 들어오고, 빠른 의도 분류 후 `UnifiedActionWorker`가 백그라운드 처리한다.
- 응답의 "주체"는 `HwidoSovereignSelf`이고, `HwidoBrain`은 그 자아가 사용하는 사고/합성 도구로 배치되어 있다.
- 메모리 축은 `HwidoKernel`의 SQLite 기반 기억 계층이다.
- 외부 LLM이 불안정해도 `LocalLLM`과 최후 `Synthesizer`가 이어받는 다층 폴백 구조다.

---

## 5. 핵심 파일별 역할 정리

아래 파일들이 현재 HWIDO를 이해하는 데 가장 중요하다.

### 5.1 진입점 / 운영 제어

- `hwido_launcher.py`  
  전체 시작점. 의존성 확인, 부모-자식 실행 구조, 크래시 후 자동 재시작, 코드 변경 후 의도 재시작 정책을 담당한다.

- `_hwido_child_runner.py`  
  자식 프로세스에서 실제 본체를 띄우는 얇은 실행 래퍼다.

- `hwido_main.py`  
  실질적인 최상위 운영 컨트롤러다. Kernel, Brain, Self, HUD, Discord, 자율학습, 타이머, 부팅 후 훅을 모두 묶는다.

- `hwido_runtime_env.py`  
  `.env`를 직접 건드리지 않고 런타임 override와 프로필 기본값을 반영한다. 현재 py312-fast / py314-stable 프로필 분기 기준 파일이다.

- `hwido_auto_restart.py`  
  파일 변경 감시와 의도 재시작 트리거를 담당한다.

### 5.2 기억 / 인지 / 응답 중심

- `hwido_kernel.py`  
  SQLite 메모리와 `system_kv`, 메타 자기상태, 임베딩/기억 관리의 중심 축이다.

- `hwido_brain.py`  
  RAG 기반 응답 생성 코어다. 클라우드 LLM 병렬 시도, 품질 규칙, 한국어 응답 잠금, 폴백 체인을 담당한다.

- `hwido_local_llm.py`  
  Ollama 기반 로컬 뇌와, 최후 폴백인 자가 합성기(Synthesizer)를 제공한다.

- `hwido_sovereign_self.py`  
  응답 주체를 "시스템"이 아니라 "휘도 자신"으로 유지하는 자아 계층이다.

- `hwido_cognitive_processor.py`  
  인지 합성, 모드 보정, 도메인 체화 컨텍스트 결합에 관여하는 상위 처리 계층이다.

- `hwido_reasoning_core.py`  
  외부 LLM 부재 또는 부족 시, 기억과 근거를 바탕으로 자체 추론을 수행하는 코어다.

### 5.3 입력 라우팅 / 작업 처리

- `hwido_intent_dispatcher.py`  
  입력을 `special`, `pc_action`, `learning`, `autonomy`, `query_status`, `quotient_query` 등으로 빠르게 분류한다.

- `hwido_unified_worker.py`  
  실제 입력 처리 실무 담당이다. reflex, operational fast-path, dialogue fast-path, intent별 실행을 백그라운드로 돌린다.

- `hwido_natural_intent.py`  
  `!명령` 없이 자연어 작업 지시를 내부 명령으로 변환하는 계층이다.

- `hwido_operational_queries.py`  
  임베딩, PDF, DB, 운영 상태를 빠르게 직답하는 운영 질의 모듈이다.

### 5.4 자율성 / 학습 / 생명 주기

- `hwido_autonomy.py`  
  자율 학습과 목표 실행의 코디네이터다.

- `hwido_learning_focus.py`  
  현재 학습 집중 도메인과 PDF/코퍼스 상태 질의 응답을 담당한다.

- `hwido_translation_engine.py`  
  외국어 학습 근거를 한국어 자기화하는 축이다.

- `hwido_life_cycle.py`  
  HWIDO의 생명 주기/상태 전이 구조를 담당한다.

- `hwido_default_mode_network.py`  
  DMN 자발 사고 루프 계층이다.

- `hwido_neural_nexus.py`  
  학습, 사고, 추론, 판단, 행동을 연결하는 순환형 인지 파이프라인이다.

### 5.5 인터페이스 / 외부 연결

- `hwido_ui_hud.py`  
  PyQt5 기반 메인 HUD다. 현재 헤더는 v25.1 3D Tilt Edition이며 실제 사용자 접점의 핵심이다.

- `hwido_discord.py`  
  Discord 채널과의 양방향 입력/출력 통로다.

- `hwido_local_brain_manager.py`  
  Ollama 서버 기동, 모델 확인, 헬스체크를 담당하는 운영 보조 계층이다.

### 5.6 최근 확장 기능 관련 파일

- `hwido_six_quotients.py`  
  6대 지수(IQ/EQ/AQ/CQ/MQ/FQ) 계산과 보고를 담당한다.

- `hwido_reasoning_embodiment.py`  
  추론 패턴 추출 및 CoT 스켈레톤 주입을 담당한다.

- `hwido_computation_embodiment.py`  
  안전한 계산기와 계산 패턴 저장을 담당한다.

- `hwido_stock_embodiment.py`  
  금융/주식 도메인 질의 감지와 도메인 톤 주입을 담당한다.

- `hwido_advanced_resource_guide.py`  
  추론/연산/주식 관련 외부 학습 자료 가이드를 제공한다.

---

## 6. 문서별 정보 정리

젠스파크가 참고할 문서는 아래 우선순위로 보면 된다.

### 6.1 최신 상태 파악용 우선 문서

- `logs/genspark_current_status_handoff_2026-05-26.md`  
  지금 이 문서. 현재 실행 상태와 파일 역할을 묶은 최신 브리핑.

- `logs/genspark_hwido_integrated_report.md`  
  v38.1 + v39 통합 보고. 6대 지수, HUD 지연 완화, 임베딩 상태, 검증 요약을 빠르게 파악하기 좋다.

- `logs/genspark_v42_linguistic_embodiment_report.md`  
  언어 체화 확장 보고.

- `logs/genspark_v43_domain_embodiment_report.md`  
  추론/연산/주식 도메인 체화 확장 보고. 최신 기능 흐름을 이해하는 데 중요하다.

- `logs/genspark_v401_multiprovider_report.md`  
  멀티 프로바이더, 모델 카탈로그, 보안/TOTP 정리 보고.

### 6.2 과거 누적 맥락 파악용 문서

- `logs/genspark_handoff_consolidated.md`  
  v34b~v39 구간 핸드오프 문서. 파일 맵과 정책 흐름 이해에 유용하다.

- `CHANGELOG.md`  
  v32~v34대 주요 변화의 연속성을 보는 데 유용하다. 다만 최신 상태 전체를 다 담지는 못한다.

### 6.3 구버전/패키지성 문서

- `README_v25_1_3D_TILT.md`
- `QUICK_START_v25_1.md`
- `UPGRADE_GUIDE_v25_1_3D_TILT.md`
- `DETAILED_CHANGES_v25_0_to_v25_1.md`
- `PERFORMANCE_TEST_GUIDE.md`
- `FILES_MANIFEST.txt`

이 문서들은 **HUD v25.1 패키지 설명 문서**로는 유효하지만, 현재 HWIDO 전체 시스템의 최신 진화 상태를 대표하지는 않는다.

---

## 7. 테스트 / 검증 신호 정리

최근 문서 기준으로 확인된 검증 신호:

- `v39`: 자동 검증 `5/5 PASS`
- `v40.1`: 자동 검증 `8/8 PASS`
- `v42`: 자동 검증 `8/8 PASS`
- `v43`: 자동 검증 `18/20 PASS`
  - 미통과 2건은 문서상 DB 잠금에 따른 간헐 이슈로 설명됨

대표 테스트 파일:

- `tests/test_natural_work_orders.py`
- `tests/test_v34_independence.py`
- `tests/test_v39_six_quotients.py`
- `tests/test_v42_embodiment.py`
- `tests/test_v43_domain_embodiment.py`
- `tests/test_v401_multiprovider.py`

`tests/test_v43_domain_embodiment.py`는 다음을 검증한다.

- 추론 패턴 추출
- `SafeCalculator`
- 주식 질의 감지
- 자료 가이드 유효성

즉 최근 테스트 관심사는 단순 UI가 아니라, **인지/체화/도메인 확장과 안전한 계산/질의 처리**에 맞춰져 있다.

---

## 8. 현재 상태에서 젠스파크가 반드시 알아야 할 주의점

### 8.1 버전 표기와 실제 기능 버전이 다르다

- 배너/상위 헤더는 아직 `v25.0`, `v25.1` 중심이다.
- 하지만 실제 기능 누적은 `v32`~`v43`까지 진행되었다.
- 따라서 젠스파크는 "v25 시스템"으로만 이해하면 안 되고, **브랜드 헤더와 기능 레벨을 분리해서 봐야 한다.**

### 8.2 현재 실제 설정은 보수적이다

- 과거 보고서 중 일부는 broad autonomous learning 중심으로 설명하지만,
- 현재 `runtime_overrides`는 **PDF 우선, 언어스킬 병행, UI 안정성 우선, 광범위 자율 웹학습 OFF** 상태다.

### 8.3 저장소가 매우 동적이고 작업 중이다

- 수정/추가 파일이 매우 많아 단일 "정식 릴리스 컷" 상태와는 다르다.
- 즉 이 저장소는 정리 완료된 배포판보다 **실행 중이면서 계속 진화 중인 작업 저장소**에 가깝다.

### 8.4 문서의 최신성 차이가 있다

- 상위 README류보다 `logs/genspark_*` 보고서와 `logs/hwido_runtime_overrides.env`가 현재 상태를 더 잘 반영한다.
- 젠스파크는 반드시 **상위 소개 문서보다 logs 보고서를 우선 참조**해야 한다.

---

## 9. 젠스파크 전달용 복붙 문안

아래 문안을 그대로 전달해도 된다.

> 현재 HWIDO는 `py hwido_launcher.py` 기준으로 실제 가동 중이며, 부모 런처가 자식 프로세스를 감시하는 구조입니다. 현재 런타임은 Python 3.14 안정 프로필(py314) 기반으로 동작하고 있고, 메모리 계층은 SQLite 중심 단독 운영(`HWIDO_DISABLE_CHROMA=1`) 상태입니다. 로컬 뇌(Ollama)와 클라우드 6개 provider(Gemini, Groq, OpenRouter, Cerebras, Mistral, Cohere)가 함께 연결되어 있으며, 자율 학습 루프, DMN 자발 사고, Reasoning, Translation, NeuralNexus 순환이 실제 로그에서 계속 확인됩니다. 현재 로그 기준으로 PDF 활성 코퍼스는 19개, 진행률은 51%, DB 청크는 4,959 수준입니다.
>
> 구조적으로는 `hwido_launcher.py -> _hwido_child_runner.py -> hwido_main.py -> HwidoOSController` 흐름이며, 핵심 구성은 `hwido_kernel.py`(SQLite 기억/상태), `hwido_brain.py`(RAG+멀티 LLM 응답 코어), `hwido_local_llm.py`(Ollama 및 최후 Synthesizer), `hwido_sovereign_self.py`(응답 주체/자아), `hwido_unified_worker.py`(실제 입력 처리), `hwido_intent_dispatcher.py`(의도 분류), `hwido_autonomy.py`(자율 루프), `hwido_ui_hud.py`(PyQt HUD), `hwido_discord.py`(Discord 채널)입니다.
>
> 주의할 점은 상위 문서와 헤더는 아직 v25.0/v25.1 중심이지만, 실제 기능은 v32~v43까지 상당히 누적되어 있다는 점입니다. 즉 "v25 브랜드 위에 v32~v43 기능이 덧붙어진 진화형 코드베이스"로 이해하는 것이 맞습니다. 특히 최신 상태 파악은 상위 README보다 `logs/genspark_hwido_integrated_report.md`, `logs/genspark_v42_linguistic_embodiment_report.md`, `logs/genspark_v43_domain_embodiment_report.md`, `logs/genspark_v401_multiprovider_report.md`, 그리고 현재 설정 스냅샷인 `logs/hwido_runtime_overrides.env`를 우선 참조하는 것이 정확합니다.
>
> 현재 실제 런타임 설정은 broad autonomous learning 중심이 아니라, PDF 우선 학습 + language skill JSON 병행 + 번역 자기화 + 안정적 UI 운용 쪽으로 맞춰져 있습니다. `HWIDO_BROAD_AUTONOMOUS_LEARNING=0`, `HWIDO_AUTONOMOUS_WEB_LEARNING=0`, `HWIDO_AUTONOMOUS_NEWS_DIGEST=0`, `HWIDO_PDF_FAST_INGEST=1`, `HWIDO_LANGUAGE_SKILL_INGEST=1`, `HWIDO_TRANSLATION_AUTO=1`, `HWIDO_HUD_3D_TILT=0`가 핵심입니다.
>
> 최근 검증 문서 기준으로는 v39 5/5 PASS, v40.1 8/8 PASS, v42 8/8 PASS, v43 18/20 PASS가 확인되며, v43의 2건 미통과는 문서상 런처 가동 중 DB 잠금에 따른 간헐 이슈로 설명되어 있습니다. 따라서 현재 HWIDO는 단순 UI 샘플이 아니라, 자율 루프/기억/도메인 체화/멀티 프로바이더를 통합한 라이브 운영형 로컬 AI 에이전트로 보는 것이 적절합니다.

---

## 10. 젠스파크 추천 읽기 순서

1. `logs/genspark_current_status_handoff_2026-05-26.md`
2. `logs/genspark_hwido_integrated_report.md`
3. `logs/hwido_runtime_overrides.env`
4. `logs/genspark_v42_linguistic_embodiment_report.md`
5. `logs/genspark_v43_domain_embodiment_report.md`
6. `logs/genspark_v401_multiprovider_report.md`
7. `hwido_launcher.py`
8. `hwido_main.py`
9. `hwido_kernel.py`
10. `hwido_brain.py`
11. `hwido_unified_worker.py`
12. `hwido_ui_hud.py`

---

## 11. 최종 한 줄 정의

HWIDO는 현재 **부모-자식 런처 구조 위에서, SQLite 기억 계층과 멀티 LLM/로컬 LLM 폴백, 자율 학습 루프, 도메인 체화를 통합한 라이브 로컬 AI 운영체제**이며, 문서 표기는 v25.x 중심이지만 실제 기능 진화 수준은 v43까지 확장되어 있다.
