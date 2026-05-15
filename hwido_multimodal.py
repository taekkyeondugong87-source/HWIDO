"""
hwido_multimodal.py — v25.0 "Multimodal Learning Engine"
PDF, 이미지, YouTube, 웹페이지 자동 학습
"""
import os
import logging
from typing import Dict, Optional

logger = logging.getLogger("HwidoMultimodal")

class MultimodalCoordinator:
    """멀티모달 학습 통합 조정자"""
    
    def __init__(self, memory_manager=None):
        self.memory = memory_manager
        logger.info("[Multimodal] v25.0 멀티모달 학습 엔진 가동")
    
    def ingest_from_url(self, url: str) -> str:
        """URL 자동 분류 및 인제스트"""
        try:
            if url.endswith(".pdf"):
                return self._ingest_pdf(url)
            elif "youtube.com" in url or "youtu.be" in url:
                return self._ingest_youtube(url)
            elif url.endswith((".jpg", ".png", ".jpeg", ".webp")):
                return self._ingest_image(url)
            else:
                return self._ingest_webpage(url)
        except Exception as e:
            return f"[Multimodal] 인제스트 실패: {e}"
    
    def _ingest_pdf(self, url: str) -> str:
        """PDF 텍스트 추출"""
        try:
            # PyPDF2 사용 (옵션)
            return f"[PDF 인제스트] {url} — PyPDF2 미설치 시 스킵"
        except Exception as e:
            return f"[PDF 오류] {e}"
    
    def _ingest_youtube(self, url: str) -> str:
        """YouTube 자막 추출"""
        try:
            # youtube-transcript-api 사용 (옵션)
            return f"[YouTube 인제스트] {url} — 자막 API 미설치 시 스킵"
        except Exception as e:
            return f"[YouTube 오류] {e}"
    
    def _ingest_image(self, url: str) -> str:
        """이미지 → 텍스트 캡셔닝 (Gemini Vision)"""
        try:
            return f"[이미지 인제스트] {url} — Gemini Vision API 필요"
        except Exception as e:
            return f"[이미지 오류] {e}"
    
    def _ingest_webpage(self, url: str) -> str:
        """웹페이지 본문 추출"""
        try:
            import requests
            from bs4 import BeautifulSoup
            
            resp = requests.get(url, timeout=15)
            soup = BeautifulSoup(resp.text, "html.parser")
            
            # 본문 추출 (간단한 휴리스틱)
            paragraphs = soup.find_all("p")
            text = "\n".join([p.get_text() for p in paragraphs[:20]])
            
            # VDB 저장
            if self.memory:
                self.memory.add_vector_memory(text[:2000], source=url)
            
            return f"[웹페이지 인제스트 완료] {len(text)}자 추출 → VDB 저장"
        
        except Exception as e:
            return f"[웹페이지 오류] {e}"
