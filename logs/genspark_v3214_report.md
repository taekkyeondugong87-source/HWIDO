# HWIDO v32.11~v32.14 통합 검증 보고 — Genspark 전달용

**일자:** 2026-05-20  
**환경:** Windows 11, Python 3.14.3, `C:\Project HWIDO`  
**보고 목적:** 마스터·커서 공동 검증 결과 + 100회 시뮬 재요청

---

## 1. 스프린트 요약

| 버전 | 핵심 | 상태 |
|------|------|------|
| v32.11-D/R/P | 헌장·sub-agent·PDF P1(7건)·DELETE=1 | ✅ |
| v32.12 | 거짓 템플릿 제거·fast-path·임베딩 HUD·hashing RAG 거부 | ✅ 코드 |
| v32.13 | ReasoningCore 4단 추론 (LLM 실패 시) | ✅ 테스트 |
| v32.14 | 영문→한국어 자기화·코퍼스 가이드·한글 PDF 우선 | ✅ 신규 |

---

## 2. 마스터 본질 진단 (재확인)

- **데이터:** `local_pdf` 청크 다수, **영문 비중 ~95%** → 한국어 사고·RAG 빈손
- **증상(과거):** “단편을 모아 말씀드릴게요” 템플릿 고정
- **대응:** v32.12 정직 폴백 + v32.13 자체 추론 + v32.14 `translation|*` 자기화

---

## 3. 자동 테스트 결과 (커서 실행, 2026-05-20)

| 테스트 | 결과 |
|--------|------|
| `tests/test_v328_cognition.py` (휴리스틱) | **0.91** PASS (≥0.7) |
| sub-agent mock 오버헤드 | **~31ms** PASS (≤200ms) |
| `tests/test_v3213_reasoning.py` | 2/3 질문 ReasoningCore 응답, **“단편을 모아” 0건** |
| `tests/test_v3214_translation.py` | 영문 후보 탐지 PASS, 가이드·용어사전 PASS |
| PDF 경로 | `C:\Project HWIDO\local_corpus\pdf` 일치 |
| P1 never_attempted | 7/7 완료 |
| `DELETE_AFTER_INGEST` | 1 — 스캔본 3건 deleted 로그 확인 |
| CLI 임베딩 probe | `sentence-transformers` + BGE-M3 가능 |
| **런처 warm-up** | **hashing(384) 관측** — ST와 프로세스 불일치 잔존 |

---

## 4. v32.14 구현 상세

### 4.1 `hwido_translation_engine.py`
- 영문 `local_pdf|%` 청크 (`english_ratio > 0.5`) → `translation|{원본id}` 로 `korean_imprint` 저장
- LLM 가용 시 3–4문장 한국어 요약, 불가 시 국립국어원 용어 사전 매핑

### 4.2 `hwido_korean_corpus_downloader.py`
- 9개 공공 자료원 가이드 (`!한국어자료`)

### 4.3 통합
- **HUD:** `!한국어자료`, `!번역` / `!한국어자기화`
- **자율 루프:** 3주기마다 번역 배치 5건 (`HWIDO_TRANSLATION_ENGINE=1`)
- **ReasoningCore 회수:** `translation|%` 최우선
- **PDF 인제스트:** 파일명 한글 PDF 우선

---

## 5. Genspark 시뮬레이션 시나리오 (필수)

### 응답·인지 (v32.12~13)
- **J:** “사람과 의사소통에서 가장 중요한게…” → “단편을 모아” **금지**
- **K:** hashing 시 RAG None → 정직 폴백 또는 ReasoningCore
- **L:** ST 복구 후 동일 질문 → 한국어 단편·translation 우선 회수

### 한국어 가속 (v32.14)
- **M:** `!번역` 실행 → `imprinted ≥ 1` (또는 found>0 + glossary)
- **N:** 3자율 주기 후 `translation|*` 행 증가
- **O:** `!한국어자료` → 9개 자료원 가이드 출력

### PDF·헌장 (기존)
- **H/I:** 헌장·PC intent
- **P1:** never_attempted 7건 청크 >0
- **DELETE:** 완료 PDF 폴더 제거

---

## 6. 잔여 블로커·권고

| 우선순위 | 이슈 | 처방 |
|----------|------|------|
| P0 | 런처 hashing vs CLI ST | `.env` `HWIDO_LOCAL_EMBEDDINGS=1`, 재기동, `py tools\v326_warm_embeddings.py`, HUD `임베딩:ST` |
| P1 | 영문 코퍼스 95% | v32.14 자율 번역 + 마스터 `!한국어자료` 5단계 수집 |
| P2 | 대형 PDF 8권 진행 중 | 자율 인제스트·dup 진행 보정으로 완료 후 삭제 |

---

## 7. 종합 판정 (커서 1차)

| 영역 | 점수/상태 | v32.14 공식 태그 |
|------|-----------|------------------|
| 코드·단위 테스트 | PASS | 부분 충족 |
| 응답 정직성 (v32.12) | PASS | 충족 |
| 자체 추론 (v32.13) | PASS (오프라인) | 충족 |
| 한국어 가속 (v32.14) | 구현·단위 PASS | **런타임 ST+번역 누적 후 재평가** |
| 휴리스틱 인지 | 0.91 | PASS |

**Genspark 권고 선행 조건:**  
1) 런처 `embedding_backend = sentence-transformers`  
2) `translation|*` 행 10건 이상 누적  
3) 시나리오 J~O 합격  

→ 충족 시 **v32.14 공식**, 미충족 시 **P0 임베딩만 미세조정**.

---

## 8. 마스터 즉시 확인 (HUD)

```
!한국어자료
!번역
```

상태바: `🧠자체추론` | `임베딩:ST` (또는 `⚠️임베딩폴백` 시 P0)

---

**보고자:** Cursor AI (HWIDO 시니어 엔지니어)  
**첨부 로그:** `logs/v328_cognition.json`, `logs/v3211_reingest_report.json`
