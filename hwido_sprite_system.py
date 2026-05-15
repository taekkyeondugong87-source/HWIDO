"""
hwido_sprite_system.py — v25.0 "Sprite Animation System"
pygame 기반 아바타 애니메이션 시스템 (옵션)
"""
import logging

logger = logging.getLogger("HwidoSpriteSystem")

try:
    import pygame
    PYGAME_AVAILABLE = True
except ImportError:
    PYGAME_AVAILABLE = False
    logger.warning("[Sprite] pygame 미설치 — 스프라이트 비활성")


class SpriteAnimationSystem:
    """pygame 기반 스프라이트 애니메이션 (옵션)"""
    
    STATES = ["IDLE", "TALKING", "EVOLVING", "ERROR"]
    
    def __init__(self):
        self.available = PYGAME_AVAILABLE
        self.current_state = "IDLE"
        
        if not self.available:
            return
        
        try:
            pygame.init()
            logger.info("[Sprite] pygame 초기화 완료")
        except Exception as e:
            logger.error(f"[Sprite] 초기화 실패: {e}")
            self.available = False
    
    def set_state(self, state: str):
        """상태 변경"""
        if state in self.STATES:
            self.current_state = state
            logger.debug(f"[Sprite] 상태 변경: {state}")
    
    def get_current_frame(self):
        """현재 프레임 반환 (더미)"""
        if not self.available:
            return None
        
        # 실제 구현 시 pygame.Surface 반환
        return None
    
    def cleanup(self):
        """리소스 정리"""
        if self.available:
            try:
                pygame.quit()
            except Exception:
                pass
