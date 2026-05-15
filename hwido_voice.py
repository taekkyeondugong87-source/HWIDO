"""
hwido_voice.py — v25.0 "Voice I/O Engine"
gTTS 기반 음성 출력 + SpeechRecognition 기반 음성 입력
"""
import logging
import queue
import threading

logger = logging.getLogger("HwidoVoice")

class VoiceEngine:
    """음성 I/O 통합 엔진"""
    
    def __init__(self):
        self._tts_queue = queue.Queue(maxsize=10)
        self._tts_thread = None
        self._running = False
        
        # gTTS 사용 가능 여부 확인
        try:
            import gtts
            self.tts_available = True
        except ImportError:
            self.tts_available = False
            logger.warning("[Voice] gTTS 미설치 — 음성 출력 비활성")
        
        # SpeechRecognition 사용 가능 여부
        try:
            import speech_recognition
            self.stt_available = True
        except ImportError:
            self.stt_available = False
            logger.warning("[Voice] SpeechRecognition 미설치 — 음성 입력 비활성")
    
    def start(self):
        """음성 출력 스레드 시작"""
        if not self.tts_available or self._running:
            return
        
        self._running = True
        self._tts_thread = threading.Thread(
            target=self._tts_worker,
            daemon=True,
            name="VoiceTTS"
        )
        self._tts_thread.start()
        logger.info("[Voice] ✅ 음성 출력 스레드 가동")
    
    def speak(self, text: str):
        """텍스트를 음성으로 출력 (비동기 큐)"""
        if not self.tts_available or not self._running:
            return
        
        try:
            self._tts_queue.put_nowait(text[:500])
        except queue.Full:
            logger.debug("[Voice] TTS 큐 가득참 — 입력 무시")
    
    def listen(self) -> str:
        """마이크로 음성 입력 받기 (STT)"""
        if not self.stt_available:
            return ""
        
        try:
            import speech_recognition as sr
            r = sr.Recognizer()
            
            with sr.Microphone() as source:
                logger.info("[Voice] 마이크 청취 중...")
                audio = r.listen(source, timeout=5, phrase_time_limit=10)
            
            text = r.recognize_google(audio, language="ko-KR")
            logger.info(f"[Voice] 인식 완료: {text}")
            return text
        
        except Exception as e:
            logger.debug(f"[Voice] STT 실패: {e}")
            return ""
    
    def _tts_worker(self):
        """TTS 백그라운드 워커"""
        try:
            from gtts import gTTS
            import os
            import platform
        except ImportError:
            return
        
        while self._running:
            try:
                text = self._tts_queue.get(timeout=1)
                
                # 마크다운 정제
                text = text.replace("**", "").replace("*", "").replace("#", "")
                
                # TTS 생성
                tts = gTTS(text=text[:300], lang="ko")
                tts.save("hwido_tts_temp.mp3")
                
                # 재생 (플랫폼별)
                if platform.system() == "Windows":
                    os.system("start hwido_tts_temp.mp3")
                elif platform.system() == "Darwin":
                    os.system("afplay hwido_tts_temp.mp3")
                else:
                    os.system("mpg123 hwido_tts_temp.mp3 2>/dev/null")
            
            except queue.Empty:
                continue
            except Exception as e:
                logger.debug(f"[Voice] TTS 재생 실패: {e}")
    
    def stop(self):
        """음성 엔진 중지"""
        self._running = False
        if self._tts_thread:
            self._tts_thread.join(timeout=2)
