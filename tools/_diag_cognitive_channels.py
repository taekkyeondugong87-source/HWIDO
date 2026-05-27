"""v35 — 인지 채널 DB 진단."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hwido_kernel import MemoryManager

mm = MemoryManager()
c = sqlite3.connect(mm.db_path)
n_ax = c.execute(
    "SELECT COUNT(*) FROM quantum_vector_docs WHERE source = 'hwido_self_analysis'"
).fetchone()[0]
n_pdf = c.execute(
    "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'local_pdf|%'"
).fetchone()[0]
n_notes = c.execute("SELECT COUNT(*) FROM integration_notes").fetchone()[0]
n_persona = c.execute("SELECT COUNT(*) FROM persona_traits").fetchone()[0]
c.close()
print(f"axiom: {n_ax}, pdf: {n_pdf}, notes: {n_notes}, persona: {n_persona}")
