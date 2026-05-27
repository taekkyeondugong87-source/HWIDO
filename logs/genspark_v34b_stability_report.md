# HWIDO v34.0b 안정화 패치 — Genspark 통합 보고 (전체 테스트)

**일자:** 2026-05-21  
**프로젝트:** `C:\Project HWIDO`  
**스프린트:** v34.0b — PC URL·튕김·입력 렉  
**선행:** v34.0 Zero-Lag / Independent Lifeform (`logs/genspark_v34_zero_lag_report.md`)

---

## 0. Executive Summary

> **마스터 3대 이슈(네이버 미오픈·.env 재시작 튕김·입력 렉) 패치 완료.** 전용 테스트 **7/7 PASS**. 회귀 스위트 **v34 completion 13/13**, **독립성 시뮬 2/2**, **module wiring 8/8**, **core5 5/5**, **v328 cognition PASS**, **natural work orders 4/4**. CLI 임베딩은 **sentence-transformers OK** — **런처 프로세스는 재시작 전까지 hashing 폴백 가능**(A-1_embedding=false in v34_progress.json).

---

## 1. 마스터 이슈 → 원인 → 수정

| # | 증상 | 1차 원인 | 수정 | 검증 |
|---|------|----------|------|------|
| 1 | 크롬만 열리고 네이버 안 열림 | `chrome.exe` 단독 실행, URL 미전달 | `hwido_pc_intent._resolve_launch_url` + `Popen([exe, url])` | verify_v34b **PASS** (mock) |
| 2 | 명령 후 프로그램 튕김 | `SelfModifyAgent`가 `.env` 수정 → `hwido_auto_restart` exit 42 | `hwido_runtime_env.py` → `logs/hwido_runtime_overrides.env`만 기록 | verify_v34b **PASS** (.env mtime 불변) |
| 3 | 채팅 입력·선택 시 렉 | 포커스 중 3s마다 `_refresh_hud_status` (DB·뇌·임베딩) 메인 스레드 | 입력 포커스 시 status timer **정지** + early return + QTextDocument block limit | 코드 반영 (HUD 수동 체감은 재시작 후) |

### 1.1 복합 명령 실측 (분류)

입력: `안녕 휘도야 너 응답 좀 빠르게 해주고 크롬 켜서 네이버 띄워줘`

| 분할 파트 | 의도 | URL |
|-----------|------|-----|
| `…빠르게` | `self_modify` | — |
| `크롬 켜서 네이버 띄워줘` | `pc_action` | `https://www.naver.com` |

---

## 2. 변경 파일 (v34.0b)

| 파일 | 변경 요약 |
|------|-----------|
| `hwido_pc_intent.py` | 사이트 별칭(네이버/구글/유튜브/다음) → URL, 크롬·엣지 launch 시 URL 인자 |
| `hwido_runtime_env.py` | **신규** — 세션 오버라이드 load/save (AutoRestart 미감시) |
| `hwido_self_modify_agent.py` | `.env` 직접 수정 제거 → `set_runtime_override` |
| `hwido_main.py` | `start_os()`에서 `load_runtime_overrides()`; HUD status 입력 포커스 시 skip |
| `hwido_ui_hud.py` | FocusIn → status timer stop; chat/log `setMaximumBlockCount` |
| `tools/verify_v34b_fixes.py` | **신규** — 7항목 자체 테스트 |

### 2.1 Self-Modify 저장 경로 (중요)

| 이전 | 이후 |
|------|------|
| `.env` + `.env.bak` | `logs/hwido_runtime_overrides.env` |
| AutoRestart → **튕김** | 재시작 **없음** (파일 미감시) |
| 즉시 반영 | `os.environ` + 부팅 시 `load_runtime_overrides()` |

`.env`는 마스터가 직접 편집할 때만 AutoRestart 대상.

---

## 3. 전체 테스트 매트릭스 (2026-05-21 일괄 실행)

### 3.1 v34.0b 전용

```powershell
py tools\verify_v34b_fixes.py
```

| # | 항목 | 결과 |
|---|------|------|
| 1 | 네이버/구글 URL 해석 + detect_pc_action | ✅ PASS |
| 2 | chrome.exe + URL 인자 (dry mock) | ✅ PASS |
| 3 | .env mtime 미변경 + runtime override | ✅ PASS |
| 4 | SelfModifyAgent → overrides 파일 | ✅ PASS |
| 5 | 복합 명령 + PC 파트 네이버 URL | ✅ PASS |
| 6 | AutoRestart overrides 미감시 | ✅ PASS |

**합계: 7 PASS / 0 FAIL (≈0.4s)**  
로그: `logs/_test_v34b_fixes.txt`

---

### 3.2 런타임·독립성·완성도

| 스크립트 | 결과 | 산출 |
|----------|------|------|
| `py tools\v328_runtime_doctor.py` | ✅ torch OK, **embedding_backend=sentence-transformers** | `logs/_test_runtime_doctor.txt` |
| `py tools\v34_completion_report.py` | ✅ **13/13** | `logs/v34_progress.json` (갱신) |
| `py tools\v34_independence_sim.py` | ✅ **2/2** sim_pass, deep≥200 | `logs/v34_independence_sim.json` |
| `py scripts\verify_module_wiring.py` | ✅ **8/8** | `logs/_test_v34_completion.txt` |
| `py scripts\verify_core5.py` | ✅ **5/5** (PC 50패턴, 한셀 launch, novelty) | 동일 |

**독립성 시뮬 상세 (API 키 0):**

| 경로 | chars | 엔진 | 시간 |
|------|-------|------|------|
| ReasoningCore deep | 400 | 자체추론 | 0.15s |
| Brain cascade | 397 | HwidoReasoning (자체추론) | 13.45s |

`단편을 모아` 금지 템플릿: **0건**

---

### 3.3 단위·인지 회귀

| 스위트 | 결과 |
|--------|------|
| `tests/test_v328_cognition.py` | ✅ 종합 0.91, R1 오버헤드 31.8ms ≤200ms |
| `tests/test_v34_independence.py` (5함수) | ✅ 5/5 |
| `tests/test_natural_work_orders.py` (4함수) | ✅ 4/4 |

로그: `logs/_test_v328.txt`, `logs/_test_natural.txt`

---

### 3.4 종합 PASS 표

| 영역 | PASS | TOTAL |
|------|------|-------|
| v34.0b fixes | 7 | 7 |
| v34 completion | 13 | 13 |
| independence sim | 2 | 2 |
| module wiring | 8 | 8 |
| core5 | 5 | 5 |
| v34 independence unit | 5 | 5 |
| v328 cognition | 1 suite | PASS |
| natural work orders | 4 | 4 |
| **자동화 합계** | **44+** | **44+** |

---

## 4. 잔여 리스크 (런타임 vs CLI)

| ID | 현상 | CLI/도구 | 런처 HUD (재시작 전) | 처방 |
|----|------|----------|----------------------|------|
| **R1** | `⚠️ 임베딩폴백` / hashing(384) | doctor → **ST OK** | `v34_progress.json` **A-1_embedding: false** | 런처 **완전 재시작** 후 `py tools\v326_warm_embeddings.py` |
| **R2** | Ollama LocalLLM 12s 타임아웃 | sim에서 Brain→ReasoningCore 폴백 OK | 부하 시 지연 | `HWIDO_LLM_HARD_TIMEOUT_SEC` overrides 또는 lighter 모델 |
| **R3** | Python 3.14 + Chroma 비활성 | Memory 로그 정상 | SQLite 정본 | 장기: `scripts/setup_py312_venv.bat` |

**핵심:** 임베딩·패치 반영은 **코드 저장만으로는 부족** — `py hwido_launcher.py` **재기동** 필수.

---

## 5. Genspark 시뮬레이션 체크리스트 (v34.0b)

### A. PC·URL (신규) — 자동 PASS

| ID | 명령 | 기대 | 자동 |
|----|------|------|------|
| **P1** | `크롬 켜서 네이버 띄워줘` | chrome + `https://www.naver.com` | ✅ mock |
| **P2** | 복합 `…빠르게 해주고 크롬…네이버` | self_modify + pc, URL | ✅ |
| **P3** | `엣지로 구글 열어줘` | google.com | ✅ URL 해석 |

### B. 안정성 (신규) — 자동 PASS

| ID | 시나리오 | 기대 | 자동 |
|----|----------|------|------|
| **S1** | 「응답 빠르게」self_modify | **exit 42 없음** | ✅ overrides only |
| **S2** | `.env` mtime | 변경 없음 | ✅ |
| **S3** | overrides 파일 | `logs/hwido_runtime_overrides.env` | ✅ (테스트 시 생성) |

### C. HUD 수동 (재시작 후)

| ID | 동작 | 기대 |
|----|------|------|
| **U1** | 입력창 10초 타이핑 | status bar 정지, 렉 감소 |
| **U2** | 채팅 영역 텍스트 선택 | HTML 블록 cap으로 가벼움 |
| **U3** | 동일 복합 명령 | 네이버 탭 + 프로세스 유지 |
| **U4** | status bar | `임베딩:ST` (warm 후) |

### D. 회귀 (기존 v34)

| ID | 명령 | 기대 |
|----|------|------|
| **I1~I3** | API 0 독립성 | ✅ sim 2/2 |
| **N1** | `!신경` | 5영역 SVG |
| **Z1** | `HWIDO.` | ≤1s ping |

---

## 6. 마스터 실행 순서 (권장)

```powershell
cd "C:\Project HWIDO"

# 1) 패치 반영 — 런처 완전 종료 후
py hwido_launcher.py

# 2) 임베딩 warm (HUD 폴백 제거)
py tools\v326_warm_embeddings.py

# 3) 재검증 (선택)
py tools\verify_v34b_fixes.py
py tools\v328_runtime_doctor.py
py tools\v34_completion_report.py
```

**HUD 확인 문장:**  
`크롬 켜서 네이버 띄워줘`  
`안녕 휘도야 응답 빠르게 해주고 크롬 켜서 네이버 띄워줘`

---

## 7. `.env` 권장 (변경 없음 + overrides)

기존 유지 + 런타임 overrides가 덮어씀:

```
HWIDO_LOCAL_EMBEDDINGS=1
HWIDO_LOCAL_EMBED_MODEL=BAAI/bge-m3
HWIDO_AUTO_PULL=1
HWIDO_POST_INPUT_COOLDOWN_SEC=18
HWIDO_CASCADE_CLOUD_BUDGET_SEC=20
```

Self-modify로 바뀐 값 예: `HWIDO_LLM_HARD_TIMEOUT_SEC=25` → `logs/hwido_runtime_overrides.env`

---

## 8. 산출물 목록 (Genspark 인용용)

| 경로 | 설명 |
|------|------|
| `logs/genspark_v34b_stability_report.md` | **본 문서** |
| `logs/_test_v34b_fixes.txt` | v34.0b 7항목 |
| `logs/_test_runtime_doctor.txt` | ST 백엔드 JSON |
| `logs/_test_v34_completion.txt` | v34 13/13 + wiring + core5 |
| `logs/_test_v34_indep_sim.txt` | 독립성 2/2 |
| `logs/_test_v328.txt` | 인지·v34 unit |
| `logs/_test_natural.txt` | 자연어 작업 4/4 |
| `logs/v34_independence_sim.json` | 시뮬 JSON |
| `logs/v34_progress.json` | A-2 Ollama ok, A-1 embedding **런처 재시작 후 재측** |
| `tools/verify_v34b_fixes.py` | 재실행 스크립트 |

---

## 9. 한 줄 결론 (Genspark paste)

**v34.0b:** 네이버 URL 크롬 인자 전달·self-modify가 `.env` 대신 `logs/hwido_runtime_overrides.env` 사용(튕김 제거)·입력 포커스 시 HUD 폴링 정지. **자동 테스트 44+ PASS.** CLI 임베딩 ST OK. **런처 재시작 + v326 warm** 후 HUD `임베딩:ST`·네이버·무튕김 수동 확인.

---

*Generated after full test battery — HWIDO v34.0b stability sprint.*
