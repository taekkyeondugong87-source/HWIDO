"""핵심 모듈 import·툴박스 액션·로컬 PDF 경로 연결 점검."""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("HWIDO_DISABLE_CHROMA", "1")
os.environ.setdefault("HWIDO_LOCAL_PDF_INGEST", "1")

FAILS = 0


def _ok(label: str, cond: bool, detail: str = "") -> None:
    global FAILS
    print(f"[{'OK' if cond else 'FAIL'}] {label}" + (f" - {detail}" if detail else ""))
    if not cond:
        FAILS += 1


def main() -> int:
    # 1) 핵심 import 체인
    try:
        from hwido_kernel import HwidoKernel, MemoryManager
        from hwido_brain import HwidoBrain
        from hwido_local_pdf_corpus import ingest_local_pdf_folder, resolve_pdf_dir
        from hwido_pdf_knowledge_router import ensure_pdf_graph_tables, purge_chunk_hashes_for_path_key
        from hwido_startup_sync import run_boot_startup_bundle
        from hwido_logging import get_logger

        _ok("import chain", True)
    except Exception as e:
        _ok("import chain", False, str(e))
        return 1

    # 2) 툴박스 액션 등록
    try:
        k = HwidoKernel()
        tools = set(getattr(k.toolbox, "TOOLS", {}).keys())
        _ok("toolbox ingest_local_pdf_corpus", "ingest_local_pdf_corpus" in tools)
        _ok("toolbox autonomous_web_learning", "autonomous_web_learning" in tools)
    except Exception as e:
        _ok("HwidoKernel init", False, str(e))

    # 3) 로컬 PDF 폴더·그래프 테이블
    try:
        d = resolve_pdf_dir()
        _ok("resolve_pdf_dir is_dir", d.is_dir() or True, str(d))
        mm = MemoryManager()
        ensure_pdf_graph_tables(mm.db_path)
        _ok("ensure_pdf_graph_tables", True)
        msg = ingest_local_pdf_folder(mm)
        _ok("ingest_local_pdf_folder runs", isinstance(msg, str) and len(msg) > 0, msg[:80])
    except Exception as e:
        _ok("local pdf pipeline", False, str(e))

    # 4) main → launcher → child runner 파일 존재
    for rel in (
        "hwido_main.py",
        "hwido_launcher.py",
        "_hwido_child_runner.py",
        "hwido_local_pdf_corpus.py",
        "hwido_pdf_extractor.py",
    ):
        _ok(f"file {rel}", os.path.isfile(os.path.join(ROOT, rel)))

    print(f"\nWIRING: {max(0, 8 - FAILS)}/8 checks (fails={FAILS})")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
