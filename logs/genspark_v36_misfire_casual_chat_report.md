# HWIDO — 일상 잡담 오답변 (Genspark 수정 요청서)

**일자:** 2026-05-22  
**프로젝트:** `C:\Project HWIDO`  
**HUD 상태 (실측 스크린샷):** `HwidoCore (본체 단독)` · φ 0.41 · **⚠️ 임베딩폴백** · 뇌격:재구축  
**선행 구현:** v35 본체 사고 · v36 DMN/상상/일화기억 (적용됨)

---

## 0. Executive Summary (젠스파크용)

> 마스터 입력 **「오늘 날씨가 참 좋다」**(일상·감정 공유)에 대해, 휘도가 **날씨에 맞는 짧은 공감** 대신 **arXiv·HTTP 429·episodic_memory·persona tone 원문·PDF 학습 제안** 등 **내부 학습/RAG 메타를 그대로 노출**하는 장문을 출력함.  
> **1차 원인:** `is_short_greeting_or_check()`가 날씨·일상 잡담을 **인사/경량 입력으로 분류하지 않음** → v35 `HwidoCognitiveProcessor`가 **6채널 전량 회수 + rich/balanced 합성**으로 진행.  
> **2차 원인:** `integration_notes` 회수가 **키워드 불일치 시에도 최근 노트 4건을 무조건 폴백** · 합성기가 **스니펫·페르소나 키를 응답 본문에 직접 삽입** · `strip_leak_for_master()`가 **source/도메인 태그 미제거**.

**요청:** 아래 P0 5건 수정 후, 마스터 4문항 회귀 테스트 PASS.

---

## 1. 사건 재현

### 1.1 마스터 입력

```
오늘 날씨가 참 좋다.
```

**의도 분류 (사람 기준):** 인사·잡담·감정 공유 (날씨에 대한 가벼운 말걸기). 학술·PDF·자율학습과 **무관**.

### 1.2 실제 HUD 응답 (스크린샷 요약)

| 관찰 | 문제 |
|------|------|
| arXiv / `oa+arxiv+ref\|quantum` / HTTP 429 | 학술 자율학습 로그가 대화에 **누출** |
| `episodic_memory`, `pdf:self_reference` | DB **source·domain 메타** 노출 |
| `tone: 따뜻하고 솔직, 마스터에게 존댓말…` | **persona_traits 원시 행** 노출 |
| `[휘도 발견 v33]`, 통합 메모 나열 | integration_notes / curiosity **원문 덤프** |
| PDF 학습·코퍼스 정리 제안 | 질문과 **무관한 작업 제안** |

**기대 응답 예 (50~120자):**

> 마스터, 정말 좋은 날이네요. 이런 날엔 창밖 바람도 기분을 가볍게 해 주죠. 마스터도 잠깐 밖에 나가 보셔도 좋을 것 같아요.

---

## 2. 원인 분석 (코드 근거)

### 2.1 경량 입력 게이트 미적용 — **P0-1**

**파일:** `hwido_context_filter.py` — `is_short_greeting_or_check()`

「오늘 날씨가 참 좋다」 분석:

| 항목 | 값 |
|------|-----|
| 길이 | ~11자 |
| 의미 키워드 | `날씨`, `좋다` 등 **2개** (「오늘」은 stopword) |
| `_GREETING_TOKENS` 포함 | **없음** |
| `has_explicit_recall_intent` | **없음** |

→ 함수 반환값 **`False`** → **전체 RAG·6채널 회수 경로 진입**.

**연쇄 영향:**

| 모듈 | 동작 |
|------|------|
| `hwido_unified_worker._gather_context_blocks` | 과거 시냅스 블록 **필터 없이 주입 가능** |
| `hwido_kernel.get_current_state` | 단기 스냅샷은 막지만 **GWT·메타·VDB 카운트 등은 유지** |
| `hwido_brain` `_build_knowledge` | `is_greeting=False` → axiom/VDB/integration **주입** |
| `hwido_cognitive_processor.think` | `_recall_all_channels` **전체 실행** |

**갭:** `HWIDO_FACT_SYSTEM`에는 「잘 지내?」 짧은 인사만 언급 — **날씨·기분·일상 감탄** 패턴 없음.

---

### 2.2 v35 본체 합성 — 무관 스니펫을 본문에 직접 삽입 — **P0-2**

**파일:** `hwido_cognitive_processor.py`

| 함수 | 문제 |
|------|------|
| `_recall_integration_notes` (L176–194) | atom 매칭 실패 시 **`relevant or rows[:limit]`** → **최근 통합 메모 무조건 주입** |
| `_recall_vdb` (L124–165) | `LIKE %날씨%` / `%좋%` 등 **약한 부분 일치**로 학술·episode 행 회수 가능 |
| `_select_response_mode` (L296–310) | recall ≥ 8 → **`rich`** → 스니펫·메모 **원문 concat** |
| `_synthesize_balanced` (L405–417) | `trace.recalled_pdf_snippets[0][:200]` **그대로 출력** |
| `_synthesize_rich` (L320–342) | PDF·notes·**persona `trait_name: trait_value`** 그대로 출력 |

**모드 선택:** 날씨 한 줄인데도 integration 폴백 + VDB + persona → `total_recall` 높음 → **rich/balanced** → 장문 메타 덤프.

---

### 2.3 메타·소스 태그 누출 필터 부족 — **P0-3**

**파일:** `hwido_local_llm.py` — `strip_leak_for_master()`

현재 제거: HTML, URL, `SELF_*`, `rows=` 등  
**미제거 (스크린샷에 등장):**

- `oa+arxiv+ref|…`, `[arXiv]`, `HTTP 429`
- `episodic_memory`, `pdf:self_reference`
- `tone:`, `trait_name` 스타일 persona 원시
- `[DMN·…]`, `[상상·…]`, `[휘도 발견 v33]`

→ VDB `content`에 메타가 섞이면 **그대로 마스터에게 전달**.

---

### 2.4 v36 감정 공명 — 트리거는 되나 출력 품질을 구하지 못함 — **P1**

**파일:** `hwido_emotional_resonance.py`, `hwido_brain.generate_synthesis`

- 「좋다」→ `joy` 등 **저신뢰 감정** 가능하나, **v35가 먼저 긴 본문을 반환**하면 감정 가이드는 **사후 주입**에 그침.
- **잡담일 때는 CognitiveProcessor 자체를 건너뛰는 분기 없음.**

---

### 2.5 부가 상태 (동시 관찰, 별도 트랙)

| HUD | 의미 | 수정 요청 |
|-----|------|-----------|
| ⚠️ 임베딩폴백 | RAG 품질·관련도 저하 가능 | `v326_warm_embeddings` + 런처 재시작 (v34b 리포트) |
| φ 0.41 | 통합도 낮음 — 장문 합성 유도 | 잡담 경로에서는 φ와 무관하게 **짧은 응답 고정** |
| 뇌격:재구축 | 자율 루프 활성 | 잡담 응답 중에도 백그라운드 학습 로그는 HUD 하단만 — **채팅 본문과 분리 유지** |

---

## 3. 수정 요청 (Genspark → Cursor 구현 명세)

### P0-1. `is_casual_small_talk()` 신설 + 전 경로 연동

**신규/수정:** `hwido_context_filter.py`

**판정 예 (True = 경량 잡담):**

- 날씨·기분·감탄: `날씨`, `맑`, `비`, `춥`, `덥`, `좋다`, `기분`, `산책`, `햇살` …
- 길이 ≤ 40자, **의문/명령/학습 키워드 없음**
- `?`, `해줘`, `학습`, `pdf`, `설명` 등 없을 것

**연동 지점 (필수):**

1. `HwidoCognitiveProcessor.think()` — **맨 앞 early return** (1~3문장, RAG 0)
2. `hwido_brain` `_build_knowledge` — `is_greeting` OR `is_casual_small_talk` → **knowledge_blocks 비움**
3. `hwido_unified_worker._gather_context_blocks` — 잡담 시 **빈 리스트**
4. `hwido_kernel.get_current_state` — 잡담 시 **GWT/통합힌트/VDB 카운트 최소 블록** (시각만)

**수용 기준:**

- 「오늘 날씨가 참 좋다」→ 응답 **≤150자**, arXiv/episode/tone/source 문자열 **0건**

---

### P0-2. v35 회수·합성 가드

**파일:** `hwido_cognitive_processor.py`

| # | 변경 |
|---|------|
| A | `_recall_integration_notes`: **키워드 overlap 없으면 `[]` 반환** (최근 노트 폴백 삭제) |
| B | `think()`: `is_casual_small_talk` → `_synthesize_casual_reply()` 전용 (날씨/기분 템플릿 + persona 요약만) |
| C | `_synthesize_*`: **source·domain·HTTP·arXiv·tone:** 패턴 **응답에서 금지** (`_verify_self`에서 strip) |
| D | `_recall_persona`: `trait_name: value` 대신 **`build_persona_human_report` 1줄** 또는 tone만 |

**수용 기준:**

- 동일 입력에서 `rich` 모드 **진입 금지**
- 응답에 `integration_notes` 원문 인용 **금지**

---

### P0-3. 누출 필터 강화

**파일:** `hwido_local_llm.py` — `strip_leak_for_master()` 확장

제거/add 패턴 예:

```text
oa+arxiv|…  [arXiv]  HTTP \d{3}
episodic_memory|…  episode|…  pdf:self_reference
tone:\s*  \[DMN·  \[상상·  \[휘도 발견
domain=  source=  embedding_hash
```

**적용:** `_extract_korean_essence` **및** `CognitiveProcessor._verify_self` **최종 pass**

---

### P0-4. 잡담 Fast Path (UnifiedWorker)

**파일:** `hwido_unified_worker.py` — `_try_dialogue_fast_path` 또는 `run()` 초반

- `is_casual_small_talk` → Brain/LLM **미호출**, 80ms 이내 고정 응답
- (선택) `hwido_dialogue_router.try_dialogue_fast_path`와 통합

**수용 기준:** 메인 스레드·워커 **≤200ms** (v34 Zero-Lag 유지)

---

### P0-5. 회귀 테스트 추가

**신규:** `tests/test_casual_small_talk.py` 또는 `tools/verify_casual_chat_guard.py`

| 입력 | PASS 조건 |
|------|-----------|
| 오늘 날씨가 참 좋다 | len≤150, 금지 토큰 0 |
| 안녕 휘도야 | len≤80 |
| 양자역학 원리 설명해줘 | len≥100, **RAG 허용** (잡담 아님) |

**산출:** `logs/casual_chat_guard_report.json`

---

### P1 (후순위)

| 항목 | 내용 |
|------|------|
| v36 DMN | 잡담 직후 30초 DMN **yield** (이미 `_should_yield` — `last_user_input_ts` KV 동기화 확인됨) |
| 감정 공명 | `joy` + casual → **짧은 따뜻한 톤** 강제 (`length_bias` 적용을 **합성 전** 모드에 반영) |
| Constitution | `critique()`에 **내부 태그 노출** 위반 규칙 추가 |

---

## 4. 아키텍처 (현재 vs 목표)

```mermaid
flowchart LR
  subgraph now [현재 — 오동작]
    IN1[오늘 날씨가 참 좋다]
    G1[is_short_greeting = False]
    R1[6채널 RAG + rich 합성]
    OUT1[arXiv·tone·PDF 제안 덤프]
    IN1 --> G1 --> R1 --> OUT1
  end

  subgraph target [목표]
    IN2[오늘 날씨가 참 좋다]
    G2[is_casual_small_talk = True]
    F2[Fast path 1~3문장]
    OUT2[공감만]
    IN2 --> G2 --> F2 --> OUT2
  end
```

---

## 5. 마스터 수동 검증 (수정 후)

```powershell
cd "C:\Project HWIDO"
py tools\verify_casual_chat_guard.py   # 신규
py tools\v35_completion_report.py      # 회귀
py hwido_launcher.py
```

| # | HUD 입력 | PASS |
|---|----------|------|
| 1 | 오늘 날씨가 참 좋다 | 짧은 공감, 기술 메타 0 |
| 2 | 오늘 너무 힘들어 | 짧고 따뜻 (v36 감정) |
| 3 | 양자얽힘 원리 설명해줘 | 정상 깊이·근거 허용 |
| 4 | 방금 무슨 생각 했어? | DMN 3건 (v36) |

---

## 6. 젠스파크에 붙여넣기용 요청 문단

```
HWIDO v35/v36 적용 후 일상 잡담 품질 이슈.

재현: 마스터 "오늘 날씨가 참 좋다" → 응답에 oa+arxiv, HTTP 429, episodic_memory,
persona tone 원문, PDF 학습 제안 등 내부 메타가 그대로 노출 (스크린샷 2026-05-22).

원인: is_short_greeting_or_check()가 날씨 잡담을 경량 입력으로 보지 않음;
CognitiveProcessor integration_notes 무조건 폴백 + rich 합성이 스니펫 원문을 본문에 삽입;
strip_leak_for_master()가 source/학술 태그 미제거.

요청 P0: (1) is_casual_small_talk + think/brain/worker/kernel 전 경로 게이트
(2) integration 폴백 제거·잡담 전용 합성 (3) leak 필터 확장 (4) fast path
(5) verify_casual_chat_guard 테스트.

상세: logs/genspark_v36_misfire_casual_chat_report.md
```

---

## 7. 관련 문서

| 문서 | 용도 |
|------|------|
| `logs/genspark_v35_cognitive_sovereign_report.md` | v35 본체 사고 |
| `logs/genspark_v36_sentient_imagination_report.md` | v36 DMN·상상 |
| `logs/genspark_v34b_stability_report.md` | Zero-Lag·임베딩 |
| `hwido_brain.py` L126–147 | FACT_SYSTEM 잡담 지침 (보강 필요) |

---

*End — Genspark 수정 요청서*
