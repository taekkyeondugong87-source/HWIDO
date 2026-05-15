"""
hwido_pdf_extractor.py — PDF 텍스트 추출 서브프로세스 워커.

사용법: `python hwido_pdf_extractor.py <pdf_path> [max_pages]`
출력: stdout으로 UTF-8 텍스트, 페이지 사이 '\\n\\n' 구분. stderr로 진단 라인.

설계 근거:
  · 호스트 HWIDO 프로세스는 PyQt5 + 다수 스레드 + GIL 경쟁이 심해
    PyPDF2 추출이 비정상적으로 느려지거나 행(hang)된다.
  · 추출만 독립 서브프로세스로 분리하면 GIL이 격리되고,
    부모가 timeout 시 OS 레벨로 자식을 강제 종료할 수 있다.
"""
import os
import sys


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: hwido_pdf_extractor.py <pdf_path> [max_pages]", file=sys.stderr)
        return 2
    pdf_path = sys.argv[1]
    try:
        max_pages = int(sys.argv[2]) if len(sys.argv) > 2 else 1500
    except ValueError:
        max_pages = 1500
    max_pages = max(10, min(4000, max_pages))

    try:
        from PyPDF2 import PdfReader
    except ImportError:
        print("PyPDF2 not available", file=sys.stderr)
        return 3

    try:
        reader = PdfReader(pdf_path, strict=False)
    except Exception as e:
        print(f"PdfReader open failed: {e}", file=sys.stderr)
        return 4

    try:
        total = len(reader.pages)
    except Exception:
        total = 0

    out_parts: list[str] = []
    page_failures = 0
    pages_done = 0
    for i, page in enumerate(reader.pages):
        if i >= max_pages:
            print(f"page-cap hit at {i}/{total}", file=sys.stderr)
            break
        try:
            t = page.extract_text() or ""
        except Exception as e:
            page_failures += 1
            if page_failures > 30:
                print(f"too many page errors ({page_failures})", file=sys.stderr)
                break
            continue
        if t and t.strip():
            out_parts.append(t.strip())
        pages_done += 1
    blob = "\n\n".join(out_parts)
    data = blob.encode("utf-8", errors="replace")
    sys.stdout.buffer.write(data)
    sys.stdout.flush()
    print(
        f"pages={pages_done}/{total} chars={len(blob)} fails={page_failures}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
