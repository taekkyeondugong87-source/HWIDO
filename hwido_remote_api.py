"""
hwido_remote_api.py — v25.0 "Remote Control API"
FastAPI 기반 모바일 원격 제어 (포트 8765)
"""
import os
import logging
import threading
from typing import Dict

logger = logging.getLogger("HwidoRemoteAPI")

class RemoteAPIServer:
    """FastAPI 기반 원격 제어 서버"""
    
    def __init__(self, kernel=None, port: int = 8765):
        self.kernel = kernel
        self.port = port
        self.is_running = False
        self._thread = None
        
        logger.info(f"[RemoteAPI] v25.0 원격 API 서버 초기화 (포트 {port})")
    
    def start(self):
        """백그라운드에서 FastAPI 서버 시작"""
        if self.is_running:
            return
        
        try:
            import fastapi
            import uvicorn
        except ImportError:
            logger.warning("[RemoteAPI] fastapi/uvicorn 미설치 — 원격 API 비활성")
            return
        
        self.is_running = True
        self._thread = threading.Thread(
            target=self._run_server,
            daemon=True,
            name="RemoteAPIServer"
        )
        self._thread.start()
        logger.info(f"[RemoteAPI] ✅ 원격 API 서버 가동 → http://0.0.0.0:{self.port}")
    
    def _run_server(self):
        """FastAPI 서버 실행 (백그라운드)"""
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
                # 응답의 주체는 '휘도'다. 가능하면 self_layer를 통해 호출하고,
                # 부재 시에만 Brain(도구)을 직접 호출하는 레거시 경로로 폴백.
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
            logger.error(f"[RemoteAPI] 서버 시작 실패: {e}")
    
    def stop(self):
        """서버 중지"""
        self.is_running = False
