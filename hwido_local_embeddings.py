"""hwido_local_embeddings.py — 로컬 임베딩 생성 (외부 API 0회)

휘도가 외부 인터넷·외부 LLM API에 의지하지 않고 마스터 PC 안에서
학습 자료를 의미 벡터로 변환하기 위한 모듈.
sentence-transformers 가 설치돼 있고 HWIDO_LOCAL_EMBEDDINGS=1 이면 활성.
모델 파일은 최초 로드 시 Hugging Face 허브에서 받을 수 있어(마스터 선택).
"""
from __future__ import annotations

import logging
import os
import threading
from typing import Dict, List, Optional

logger = logging.getLogger("HwidoLocalEmbed")

_MODEL_CACHE: Dict = {"model": None, "name": "", "ready": False, "lock": threading.Lock()}


def is_local_embed_enabled() -> bool:
    v = os.getenv("HWIDO_LOCAL_EMBEDDINGS", "0").strip().lower()
    return v in ("1", "true", "yes", "on")


def _resolve_model_name() -> str:
    raw = (os.getenv("HWIDO_LOCAL_EMBED_MODEL") or "").strip()
    if raw:
        return raw
    return "BAAI/bge-m3"


def probe_local_embed() -> bool:
    """모델 로드 시도. 성공 시 True. 한 번만 로드하고 캐시."""
    if not is_local_embed_enabled():
        return False
    if _MODEL_CACHE["ready"]:
        return True
    with _MODEL_CACHE["lock"]:
        if _MODEL_CACHE["ready"]:
            return True
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError:
            logger.warning(
                "[LocalEmbed] sentence-transformers 미설치. "
                "pip install sentence-transformers 후 다시 시도하세요."
            )
            return False
        name = _resolve_model_name()
        try:
            dev = (os.getenv("HWIDO_LOCAL_EMBED_DEVICE") or "cpu").strip() or "cpu"
            logger.info(f"[LocalEmbed] 로컬 임베딩 모델 로드: {name} (device={dev}, 최초 캐시 시 시간 소요)")
            model = SentenceTransformer(name, device=dev)
            _MODEL_CACHE["model"] = model
            _MODEL_CACHE["name"] = name
            _MODEL_CACHE["ready"] = True
            logger.info("[LocalEmbed] 로컬 임베딩 활성 — 나는 휘도로서 외부 임베딩 API 없이 의미 벡터를 만들 수 있어요")
            return True
        except Exception as e:
            logger.warning(f"[LocalEmbed] 모델 로드 실패: {e}")
            return False


def embed_text(content: str) -> Optional[List[float]]:
    """단일 텍스트 임베딩. 실패 시 None."""
    if not probe_local_embed():
        return None
    model = _MODEL_CACHE["model"]
    if model is None:
        return None
    try:
        vec = model.encode((content or "")[:8000], normalize_embeddings=True)
        return [float(x) for x in vec.tolist()]
    except Exception as e:
        logger.debug(f"[LocalEmbed] 인코딩 실패: {e}")
        return None


def get_status() -> dict:
    return {
        "enabled": is_local_embed_enabled(),
        "ready": bool(_MODEL_CACHE["ready"]),
        "model": _MODEL_CACHE["name"] or _resolve_model_name(),
    }
