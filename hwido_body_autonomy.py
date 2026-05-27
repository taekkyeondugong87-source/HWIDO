"""휘도 신체 자율 — 자기 진단 후 필요한 도구를 스스로 호출."""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional

logger = logging.getLogger("HwidoBody")


class BodyAutonomy:
    """휘도가 자기 몸(PC)을 진단하고 필요한 자원을 자율 확보."""

    def __init__(
        self,
        kernel: Any,
        hud: Any = None,
        brain: Any = None,
        db_maint: Any = None,
    ):
        self.kernel = kernel
        self.hud = hud
        self.brain = brain
        self.db_maint = db_maint
        self.memory = kernel.memory_manager

    def diagnose_self(self) -> Dict[str, Any]:
        try:
            import psutil

            cpu = psutil.cpu_percent(interval=0.5)
            ram = psutil.virtual_memory().percent
            disk = psutil.disk_usage("C:\\" if os.name == "nt" else "/").percent
            return {
                "cpu": cpu,
                "ram": ram,
                "disk": disk,
                "healthy": cpu < 80 and ram < 85 and disk < 90,
            }
        except Exception as e:
            return {"error": str(e)}

    def auto_heal_if_needed(self) -> str:
        diag = self.diagnose_self()
        actions: List[str] = []

        if diag.get("ram", 0) > 85:
            try:
                router = getattr(self.brain, "router", None) if self.brain else None
                cache = getattr(router, "_resp_cache", None) if router else None
                if cache is not None and hasattr(cache, "invalidate_all"):
                    cache.invalidate_all()
                    actions.append("응답 캐시 정리")
            except Exception:
                pass
            try:
                import gc

                gc.collect()
                actions.append("가비지 컬렉션")
            except Exception:
                pass

        if diag.get("disk", 0) > 90 and self.db_maint is not None:
            try:
                self.db_maint.vacuum_db(force=True)
                actions.append("DB VACUUM")
            except Exception:
                pass

        return f"자율 치유: {', '.join(actions)}" if actions else ""

    def auto_acquire_resources(self) -> str:
        missing: List[str] = []

        if not os.getenv("GEMINI_API_KEY", "").strip():
            missing.append("Gemini API 키")
        if not os.getenv("GROQ_API_KEY", "").strip():
            missing.append("Groq API 키")

        try:
            from hwido_local_embeddings import get_status

            be = get_status().get("backend", "")
            if be not in ("sentence-transformers", "onnxruntime"):
                missing.append("로컬 임베딩 모델")
        except Exception:
            pass

        if missing and self.hud:
            try:
                self.hud.append_learning_log(
                    f"[v38 신체] 자원 부족: {', '.join(missing)} — .env 점검 권유"
                )
            except Exception:
                pass

        return f"자원 확인: 부족 {len(missing)}건" if missing else "자원 충분"
