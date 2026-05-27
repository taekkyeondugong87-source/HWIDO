한국어·언어 스킬 JSON 전용 폴더
================================

· PDF 학습 폴더(local_corpus/pdf)와 분리됩니다.
· *.json 을 여기에 두면 휘도가 주기적으로 청크로 DB에 적재합니다.
  (source: language_skill|…, domain: language_skill)
· 원본 파일은 삭제하지 않습니다(HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST 와 별도).

권장
  · 2MB 이하로 분할한 JSON (빠른 1회 적재)
  · 또는 대용량 JSON — 주기별 청크 이어 받기(느리지만 안전)

환경 변수 (.env)
  HWIDO_LANGUAGE_SKILL_DIR=local_corpus/language_skill
  HWIDO_LANGUAGE_SKILL_INGEST=1
  HWIDO_LANGUAGE_SKILL_INGEST_EVERY_N_CYCLES=3

PDF 폴더에 JSON을 넣으면 다음 PDF 주기 때 자동으로 이 폴더로 이동합니다.
