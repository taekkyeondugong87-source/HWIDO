로컬 PDF 학습 폴더 (HWIDO)
========================

이 폴더에 넣은 .pdf · .json 파일을 스캔합니다(하위 폴더는 스캔하지 않음).
JSON은 text/content/body 등 필드를 평문으로 펼쳐 PDF와 동일하게 청크·임베딩됩니다.

- 무료·공개·퍼블릭 도메인, 또는 본인에게 복사·보관·이런 용도의 학습이 허용된 자료만 넣어 주세요.
- 동일 본문은 저장 시 스킵되고, 주기 끝에 SQLite에서 중복 행을 정리합니다. `local_corpus|library_index` 색인으로 문서별 상태가 한눈에 들어가게 합니다.
- `.env`에 `HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST=0`이면 학습이 끝나도 원본 PDF를 지우지 않습니다(기본은 1=완료·추출불가 시 삭제).
- v32.16: 학습 완료본은 매 인제스트 전후 **스윕**으로 삭제(레거시 expected=-1 포함). HUD: `!pdf정리` 또는 `py tools/sweep_pdf_retire.py`
- 기본 경로: 프로젝트 `local_corpus/pdf` (이 폴더).
- 다른 경로를 쓰려면 .env 에 `HWIDO_LOCAL_PDF_DIR=절대경로` (예: `C:\Project HWIDO\local_corpus\pdf`).
- 예전 Desktop 경로(`hwido_pdf_corpus`)만 설정돼 있으면 PDF가 0개로 보일 수 있음 — 위 경로로 맞출 것.

관련 환경 변수(기본값은 env_template.txt 참고):
  HWIDO_PDF_FAST_INGEST=1          — 고속 학습(기본 8파일·160청크/자율주기)
  HWIDO_LOCAL_PDF_INGEST
  HWIDO_LOCAL_PDF_MAX_FILES_PER_CYCLE
  HWIDO_LOCAL_PDF_MAX_CHUNKS_PER_RUN
  HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST=1  — 완료·추출불가 시 이 폴더에서 원본 제거

정책 일괄 적용:
  py tools/apply_fast_learning_policy.py   — py312 venv + ST 임베딩 + JSON
  py tools/apply_pdf_fast_policy.py
