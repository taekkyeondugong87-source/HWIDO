"""학습 완료 PDF 일괄 정리 (런처 없이 1회 실행)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")


def main() -> int:
    from hwido_kernel import MemoryManager
    from hwido_local_pdf_corpus import sweep_completed_local_pdfs

    mm = MemoryManager()
    print(sweep_completed_local_pdfs(mm))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
