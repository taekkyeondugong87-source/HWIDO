로컬 PDF 학습 폴더 (HWIDO)
========================

이 폴더에 넣은 .pdf 파일만 스캔합니다(하위 폴더는 스캔하지 않음).

- 무료·공개·퍼블릭 도메인, 또는 본인에게 복사·보관·이런 용도의 학습이 허용된 자료만 넣어 주세요.
- 동일 본문은 저장 시 스킵되고, 주기 끝에 SQLite에서 중복 행을 정리합니다. `local_corpus|library_index` 색인으로 문서별 상태가 한눈에 들어가게 합니다.
- `.env`에 `HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST=0`이면 학습이 끝나도 원본 PDF를 지우지 않습니다(기본은 1=완료·추출불가 시 삭제).
- 다른 경로를 쓰려면 .env 에 `HWIDO_LOCAL_PDF_DIR=절대경로` 를 설정하세요.

관련 환경 변수(기본값은 env_template.txt 참고):
  HWIDO_LOCAL_PDF_INGEST
  HWIDO_LOCAL_PDF_MAX_FILES_PER_CYCLE
  HWIDO_LOCAL_PDF_MAX_CHUNKS_PER_RUN
