# HWIDO v39.0 — Six-Quotient Sovereign Mind (Genspark 전달용)

**일자:** 2026-05-22  
**선행:** v38.1 감정·임베딩 스케줄 · v37 Mind · v36 DMN

## 0. Executive Summary

> v39: **6대 지수** + HUD 렉 박멸 + BGE-M3 강제. **자체 검증 5/5 PASS** (`logs/v39_completion_report.json`). 통합: `logs/genspark_hwido_integrated_report.md`.

## 0b. 자체 검증 (2026-05-22)

| 항목 | 결과 |
|------|------|
| v39_completion_report | **5/5 PASS** |
| test_v39_six_quotients | **4/4 PASS** |
| 임베딩 backend | sentence-transformers |
| 6Q 평균 | 128.8 (EQ 100 — 보강 필요) |
| 의도 `내 지수 보여줘` | quotient_query 0.01ms |

## 1. 신규·변경 파일

| 파일 | 역할 |
|------|------|
| `hwido_six_quotients.py` | 6Q 계산·캐시·DB `six_quotients`·보고서 |
| `hwido_main.py` | `_refresh_hud_status` 캐시+heavy 스레드, v39 embed, cooldown 30s, 6Q 스냅샷 |
| `hwido_ui_hud.py` | 포커스 시 status/tilt/ui_poll 정지, HUD `6Q avg` |
| `hwido_intent_dispatcher.py` | `quotient_query` (pc_action보다 우선) |
| `hwido_unified_worker.py` | `_handle_quotient_query` |
| `hwido_life_cycle.py` | empathize/reflect/leverage/integrate |
| `hwido_cognitive_processor.py` | `_adjust_for_quotients` |
| `tools/apply_v39_quotient_policy.py` | runtime overrides 적용 |
| `tools/v39_completion_report.py` | 자동 검증 JSON |

## 2. 마스터 검증

```powershell
cd "C:\Project HWIDO"
py tools\apply_v39_quotient_policy.py
py hwido_launcher.py
py tools\v39_completion_report.py
py tests\test_v39_six_quotients.py
```

HUD: `내 지수 보여줘` · 입력 중 렉 0 · `[v39 ✅] 임베딩 정상`
