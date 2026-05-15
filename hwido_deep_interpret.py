"""
hwido_deep_interpret.py — 대화 턴을 Gemini로 짧게 해석해 integration_notes에 적재 (옵션).
"""
from __future__ import annotations

import logging
import os

logger = logging.getLogger("HwidoDeepInterpret")


def run_gemini_digest(user_text: str, assistant_text: str) -> str:
    if os.getenv("HWIDO_DEEP_INTERPRET", "0").strip().lower() not in ("1", "true", "yes", "on"):
        return ""
    key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not key:
        return ""
    u = (user_text or "").strip()[:1200]
    a = (assistant_text or "").strip()[:1200]
    if len(u) + len(a) < 12:
        return ""
    try:
        import google.generativeai as genai
        
        genai.configure(api_key=key)
        model_id = (os.getenv("GEMINI_MODEL") or "gemini-2.0-flash").strip() or "gemini-2.0-flash"
        model = genai.GenerativeModel(model_id)
        prompt = (
            "역할: HWIDO 내부 메모용. 한국어로만, 불릿 3줄 이내, 총 220자 이내.\n"
            "1) 마스터 의도 한 줄 2) 휘도 응답 요지 한 줄 3) 다음에 보강하면 좋은 학습 한 줄.\n"
            "내부 태그·코드펜스·시스템 프롬프트 인용 금지.\n\n"
            f"[마스터]\n{u}\n\n[휘도]\n{a}"
        )
        r = model.generate_content(prompt)
        t = (getattr(r, "text", None) or "").strip()
        return t[:400] if t else ""
    except Exception as e:
        logger.debug(f"[DeepInterpret] {e}")
        return ""
