"""quick PDF extract test"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

print("about to import hwido_kernel", flush=True)
from hwido_kernel import DB_PATH

print(f"DB_PATH={DB_PATH}", flush=True)
from hwido_local_pdf_corpus import _extract_text, resolve_pdf_dir

print("imports OK", flush=True)
pdf = resolve_pdf_dir() / "IIT.pdf"
print(f"extracting {pdf.name}", flush=True)
t = _extract_text(pdf)
print(f"chars={len(t or '')}", flush=True)
