"""
hwido_sprite_bridge.py — v25.0 "Sprite Bridge"
pygame → PyQt5 스프라이트 변환 (옵션)
"""
import logging

logger = logging.getLogger("HwidoSpriteBridge")

class SpriteBridge:
    """pygame 스프라이트를 PyQt5 QPixmap으로 변환"""
    
    def __init__(self):
        self.available = False
        
        try:
            import pygame
            import numpy
            self.available = True
            logger.info("[SpriteBridge] pygame + numpy 사용 가능 — 스프라이트 활성")
        except ImportError:
            logger.warning("[SpriteBridge] pygame/numpy 미설치 — 스프라이트 비활성")
    
    def get_sprite_pixmap(self, state: str = "IDLE"):
        """상태별 스프라이트 QPixmap 반환 (더미)"""
        if not self.available:
            return None
        
        # 실제 구현 시 pygame.Surface → numpy → QImage → QPixmap 변환
        logger.debug(f"[SpriteBridge] 스프라이트 상태: {state}")
        return None
