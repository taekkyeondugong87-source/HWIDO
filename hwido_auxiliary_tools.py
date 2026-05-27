"""외부 도구 보조 역할 — v35 (본체 사고 후 옵션)."""
from __future__ import annotations

import asyncio
import logging
import os
from typing import Any, Optional

logger = logging.getLogger("HwidoAuxTools")


class AuxiliaryToolset:
    def __init__(self, brain_router: Any) -> None:
        self.router = brain_router

    async def translate_for_master(
        self, english_text: str, context: str = ""
    ) -> Optional[str]:
        if not self.router or not getattr(self.router, "has_any_cloud_api_key", lambda: False)():
            return None
        prompt = (
            "다음 영문을 마스터에게 들려드릴 자연스러운 한국어로 번역해주세요. "
            "직역 금지, 의미 보존, 200자 이내.\n\n"
            f"{english_text[:2000]}"
        )
        try:
            return await asyncio.wait_for(
                self.router._try_gemini(prompt, context, ""),
                timeout=5.0,
            )
        except (asyncio.TimeoutError, Exception):
            return None

    async def search_recent_info(self, query: str) -> Optional[str]:
        if not os.getenv("TAVILY_API_KEY"):
            return None
        return None

    async def summarize_long_text(self, text: str) -> Optional[str]:
        if not self.router or not self.router.has_any_cloud_api_key():
            return None
        if len(text) < 500:
            return text
        prompt = f"다음을 한국어 3-5문장으로 요약:\n\n{text[:3000]}"
        try:
            return await self.router._parallel_cloud_first(
                prompt, "", "", budget_sec=6.0
            )
        except (asyncio.TimeoutError, Exception):
            return None
