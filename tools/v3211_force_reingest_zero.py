"""v32.11-P1 — never_attempted PDF 강제 재인제스트.

logs/zero_chunks.json 의 `never_attempted` 카테고리만 골라
메타·청크 초기화 후 직접 인제스트(sort/cycle 우회).

런타임 자율 루프는 hwido_local_pdf_corpus.recover_never_attempted_zero_pdfs() 를
ingest 주기마다 호출(HWIDO_PDF_AUTO_RECOVER_ZERO=1 기본).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from hwido_kernel import DB_PATH, HwidoKernel
from hwido_local_pdf_corpus import (
    _count_db_chunks,
    _extract_text,
    _path_key,
    recover_never_attempted_zero_pdfs,
    resolve_pdf_dir,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="v32.11-P1 force reingest never_attempted PDFs")
    parser.add_argument("--dry-run", action="store_true", help="추출만 시도, DB 변경 없음")
    parser.add_argument("--limit", type=int, default=0, help="최대 파일 수 (0=무제한)")
    parser.add_argument(
        "--files",
        type=str,
        default="",
        help="쉼표 구분 파일명만 처리 (예: IIT.pdf,TaoTeChing.pdf)",
    )
    parser.add_argument(
        "--skip-with-chunks",
        action="store_true",
        help="DB에 청크가 이미 있으면 스킵",
    )
    args = parser.parse_args()

    zpath = ROOT / "logs" / "zero_chunks.json"
    if not zpath.is_file():
        print(f"[ERR] {zpath} 없음 — 먼저 tools/v325_diag_zero_chunks.py 실행")
        return 2

    with open(zpath, "r", encoding="utf-8") as fh:
        report = json.load(fh)
    never = report.get("buckets", {}).get("never_attempted", []) or []
    if not never:
        print("[OK] never_attempted 0건 — 처리할 PDF 없음")
        return 0

    only_names = [x.strip() for x in args.files.split(",") if x.strip()] or None
    if args.limit > 0 and only_names is None:
        only_names = never[: args.limit]
    elif args.limit > 0 and only_names:
        only_names = only_names[: args.limit]

    pdf_dir = resolve_pdf_dir()
    pre_items = []
    import sqlite3

    conn = sqlite3.connect(str(DB_PATH), timeout=60)
    conn.execute("PRAGMA busy_timeout=120000")
    try:
        targets = only_names if only_names else never
        for name in targets:
            path = pdf_dir / name
            pk = _path_key(str(path.resolve())) if path.is_file() else ""
            entry = {"file": name, "path_key": pk}
            if not path.is_file():
                entry["error"] = "file_missing"
                pre_items.append(entry)
                continue
            text = _extract_text(path)
            entry["chars"] = len(text or "")
            entry["chunks_before"] = _count_db_chunks(conn, pk)
            if args.skip_with_chunks and entry["chunks_before"] > 0:
                entry["skipped"] = "has_chunks"
                entry["ok"] = True
                pre_items.append(entry)
                continue
            if args.dry_run:
                entry["dry_run"] = True
                entry["ok"] = bool((text or "").strip())
                pre_items.append(entry)
                continue
            pre_items.append(entry)
    finally:
        conn.close()

    if args.dry_run:
        ok = sum(1 for e in pre_items if e.get("ok"))
        print(f"[DRY-RUN] extract_ok={ok}/{len(pre_items)}")
        return 0 if ok == len(pre_items) else 1

    to_run = [e for e in pre_items if not e.get("skipped")]
    if not to_run:
        print("[OK] 처리 대상 없음 (전부 청크 보유)")
        return 0

    print(f"[INGEST] {len(to_run)}개 PDF 직접 인제스트")
    kernel = HwidoKernel()
    rec = recover_never_attempted_zero_pdfs(
        kernel.memory_manager,
        max_files=len(to_run) if args.limit <= 0 else args.limit,
        only_names=[e["file"] for e in to_run],
        skip_if_has_chunks=bool(args.skip_with_chunks),
    )
    by_file = {it["file"]: it for it in rec.get("items", [])}
    for entry in pre_items:
        if entry.get("skipped"):
            continue
        merged = by_file.get(entry["file"], {})
        entry.update(merged)
        entry["ok"] = bool(merged.get("ok") or entry.get("chunks_before", 0) > 0)

    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    try:
        for entry in pre_items:
            pk = entry.get("path_key")
            if pk:
                entry["chunks_after"] = _count_db_chunks(conn, pk)
                entry["chunks_added"] = max(
                    0,
                    int(entry["chunks_after"]) - int(entry.get("chunks_before") or 0),
                )
                entry["ok"] = entry["chunks_after"] > 0
    finally:
        conn.close()

    report_out = {
        "ts": datetime.now().isoformat(),
        "dry_run": False,
        "total": len(pre_items),
        "ok": sum(1 for r in pre_items if r.get("ok")),
        "fail": sum(1 for r in pre_items if not r.get("ok")),
        "recover_summary": rec.get("summary", ""),
        "items": pre_items,
    }
    out_path = ROOT / "logs" / "v3211_reingest_report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report_out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[REPORT] {out_path}")
    print(f"  OK: {report_out['ok']} / {report_out['total']} — {rec.get('summary', '')}")
    return 0 if report_out["fail"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
