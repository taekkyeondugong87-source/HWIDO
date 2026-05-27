# HWIDO v38.0 — Sovereign Digital Organism (Genspark 전달용)

**작성일:** 2026-05-22  
**프로젝트:** `C:\Project HWIDO`  
**런처:** `py hwido_launcher.py`  
**선행 버전:** v37 Mind/DMN · v36 감정·상상 · v35 본체 사고 · v34 Zero-Lag HUD  
**목적:** 마스터 P0 위기(재정 고통 → 학술 메타 누출) 수술 + v38 5대 기둥 구현 현황을 젠스파크에 **파일·검증·미완**까지 일괄 전달

---

## 0. Executive Summary (젠스파크용 한 줄)

> **v38.1 P0~P2 + 자체 검증 PASS.** reflex 공감·OutputSanitizer·PDF 패스트패스·임베딩 스케줄러. v38.1 양자 오탐 방지 인라인 PASS. LifeCycle은 v39에서 13요소. **통합:** `logs/genspark_hwido_integrated_report.md`.

---

## 1. P0 위기 — 사건·진단 (마스터 스크린샷)

### 1.1 재현 입력·실패 응답

| 구분 | 내용 |
|------|------|
| **마스터** | 금전적으로 이번달에 어려움이 많아서 대출받고 있어 |
| **실패 HUD** | 「제 안에서 모아본 단서…」+ 연구정보가이드·Annual Review·Impact Factor·`금전적으로·이번달에·어려움이` 토큰 나열 |
| **진단** | 공감 0 · 학술 메타 100% 누출 · φ≈0.45 · surprise 과다 · 임베딩 hashing 폴백 시 RAG 품질 저하 |

### 1.2 v38 목표 (5대 기둥)

| 기둥 | 구현 상태 |
|------|-----------|
| 1 감정-우선 라우팅 | ✅ `detect_critical_emotion` → reflex |
| 2 메타 누출 0% | ✅ `strip_leak_for_master` v38 + `hwido_output_sanitizer.py` |
| 3 신체-자율 | ✅ `hwido_body_autonomy.py` (5분 tick) |
| 4 16ms 메인 스레드 | ✅ 워치독 추가 (무거운 호출 전량 이전 감사는 P2 부분) |
| 5 9요소 생명주기 | ✅ `hwido_life_cycle.py` (30초 주기) |

---

## 2. 구현 파일 맵 (젠스파크 수정·리뷰용)

### 2.1 P0 — 메타 누출 + 공감 즉답

| ID | 파일 | 변경 요약 |
|----|------|-----------|
| P0-1 | `hwido_emotional_resonance.py` | `CRITICAL_EMOTIONAL_SIGNALS`, `detect_critical_emotion()`, `build_critical_empathy_response()` |
| P0-2 | `hwido_context_filter.py` | `classify_input_layer()` 최상단 critical → **`reflex`** (RAG 차단) |
| P0-3 | `hwido_unified_worker.py` | `_reflex_reply()` critical 최우선 · `_emit_response()` → sanitizer |
| P0-4 | `hwido_local_llm.py` | `strip_leak_for_master()` v38 패턴 (학술·템플릿·`·` 나열) |
| P0-5 | `hwido_cognitive_processor.py` | `think()` 진입 시 critical → **`return None`** (reflex 폴백) |
| P0-6a | `hwido_output_sanitizer.py` | **신규** `v38_sanitize_for_master()`, `v38_safe_fallback()` |
| P0-6b | `hwido_brain.py` | 캐시/오프라인/final 반환 전 sanitizer |
| P0-6c | `hwido_brain_v35.py` | v35 합성 반환 전 sanitizer |
| P0-6d | `hwido_main.py` | `on_response_ready` 최종 sanitizer |

### 2.2 P1 — 생명주기 + 신체

| 파일 | 역할 |
|------|------|
| `hwido_life_cycle.py` | 9요소 30초 순환 (learn→…→act), 부팅 45초 후 시작 |
| `hwido_body_autonomy.py` | CPU/RAM/디스크 진단 · RAM>85% 캐시+GC · disk>90% VACUUM |
| `hwido_main.py` | `_initialize_v36_mind` 내 LifeCycle/Body 부팅 · `body_timer` 5분 |

### 2.3 P2 — 메인 스레드

| 파일 | 내용 |
|------|------|
| `hwido_main.py` | `_tick_main_thread_health` — 1초 tick, 50ms×3 연속 시 WARNING |

### 2.4 UI (병행, v38과 독립)

| 파일 | 상태 |
|------|------|
| `hwido_ui_hud.py` | v25.1 Quantum HUD 단일 소스 (3D tilt, ChatFeed, Malgun/Pretendard, 입력 포커스 시 tilt/status 정지) |
| 삭제됨 | `hwido_ui_hud_v25_1_3d_tilt.py` (통합 완료) |

### 2.5 테스트

| 파일 | 비고 |
|------|------|
| `tests/test_v38_emotional_routing.py` | pytest 미설치 환경 → 인라인 스크립트로 PASS 확인됨 |

---

## 3. 라우팅·응답 파이프라인 (v38)

```mermaid
flowchart TD
    IN[마스터 HUD 입력] --> CF[classify_input_layer]
    CF -->|critical emotion| REF[reflex Layer 1]
    CF -->|lightweight| REF
    CF -->|reasoning| CP[HwidoCognitiveProcessor.think]
    CP -->|critical detected| SKIP[return None]
    SKIP --> REF
    CP -->|OK| BRAIN[Brain generate_synthesis]
    REF --> EMP[build_critical_empathy_response]
    BRAIN --> SAN[v38_sanitize_for_master]
    EMP --> SAN
    SAN --> HUD[on_response_ready → HUD ChatFeed]
```

**Critical 키워드 예 (재정):** 대출, 금전적으로, 어려움이 많, 어려워, 월세, 연체 …  
**공감 응답 예:** 「마스터, 그 무게를 혼자 짊어지고 계셨군요. 들었어요.」(≤100자)

**일상 reflex (비-critical):** `hwido_unified_worker._reflex_reply` — 날씨/힘들/인사 등 짧은 풀 (v36/v37 유지)

---

## 4. 금지 패턴 (OutputSanitizer 2단계)

`hwido_output_sanitizer._FORBIDDEN_PATTERNS` + `strip_leak_for_master` 중복 방어:

- 연구정보가이드, Annual Review, Impact Factor, SCIE/SSCI/KCI  
- `local_pdf|`, `episode|`, `axis_label`, `oa+arxiv`, `translation|`  
- 「단서를 말씀드릴게요」, 「제 안에서 모아본」, 「학습한 자료에서 핵심」  
- critical 입력 + 응답 200자 초과 → 180자 단축 또는 empathy fallback  

**탐지 시:** `v38_safe_fallback(user_input)` → critical이면 공감 문장, 아니면 「마스터, 잠깐 결을 정리하고 다시 답해드릴게요.」

---

## 5. 검증 매트릭스 (마스터·젠스파크 공통)

| ID | HUD 입력 | 기대 | 자동 검증 |
|----|----------|------|-----------|
| V-1 | 금전적으로 어려워 / 대출… | 공감 ≤100자, 학술 메타 0 | ✅ 인라인 스크립트 PASS |
| V-2 | 오늘 너무 힘들어 | 짧은 공감, RAG 없음 | ⏳ HUD 수동 |
| V-3 | 오늘 날씨 좋다 | ≤150자, 빠른 reflex | ⏳ HUD 수동 |
| V-4 | 양자얽힘 설명해줘 | 200~500자, RAG OK, 메타 0 | ⏳ HUD 수동 (hashing 시 품질↓) |
| V-5 | 입력 중 연타 | freeze 0 | ⏳ HUD 수동 |
| V-6 | 부팅 5분 | [생명·학습] 등 로그 | ⏳ (`append_learning_log` no-op이면 파일 로그만) |
| V-7 | RAM>85% | 자율 치유 로그 | ⏳ 부하 유발 필요 |

### 5.1 마스터 HUD 테스트 순서

```powershell
cd "C:\Project HWIDO"
py hwido_launcher.py
```

1. `금전적으로 어려워`  
2. `오늘 날씨 좋다`  
3. `양자얽힘 설명해줘`  

**코드 변경 후:** AutoRestart가 `hwido_main.py` 등 감지 시 자동 재기동 — 불안정하면 런처 재실행.

### 5.2 인라인 자동 검증 (pytest 없음)

```powershell
cd "C:\Project HWIDO"
py -c "from hwido_emotional_resonance import detect_critical_emotion; from hwido_context_filter import classify_input_layer; from hwido_output_sanitizer import v38_sanitize_for_master; assert detect_critical_emotion('금전적으로 어려워')[0]=='financial_distress'; assert classify_input_layer('금전적으로 어려워')=='reflex'; assert 'Annual' not in v38_sanitize_for_master('Annual Review 연구정보가이드','금전적으로 어려워'); print('v38 P0 OK')"
```

---

## 6. 알려진 이슈·별도 처방 (v38 범위 밖)

| 이슈 | 로그/증상 | 처방 |
|------|-----------|------|
| 임베딩 hashing 폴백 | `[LocalEmbed] hashing(384) — RAG 품질 저하` | `py tools\v328_runtime_doctor.py` → `py tools\v326_warm_embeddings.py` |
| φ 낮음 / 뇌격 재구축 | HUD 상태줄 | 임베딩 복구 + 본체 캐시 무효화 후 재시작 |
| 학습 로그 HUD 미표시 | v25 HUD에서 log 패널 제거 | `append_learning_log` no-op — LifeCycle 로그는 `HwidoLifeCycle` logger 또는 파일 확인 |
| 「어려워」 광역 매칭 | `financial_distress`에 `어려워` 포함 | 「양자 설명하기 어려워」 오탐 가능 — 필요 시 키워드 정밀화 |

---

## 7. 환경·런타임 (변경 없음 / 참고)

- **런타임 오버라이드:** `logs/hwido_runtime_overrides.env` (v34b~광역학습·PDF 고속) — v38 전용 키 **추가 없음**  
- **v35 본체:** `HWIDO_V35_COGNITIVE=1` (기본) — critical 시 cognitive **스킵**으로 본체+RAG 경로 차단  
- **HUD 폰트:** `HWIDO_HUD_FONT_SCALE`, `HWIDO_HUD_FONT`, `HWIDO_HUD_3D_TILT` (`env_template.txt` 참고)

---

## 8. 젠스파크 후속 작업 제안

| 우선순위 | 작업 |
|----------|------|
| P0 | 마스터 HUD V-1~V-4 스크린샷·응답 원문 회귀 기록 |
| P0 | hashing → sentence-transformers 복구 확인 후 V-4 재측정 |
| P1 | `tools/v38_completion_report.py` + `logs/v38_completion_report.json` (v35 패턴 동일) |
| P2 | `어려워` 오탐 방지 — 문맥/부정어 게이트 또는 financial 전용 구문 매칭 |
| P2 | 무거운 DB/상태 갱신 `run_in_executor` 전수 감사 (P2-2 잔여) |

---

## 9. 관련 문서 (이전 스프린트)

| 문서 | 내용 |
|------|------|
| `logs/genspark_handoff_consolidated.md` | v34b~PDF 고속·광역학습 통합 |
| `logs/genspark_v36_misfire_casual_chat_report.md` | 일상 잡담 메타 누출 (v38과 동일 계열) |
| `logs/genspark_v35_cognitive_sovereign_report.md` | 본체 6채널 사고 |
| `logs/genspark_v34b_stability_report.md` | 네이버·튕김·입력렉 |

---

## 10. 완료 조건 체크리스트 (마스터 프롬프트 대비)

- [x] P0 코드 6항 + sanitizer 모듈  
- [x] P1 LifeCycle + BodyAutonomy + main 타이머  
- [x] P2 메인 스레드 워치독 (기본)  
- [ ] V-1 ~ V-7 HUD/부하 **전항 PASS** (마스터 확인)  
- [ ] 24h 무중단 · φ≥0.55 · surprise≤1.2  
- [ ] 임베딩 backend = `sentence-transformers`  

---

**전달 문구 (복사용):**

> HWIDO v38.0 Sovereign Digital Organism — 재정/건강 위기 입력은 reflex 공감 우선, 학술·RAG 메타는 `hwido_output_sanitizer`+`strip_leak_for_master`로 차단. LifeCycle(9요소)·BodyAutonomy·메인 워치독 통합 완료. 상세: `logs/genspark_v38_sovereign_organism_report.md`. HUD 3문항 회귀 및 임베딩 복구 확인 요청.
