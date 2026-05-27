"""PDF 코퍼스 DB 적재·진행 상태 점검 (읽기 전용)."""
from __future__ import annotations

import hashlib
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from hwido_kernel import DB_PATH
from hwido_local_pdf_corpus import (
    _path_key,
    compute_corpus_ingest_progress,
    resolve_pdf_dir,
)
from hwido_kernel import MemoryManager


def main() -> int:
    db = Path(DB_PATH)
    if not db.is_file():
        print(f"[FAIL] DB 없음: {db}")
        return 1

    pdf_dir = resolve_pdf_dir()
    pdfs = sorted(
        p
        for p in pdf_dir.iterdir()
        if p.is_file() and p.suffix.lower() == ".pdf"
    )
    print(f"=== PDF 폴더: {pdf_dir} ({len(pdfs)} files) ===\n")

    conn = sqlite3.connect(str(db), timeout=15)
    conn.row_factory = sqlite3.Row

    n_local_pdf = conn.execute(
        "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'local_pdf|%'"
    ).fetchone()[0]
    n_library = conn.execute(
        "SELECT COUNT(*) FROM quantum_vector_docs WHERE source = 'local_corpus|library_index'"
    ).fetchone()[0]
    n_ingest_rows = conn.execute("SELECT COUNT(*) FROM local_corpus_ingest").fetchone()[0]

    print("--- quantum_vector_docs 요약 ---")
    print(f"  local_pdf|* 청크: {n_local_pdf}")
    print(f"  library_index:    {n_library}")
    print(f"  local_corpus_ingest 행: {n_ingest_rows}")

    rows = conn.execute(
        """SELECT source, COUNT(*) AS c, MIN(ts) AS t0, MAX(ts) AS t1
           FROM quantum_vector_docs
           WHERE source LIKE 'local_pdf|%'
           GROUP BY source
           ORDER BY c DESC
           LIMIT 15"""
    ).fetchall()
    print("\n--- 상위 local_pdf 소스 (청크 수) ---")
    for r in rows:
        print(f"  {r['c']:4d}  {r['source'][:70]}")

    print("\n--- local_corpus_ingest (진행 메타, 최근 20) ---")
    meta = conn.execute(
        """SELECT file_name, expected_chunks, next_chunk_index, chunk_count,
                  datetime(mtime, 'unixepoch') AS mtime_h,
                  substr(ts, 1, 19) AS ts
           FROM local_corpus_ingest
           ORDER BY ts DESC
           LIMIT 20"""
    ).fetchall()
    if not meta:
        print("  (행 없음)")
    for r in meta:
        exp = int(r["expected_chunks"] or -1)
        nxt = int(r["next_chunk_index"] or 0)
        pct = (100.0 * nxt / exp) if exp > 0 else 0.0
        done = "완료" if exp > 0 and nxt >= exp else "진행중" if exp > 0 else "?"
        print(
            f"  {r['file_name'][:48]:48s} "
            f"{nxt:4d}/{exp:4d} ({pct:5.1f}%) db_chunks={r['chunk_count']:4d} [{done}]"
        )

    print("\n--- 폴더 PDF vs DB 청크 (샘플 15) ---")
    mismatches = []
    for path in pdfs[:15]:
        pk = _path_key(str(path.resolve()))
        cdb = conn.execute(
            "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE ?",
            (f"local_pdf|{pk}|%",),
        ).fetchone()[0]
        row = conn.execute(
            """SELECT expected_chunks, next_chunk_index FROM local_corpus_ingest
               WHERE path_key=?""",
            (pk,),
        ).fetchone()
        exp = int(row[0]) if row and row[0] is not None else -1
        nxt = int(row[1]) if row and row[1] is not None else 0
        flag = ""
        if exp > 0 and cdb < nxt:
            flag = " [WARN: DB chunks < next_index]"
            mismatches.append(path.name)
        elif exp > 0 and cdb >= exp and nxt < exp:
            flag = " [WARN: meta incomplete but DB full]"
            mismatches.append(path.name)
        print(f"  {path.name[:42]:42s} pk={pk} chunks={cdb:4d} meta={nxt}/{exp}{flag}")

    done_meta = conn.execute(
        """SELECT COUNT(*) FROM local_corpus_ingest
           WHERE expected_chunks > 0 AND next_chunk_index >= expected_chunks"""
    ).fetchone()[0]
    in_prog = conn.execute(
        """SELECT COUNT(*) FROM local_corpus_ingest
           WHERE expected_chunks > 0 AND next_chunk_index < expected_chunks"""
    ).fetchone()[0]

    print(f"\n--- ingest 메타 집계 ---")
    print(f"  완료( next>=expected ): {done_meta}")
    print(f"  진행 중:               {in_prog}")
    print(f"  폴더 PDF 수:           {len(pdfs)}")

    mm = MemoryManager()
    pct, done, total = compute_corpus_ingest_progress(mm)
    kv_done = mm.get_system_kv("task_queue_ingest_done")
    kv_total = mm.get_system_kv("task_queue_ingest_total")
    kv_pct = mm.get_system_kv("task_queue_ingest_progress_pct")
    print(f"\n--- HUD 진행률 (compute_corpus_ingest_progress) ---")
    print(f"  {pct*100:.1f}% ({done}/{total})")
    print(f"  system_kv: {kv_pct} done={kv_done} total={kv_total}")

    import re
    from collections import defaultdict

    pk_counts: dict[str, int] = defaultdict(int)
    for (src,) in conn.execute(
        "SELECT source FROM quantum_vector_docs WHERE source LIKE 'local_pdf|%'"
    ):
        m = re.match(r"local_pdf\|([a-f0-9]{16})\|", src or "")
        if m:
            pk_counts[m.group(1)] += 1

    ing_pks = {
        r[0]
        for r in conn.execute("SELECT path_key FROM local_corpus_ingest")
    }
    orphan = [pk for pk in pk_counts if pk not in ing_pks]
    no_chunk_names = []
    for path in pdfs:
        pk = _path_key(str(path.resolve()))
        if pk_counts.get(pk, 0) == 0:
            no_chunk_names.append(path.name)

    print(f"\n--- path_key 집계 ---")
    print(f"  DB에 청크 있는 path_key: {len(pk_counts)}")
    print(f"  ingest 메타 있는 path_key: {len(ing_pks)}")
    print(f"  청크만 있고 메타 없음: {len(orphan)}")
    print(f"  폴더 PDF 중 DB 청크 0: {len(no_chunk_names)}")
    if no_chunk_names[:10]:
        for n in no_chunk_names[:10]:
            print(f"    - {n}")
        if len(no_chunk_names) > 10:
            print(f"    ... 외 {len(no_chunk_names) - 10}개")

    if mismatches:
        print(f"\n[WARN] 불일치 후보 {len(mismatches)}건")
    if n_local_pdf == 0:
        print("\n[FAIL] local_pdf 청크가 DB에 없습니다.")
        return 2
    if len(no_chunk_names) > len(pdfs) // 2:
        print("\n[WARN] 절반 이상 PDF가 아직 DB에 없음 — 인제스트 계속 필요")

    # path_key 불일치: ingest 메타는 완료인데 현재 경로 pk 아래 청크 부족
    stale_done = []
    for row in conn.execute(
        """SELECT path_key, file_name, expected_chunks, next_chunk_index, abs_path
           FROM local_corpus_ingest
           WHERE expected_chunks > 0 AND next_chunk_index >= expected_chunks"""
    ):
        pk = row["path_key"]
        fn = row["file_name"]
        match = next((p for p in pdfs if p.name == fn), None)
        if not match:
            continue
        cur_pk = _path_key(str(match.resolve()))
        if cur_pk == pk:
            cdb = pk_counts.get(pk, 0)
            if cdb < int(row["expected_chunks"]):
                stale_done.append((fn, pk, cdb, int(row["expected_chunks"])))
        elif pk_counts.get(cur_pk, 0) < int(row["expected_chunks"]):
            stale_done.append(
                (fn, f"meta={pk} cur={cur_pk}", pk_counts.get(cur_pk, 0), int(row["expected_chunks"]))
            )

    if stale_done:
        print("\n--- [WARN] '완료' 메타 vs 실제 청크 불일치 (경로 변경 영향 가능) ---")
        for item in stale_done[:8]:
            print(f"  {item[0][:40]} pk {item[1]} chunks={item[2]} expected={item[3]}")

    print("\n--- [v32.5] path_key 정합성 검증 ---")
    v325_mismatch = 0
    for path in pdfs:
        new_pk = _path_key(str(path.resolve()))
        cdb = conn.execute(
            "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE ?",
            (f"local_pdf|{new_pk}|%",),
        ).fetchone()[0]
        row = conn.execute(
            "SELECT next_chunk_index, expected_chunks FROM local_corpus_ingest "
            "WHERE path_key=?",
            (new_pk,),
        ).fetchone()
        if row and row[0] is not None and int(row[0]) > int(cdb):
            v325_mismatch += 1
            print(f"  [WARN] {path.name}: meta next={row[0]} > DB={cdb}")
    print(f"\n[v32.5] 부정합 파일: {v325_mismatch}/{len(pdfs)} (0이면 정합)")

    conn.close()
    if v325_mismatch:
        return 3
    print("\n[OK] DB 점검 완료")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
