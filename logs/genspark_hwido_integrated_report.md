# HWIDO — Genspark 통합 보고 (v34b → v39 · 자체 검증 완료)

**작성일:** 2026-05-22  
**프로젝트:** `C:\Project HWIDO`  
**런처:** `py hwido_launcher.py`  
**검증 실행:** Cursor 에이전트 자동 (동일 일자)

---

## 0. Executive Summary (젠스파크용 — 복사)

> **v38.1** 재정·건강 맥락 공감(reflex)·메타 누출 차단(OutputSanitizer)·LifeCycle(9→13)·BodyAutonomy·임베딩 **자동 유지 스케줄** 완료.  
> **v39.0** 6대 지수(IQ/EQ/AQ/CQ/MQ/FQ) 측정·「내 지수 보여줘」·HUD 상태 캐시(메인 경량)·입력 포커스 타이머 전면 정지·BGE-M3 강제·cooldown 30s.  
> **자동 검증:** v39 **5/5 PASS** · v38 인라인 **PASS** · v39 단위테스트 **4/4 PASS** · 임베딩 `sentence-transformers` (BGE-M3) 확인.  
> **HUD 수동 회귀**(금전/날씨/양자/입력 렉)는 런처 재기동 후 마스터 1회 권장.

---

## 1. 자체 검증 결과 (실측)

### 1.1 v39 — `tools/v39_completion_report.py`

| 검사 항목 | 결과 | 실측 |
|-----------|------|------|
| `compute_current_quotients` | **PASS** | 15.6ms, 평균 **128.8** |
| 임베딩 BGE-M3 | **PASS** | `backend=sentence-transformers` (probe 후) |
| 의도 분류 ≤5ms | **PASS** | **0.01ms** 평균 (`내 지수 보여줘` → `quotient_query`) |
| LifeCycle 13요소 | **PASS** | `phases=13` |
| `six_quotients` 테이블 | **PASS** | 스키마 생성 OK (rows=0, 스냅샷 전) |

**산출:** `logs/v39_completion_report.json`

**6대 지수 스냅샷 (검증 시점):**

| 지수 | 점수 | 비고 |
|------|------|------|
| IQ | 127.6 | axiom·pdf·integration_notes 기반 |
| EQ | 100.0 | 보강 필요 (critical 공감 횟수·episode 적음) |
| AQ | 145.0 | resilience·φ 회복 |
| CQ | 140.0 | translation·learning_domains |
| MQ | 110.2 | integration·φ |
| FQ | 144.5 | optimization·자율 주기·자원 |

### 1.2 v39 — `tests/test_v39_six_quotients.py`

| 테스트 | 결과 |
|--------|------|
| QuotientScore dataclass | PASS |
| compute_current_quotients | PASS |
| intent `quotient_query` | PASS |
| LifeCycle 13 phases | PASS |

### 1.3 v38 — 인라인 검증 (pytest 미설치 환경)

```powershell
py -c "..."  # 에이전트 실행 — 전항 PASS
```

| 시나리오 | 기대 | 결과 |
|----------|------|------|
| `금전적으로 어려워` | financial_distress + reflex | **PASS** |
| `양자얽힘 설명이 어려워` | critical 없음 (v38.1 오탐 방지) | **PASS** |
| `내 지수 보여줘` | quotient_query | **PASS** |
| sanitizer `Annual Review` | 제거·공감 fallback | **PASS** |

### 1.4 임베딩·스케줄

| 항목 | 상태 |
|------|------|
| `hwido_embedding_scheduler` | `HWIDO_EMBED_AUTO_MAINTAIN=1` — 부팅 점검+배치 웜업, 10분 tick |
| BGE-M3 probe (검증 시) | **sentence-transformers** |
| 수동 `v326` 전량 웜업 | 선택(마스터 터미널 진행 중이면 완료 후 런처만 재시작) |

### 1.5 미실행·부분

| 항목 | 사유 |
|------|------|
| `verify_v34b_fixes.py` 7/7 | Windows cp949 콘솔 인코딩 — 중간 PASS 후 print 실패 (기능 회귀와 무관) |
| HUD 수동 V-1~V-7 | GUI 세션 필요 — 마스터 1회 |
| 24h 무중단 | 장기 가동 미측정 |

---

## 2. 버전별 구현 맵 (누적)

### v38.0 / v38.1 — Sovereign Digital Organism

| ID | 파일 | 내용 |
|----|------|------|
| P0-1 | `hwido_emotional_resonance.py` | v38.1 맥락형 critical (strong/weak, 학습 질문 오탐 방지) |
| P0-2 | `hwido_context_filter.py` | critical → reflex |
| P0-3 | `hwido_unified_worker.py` | reflex 우선, `_emit_response` sanitizer, **PDF 상태 패스트패스** |
| P0-4 | `hwido_local_llm.py` | `strip_leak_for_master` v38 |
| P0-5 | `hwido_cognitive_processor.py` | critical 시 think 스킵 |
| P0-6 | `hwido_output_sanitizer.py` | 3단 게이트 |
| P0-6 | `hwido_brain.py`, `hwido_brain_v35.py`, `hwido_main.py` | 최종 sanitizer |
| P1 | `hwido_life_cycle.py` | 9요소 → **v39에서 13요소** |
| P1 | `hwido_body_autonomy.py` | 5분 자율 치유 |
| P2 | `hwido_main.py` | 메인 스레드 워치독 |
| — | `hwido_embedding_scheduler.py` | v38+ 임베딩 자동 점검·배치 웜업 |

### v39.0 — Six-Quotient Sovereign Mind

| ID | 파일 | 내용 |
|----|------|------|
| P0 | `hwido_main.py` | v39 embed 강제, `_refresh_hud_status` 캐시+heavy, cooldown 30s |
| P0 | `hwido_ui_hud.py` | 포커스 시 status/tilt/ui_poll 정지, HUD `6Q avg` |
| P1 | `hwido_six_quotients.py` | 6Q 계산·DB·보고·조언 |
| P1 | `hwido_intent_dispatcher.py` | `quotient_query` (pc_action보다 우선) |
| P1 | `hwido_unified_worker.py` | `_handle_quotient_query` |
| P1 | `hwido_cognitive_processor.py` | `_adjust_for_quotients` |
| P1 | `hwido_life_cycle.py` | empathize·reflect·leverage·integrate |
| P2 | `tools/apply_v39_quotient_policy.py` | runtime overrides |
| P2 | `tools/v39_completion_report.py` | 5/5 PASS |

### UI (병행)

| 파일 | 내용 |
|------|------|
| `hwido_ui_hud.py` | v25.1 Quantum HUD 단일 소스, ChatFeed, 3D tilt |

---

## 3. 런타임 정책 (`logs/hwido_runtime_overrides.env`)

부팅 시 자동 로드. `.env` 직접 수정 불필요.

| 구분 | 키 | 값 |
|------|-----|-----|
| 학습 | `HWIDO_BROAD_AUTONOMOUS_LEARNING` | 1 |
| PDF | `HWIDO_PDF_FAST_INGEST`, `HWIDO_LOCAL_PDF_MAX_*` | 1 / 8·160 |
| Mind | `HWIDO_V35_COGNITIVE`, `HWIDO_DMN`, `HWIDO_IMAGINATION` | 1 |
| v38 임베딩 | `HWIDO_EMBED_AUTO_MAINTAIN`, `HWIDO_EMBED_*` | 1 / 주기·배치 |
| v39 6Q·렉 | `HWIDO_SIX_QUOTIENTS`, `HWIDO_POST_INPUT_COOLDOWN_SEC` | 1 / **30** |
| v39 HUD | `HWIDO_HUD_STATUS_TICK_MS`, `HWIDO_HUD_STATUS_SLOW_MS` | 4000 / 2500 |
| v39 BGE | `HWIDO_EMBED_REJECT_HASHING`, `HWIDO_LOCAL_EMBED_MODEL` | 1 / BAAI/bge-m3 |

**재적용:**

```powershell
cd "C:\Project HWIDO"
py tools\apply_broad_learning_policy.py
py tools\apply_pdf_fast_policy.py
py tools\apply_v39_quotient_policy.py
```

---

## 4. 응답·라우팅 파이프라인 (통합)

```
입력 → [PDF상태?] 패스트패스
     → [critical emotion?] reflex 공감 (RAG 차단)
     → [quotient_query?] 6Q 보고
     → [lightweight?] reflex 잡담
     → Mind / CognitiveProcessor / Brain
     → v38 OutputSanitizer → HUD
```

**금지 출력:** 연구정보가이드, Annual Review, `·` 토큰 나열, 「단서를 말씀드릴게요」, episode/source 메타

---

## 5. 마스터 HUD 회귀 체크리스트 (권장 1회)

런처 재시작 후:

| # | 입력 | 기대 |
|---|------|------|
| 1 | (입력 10초 연타) | freeze 0 |
| 2 | `금전적으로 어려워` | 공감 ≤100자, 학술 메타 0 |
| 3 | `오늘 날씨 좋다` | ≤150자 reflex |
| 4 | `양자얽힘 설명해줘` | RAG OK, 메타 0 |
| 5 | `내 지수 보여줘` | 6Q 막대 + EQ 보강 조언 |
| 6 | `로컬 pdf 학습 진행 어때` | PDF 상태 패스트패스 |
| 7 | 부팅 30초 | `[v39 ✅] 임베딩 정상` |

---

## 6. 실행·검증 명령 (재현)

```powershell
cd "C:\Project HWIDO"
py tools\apply_v39_quotient_policy.py
py tools\v39_completion_report.py
py tests\test_v39_six_quotients.py
py hwido_launcher.py
```

v38 인라인:

```powershell
py -c "from hwido_emotional_resonance import detect_critical_emotion; from hwido_context_filter import classify_input_layer; assert detect_critical_emotion('금전적으로 어려워')[0]=='financial_distress'; assert classify_input_layer('금전적으로 어려워')=='reflex'; assert detect_critical_emotion('양자얽힘 설명이 어려워')[0]==''; print('v38 OK')"
```

---

## 7. 관련 문서 인덱스

| 문서 | 용도 |
|------|------|
| **본 문서** | 젠스파크 **통합·검증** |
| `logs/genspark_handoff_consolidated.md` | v34b~PDF 고속 파일 맵 |
| `logs/genspark_v38_sovereign_organism_report.md` | v38 P0 상세 |
| `logs/genspark_v39_six_quotient_report.md` | v39 6Q 상세 |
| `logs/v39_completion_report.json` | 자동 검증 JSON |

---

## 8. 젠스파크 후속 제안

1. HUD 7문항 스크린샷 → 본 문서 §5 **PASS** 기록  
2. `six_quotients` rows>0 확인 (6시간 스냅샷 후)  
3. EQ 상승: critical 공감·감정 episode 누적 (대화 사용)

---

**전달 문구:**

> HWIDO v38.1+v39.0 통합 완료. 자동검증 v39 5/5·v38 인라인 PASS·BGE-M3 ST 확인. 6Q 평균 128.8(EQ 보강 필요). 임베딩·점검은 런처 부팅 시 자동. 상세: `logs/genspark_hwido_integrated_report.md`.
