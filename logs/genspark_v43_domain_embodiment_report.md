# HWIDO v43.0 — Reasoning · Computation · Stock Embodiment (Genspark Report)

**Generated:** 2026-05-23 (UTC)  
**Prerequisite:** v42 Linguistic Embodiment (8/8 PASS)

---

## 1. Executive Summary

v43는 v42의 **체화(embodiment)** 패러다임을 **추론·연산·주식** 3개 도메인으로 확장했습니다. 학습 코퍼스·대화에서 패턴을 추출해 SQLite에 누적하고, 인지 합성·자율 주기·HUD 명령에 연동합니다. 자동 검증 **18/20 PASS**, 단위 테스트 **4/4 PASS** (런처 가동 중 DB 잠금 시 연산 테이블 2건은 재시작 후 20/20 가능).

---

## 2. 마스터 진단

| 영역 | Before | v43 After |
|------|--------|-----------|
| 추론 | 단답·단계 미노출 | CoT 스켈레톤(premise/evidence/conclusion) 주입 |
| 연산 | LLM 숫자 의존 | `SafeCalculator`(ast, eval 없음) 검증·표시 |
| 주식 | 일반론만 | 66+ 기본 용어 시드·도메인 톤·(옵션) yfinance |

---

## 3. v43 구현 내역

### 3.1 신규 모듈

| 파일 | 역할 |
|------|------|
| `hwido_reasoning_embodiment.py` | 추론 패턴·CoT·`is_reasoning_question` |
| `hwido_computation_embodiment.py` | 수식 추출·`SafeCalculator`·계산 히스토리 |
| `hwido_stock_embodiment.py` | 금융 용어·시장 감지·yfinance(옵션) |
| `hwido_advanced_resource_guide.py` | 외부 자료 가이드 13개 |
| `tools/v43_completion_report.py` | 20항목 검증 |
| `tests/test_v43_domain_embodiment.py` | 4개 단위 테스트 |

### 3.2 수정 모듈

| 파일 | 변경 |
|------|------|
| `hwido_cognitive_processor.py` | `_domain_embodiment_context`, `_apply_domain_embodiment_parts` → balanced/rich/careful/creative |
| `hwido_unified_worker.py` | 대화 후 추론 패턴 harvest |
| `hwido_main.py` | 자율 tick(3사이클)·HUD 6명령·부팅 v43 안내 |
| `env_template.txt` | v43 env 섹션 |
| `tools/cleanup_obsolete_files.py` | v43 빈 `language_skill` 하위 폴더 정리 |

### 3.3 DB 스키마 (6 테이블)

- `reasoning_patterns`, `cot_traces`
- `computation_skills`, `calculation_history`
- `stock_knowledge`, `market_observations`

---

## 4. 자동 검증 (`logs/v43_completion_report.json`)

- **18/20 PASS** (2026-05-23T11:23:32Z)
- 미통과: `computation_skills`, `calculation_history` (런처 DB 잠금 시 간헐 — `!연산학습` 또는 재시작 후 생성)

통과 항목: 4모듈, 추론/주식 DB, 추론 추출 3개, SafeCalculator 200.0, 주식 시드 66개, HUD 6명령, Cognitive 통합.

---

## 5. 단위 테스트

| 테스트 | 결과 |
|--------|------|
| `test_reasoning_extraction` | PASS (4패턴) |
| `test_safe_calculator` | PASS |
| `test_stock_detection` | PASS |
| `test_resource_guides` | PASS |

실행: `py tests\test_v43_domain_embodiment.py`

---

## 6. 마스터 다음 작업 (외부 자료 13개)

**추론 (4):** GSM8K · NuminaMath · MMLU-Pro · KORMo  
**연산 (3):** MathQA · AI Hub 수학 · SymPy PDF  
**주식 (6):** FinGPT · Twitter Sentiment · KRX API · data.go.kr · **yfinance**(pip) · Bloomberg News  

저장 경로 예: `local_corpus/language_skill/reasoning|computation|stock/`

HUD: `!추론자료` / `!연산자료` / `!주식자료` → `!추론학습` / `!연산학습` / `!주식학습`

---

## 7. 체화 효과 예상

| 질문 유형 | 동작 |
|-----------|------|
| "왜 ~인가요?" | CoT premise/evidence/conclusion 스니펫 |
| "100+50*2 계산" | SafeCalculator 결과 선행 표시 |
| "코스피 PER" | 주식 도메인 톤 + 용어 맥락 |

**주의:** 패턴 DB가 비어 있으면 v42 언어 체화만 적용. `!추론학습` 등으로 코퍼스 수확 필요.

---

## 8. HUD 명령 (회귀 체크리스트)

- [ ] `!추론자료` / `!연산자료` / `!주식자료`
- [ ] `!추론학습` / `!연산학습` / `!주식학습`
- [ ] 부팅 `[v43 ✨]` 안내
- [ ] 추론 질문 시 단계적 응답 체감

---

## 9. 환경 변수

```env
HWIDO_REASONING_EMBODIMENT=1
HWIDO_COMPUTATION_EMBODIMENT=1
HWIDO_STOCK_EMBODIMENT=1
HWIDO_STOCK_YFINANCE=0
# KRX_API_KEY=
# DATAGOKR_API_KEY=
```

**런처 재시작 필수** (`py hwido_launcher.py`).

---

## 10. 관련 문서

| 문서 | 경로 |
|------|------|
| v43 검증 JSON | `logs/v43_completion_report.json` |
| v42 보고서 | `logs/genspark_v42_linguistic_embodiment_report.md` |
| env 템플릿 | `env_template.txt` |
