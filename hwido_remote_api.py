"""
hwido_remote_api.py — v25.0 Remote Control API + v32.6 LLM 하드 타임아웃
"""
from __future__ import annotations

import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from typing import Any, Callable, Optional, TypeVar

logger = logging.getLogger("HwidoRemoteAPI")

T = TypeVar("T")

_LLM_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="HwidoLLM")
_FALLBACK_MSG = (
    "마스터, 지금 사고 도구가 응답 시간을 넘겼어요. 잠시 후 같은 질문을 다시 부탁해 주세요."
)


def call_llm_with_hard_timeout(
    fn: Callable[..., T],
    *args: Any,
    soft_timeout: float = 25.0,
    hard_timeout: float = 45.0,
    fallback: Optional[T] = None,
    **kwargs: Any,
) -> T:
    """동기 LLM 호출 — soft 후 hard 타임아웃, 실패 시 폴백 문자열."""
    try:
        soft = float(os.getenv("HWIDO_LLM_SOFT_TIMEOUT_SEC", str(soft_timeout)) or soft_timeout)
        hard = float(os.getenv("HWIDO_LLM_HARD_TIMEOUT_SEC", str(hard_timeout)) or hard_timeout)
    except (TypeError, ValueError):
        soft, hard = soft_timeout, hard_timeout
    hard = max(soft + 1.0, hard)
    fut = _LLM_EXECUTOR.submit(fn, *args, **kwargs)
    try:
        return fut.result(timeout=soft)
    except FuturesTimeoutError:
        logger.warning("[RemoteAPI] LLM soft timeout %.0fs — hard %.0fs 대기", soft, hard)
    try:
        return fut.result(timeout=max(1.0, hard - soft))
    except FuturesTimeoutError:
        logger.warning("[RemoteAPI] LLM hard timeout %.0fs", hard)
        if fallback is not None:
            return fallback
        return _FALLBACK_MSG  # type: ignore[return-value]
    except Exception as e:
        logger.debug("[RemoteAPI] LLM 호출 실패: %s", e)
        if fallback is not None:
            return fallback
        return _FALLBACK_MSG  # type: ignore[return-value]


class RemoteAPIServer:
    """FastAPI 기반 원격 제어 서버"""

    def __init__(self, kernel=None, port: int = 8765):
        self.kernel = kernel
        self.port = port
        self.is_running = False
        self._thread = None

        logger.info("[RemoteAPI] v25.0 원격 API 서버 초기화 (포트 %s)", port)

    def start(self):
        if self.is_running:
            return
        try:
            import fastapi  # noqa: F401
            import uvicorn  # noqa: F401
        except ImportError:
            logger.warning("[RemoteAPI] fastapi/uvicorn 미설치 — 원격 API 비활성")
            return

        self.is_running = True
        self._thread = threading.Thread(
            target=self._run_server,
            daemon=True,
            name="RemoteAPIServer",
        )
        self._thread.start()
        logger.info("[RemoteAPI] ✅ 원격 API 서버 가동 → http://0.0.0.0:%s", self.port)

    def _run_server(self):
        try:
            from fastapi import FastAPI
            import uvicorn

            app = FastAPI(title="HWIDO v25.0 Remote API")

            @app.get("/status")
            async def get_status():
                if self.kernel:
                    return self.kernel.get_status()
                return {"error": "Kernel not attached"}

            @app.post("/command")
            async def execute_command(text: str):
                if self.kernel and getattr(self.kernel, "self_layer", None):
                    response = await self.kernel.self_layer.respond(
                        user_input=text,
                        context="",
                        system_state=self.kernel.get_current_state(user_query=text),
                    )
                    return {"response": response}
                if self.kernel and self.kernel.brain:
                    response = await self.kernel.brain.process_command(
                        text,
                        system_state=self.kernel.get_current_state(),
                    )
                    return {"response": response}
                return {"error": "Hwido not ready"}

            uvicorn.run(app, host="0.0.0.0", port=self.port, log_level="error")
        except Exception as e:
            logger.error("[RemoteAPI] 서버 시작 실패: %s", e)

    def stop(self):
        self.is_running = False
