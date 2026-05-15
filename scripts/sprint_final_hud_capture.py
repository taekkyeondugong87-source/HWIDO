"""Option A: programmatic HUD capture (same code paths as !commands)."""
from __future__ import annotations

import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dotenv import load_dotenv

load_dotenv()


def main() -> int:
    from pathlib import Path

    from hwido_db_maintenance import SQLiteMaintenanceCoordinator
    from hwido_kernel import MemoryManager
    from hwido_totp_vault import TOTPVault
    from hwido_vector_pruner import VectorPruner

    lines: list[str] = []
    mm = MemoryManager()

    # !벡터
    p = VectorPruner(mm.db_path, getattr(mm, "_chroma_collection", None), mm)
    lines.append("=== !벡터 ===")
    lines.extend(p.stats_lines())

    # !벡터 강제
    lines.append("=== !벡터 강제 ===")
    stats = p.run_full_cycle(force=True)
    lines.append(f"  forced: {stats}")
    lines.extend(p.stats_lines())

    # !토템
    lines.append("=== !토템 ===")
    try:
        v = TOTPVault(mm.db_path)
        lines.extend(v.stats_lines())
    except Exception as e:
        lines.append(f"  [TOTP] {type(e).__name__}: totp_decrypt_failed (KEK/vault)")

    # !DB
    coord = SQLiteMaintenanceCoordinator(mm)
    s = coord.get_maintenance_stats()
    lc, lv, la = s.get("last_checkpoint") or {}, s.get("last_vacuum") or {}, s.get("last_analyze") or {}
    lines.append("=== !DB ===")
    lines.append(
        f"[DB] size={s['db_size_mb']}MB  WAL={s['wal_size_mb']}MB\n"
        f"  checkpoint: {lc.get('reduced_mb', '-')}MB\n"
        f"  vacuum:     {lv.get('reduced_mb', '-')}MB\n"
        f"  analyze:    {la.get('elapsed_ms', '-')}ms"
    )

    # !DB 강제 (DEBT-01 block)
    root = Path(ROOT)

    def fmt(label: str) -> str:
        db = root / "hwido_agi_memory.db"
        wal = root / "hwido_agi_memory.db-wal"
        shm = root / "hwido_agi_memory.db-shm"
        db_mb = db.stat().st_size / 1024 / 1024 if db.exists() else 0.0
        wal_mb = wal.stat().st_size / 1024 / 1024 if wal.exists() else 0.0
        shm_mb = shm.stat().st_size / 1024 / 1024 if shm.exists() else 0.0
        return (
            f"[DB-{label}] db={db_mb:.2f}MB wal={wal_mb:.2f}MB "
            f"shm={shm_mb:.2f}MB ts={int(time.time())}"
        )

    lines.append("=== !DB 강제 ===")
    lines.append(fmt("BEFORE"))
    t0 = time.time()
    fc = coord.force_compact()
    lines.append(fmt("AFTER"))
    cp = (fc or {}).get("checkpoint") or {}
    vac = (fc or {}).get("vacuum") or {}
    lines.append(
        f"[DB-DELTA] checkpoint_ok={cp.get('ok')} vacuum_ok={vac.get('ok')} "
        f"duration={int((time.time() - t0) * 1000)}ms"
    )
    lines.append("[DB-DONE] !DB 강제 완료")

    out = "\n".join(lines)
    out_path = root / "scripts" / "sprint_final_hud_capture.txt"
    out_path.write_text(out, encoding="utf-8")
    print(out)
    print(f"\nwritten: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
