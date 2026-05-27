"""hwido_resource_collector.py — !자료취합 능동 수집 (도구·웹·소형 HF)."""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("HwidoResourceCollect")

LogFn = Optional[Callable[[str], None]]

# 소형 공개 파일 — HF resolve (실패 시 스킵)
_AUTO_DOWNLOADS: Tuple[Tuple[str, str], ...] = (
    (
        "local_corpus/language_skill/korean_idioms.csv",
        "https://huggingface.co/datasets/psyche/korean_idioms/resolve/main/train.csv",
    ),
)

_WEB_LEARN_PASSES: Tuple[Tuple[str, str], ...] = (
    ("ai", "chain of thought reasoning mathematical"),
    ("finance", "stock market portfolio risk korea KOSPI"),
    ("general", "korean natural dialogue language learning"),
)

_FETCH_URLS: Tuple[Tuple[str, str], ...] = (
    ("web", "https://en.wikipedia.org/wiki/Chain-of-thought_prompting"),
    ("web", "https://en.wikipedia.org/wiki/Stock_market"),
    ("web", "https://ko.wikipedia.org/wiki/%ED%95%9C%EA%B5%AD%EC%96%B4"),
)


def _log(fn: LogFn, msg: str) -> None:
    if fn:
        try:
            fn(msg)
        except Exception:
            pass
    logger.info(msg)


def _project_root() -> Path:
    return Path(__file__).resolve().parent


def ensure_corpus_dirs() -> List[str]:
    root = _project_root()
    created = []
    for rel in (
        "local_corpus/pdf",
        "local_corpus/language_skill",
        "local_corpus/language_skill/reasoning",
        "local_corpus/language_skill/computation",
        "local_corpus/language_skill/stock",
        "local_corpus/language_skill/role_playing",
    ):
        p = root / rel
        if not p.is_dir():
            p.mkdir(parents=True, exist_ok=True)
            created.append(rel)
    return created


def _download_file(url: str, dest: Path, timeout: int = 90) -> bool:
    if dest.is_file() and dest.stat().st_size > 100:
        return True
    try:
        import requests

        dest.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(
            url,
            timeout=timeout,
            headers={"User-Agent": "HWIDO/43.0 (resource-collector)"},
            stream=True,
        )
        if r.status_code != 200:
            return False
        tmp = dest.with_suffix(dest.suffix + ".part")
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=65536):
                if chunk:
                    f.write(chunk)
        if tmp.stat().st_size < 50:
            tmp.unlink(missing_ok=True)
            return False
        tmp.replace(dest)
        return True
    except Exception as e:
        logger.debug("[자료취합] download %s: %s", url[:60], e)
        return False


def download_auto_corpus_files() -> Dict[str, str]:
    """공개 소형 파일을 local_corpus에 저장."""
    if os.getenv("HWIDO_AUTO_FETCH_CORPUS", "1").strip().lower() in (
        "0",
        "false",
        "no",
        "off",
    ):
        return {"skipped": "HWIDO_AUTO_FETCH_CORPUS=0"}
    root = _project_root()
    results: Dict[str, str] = {}
    for rel, url in _AUTO_DOWNLOADS:
        dest = root / rel
        ok = _download_file(url, dest)
        results[rel] = "ok" if ok else "fail"
    return results


def collect_all_resources(kernel: Any, *, log_fn: LogFn = None) -> str:
    """도구로 웹·OA 학습 + URL 수집 + 소형 파일 다운로드 + 인제스트."""
    lines: List[str] = ["[HWIDO 자료 취합 !자료취합]"]
    toolbox = kernel.toolbox
    mm = kernel.memory_manager

    new_dirs = ensure_corpus_dirs()
    if new_dirs:
        lines.append(f"폴더 생성: {', '.join(new_dirs)}")

    _log(log_fn, "[!자료취합] 소형 파일 다운로드")
    dl = download_auto_corpus_files()
    if dl.get("skipped"):
        lines.append(f"자동 다운로드: {dl['skipped']}")
    else:
        ok_n = sum(1 for v in dl.values() if v == "ok")
        lines.append(f"자동 다운로드: {ok_n}/{len(dl)} 성공")

    _log(log_fn, "[!자료취합] 웹·OA 자율 학습")
    for domain, phrase in _WEB_LEARN_PASSES:
        try:
            msg = toolbox.execute(
                "autonomous_web_learning",
                domain=domain,
                focus_phrase=phrase,
            )
            lines.append(f"웹학습[{domain}]: {(msg or '')[:90]}")
        except Exception as e:
            lines.append(f"웹학습[{domain}]: 오류 ({type(e).__name__})")

    _log(log_fn, "[!자료취합] 참고 URL 수집")
    for domain, url in _FETCH_URLS:
        try:
            msg = toolbox.execute("fetch_url", url=url, domain=domain)
            lines.append(f"URL: {msg[:70]}")
        except Exception as e:
            lines.append(f"URL: 오류 ({type(e).__name__})")

    _log(log_fn, "[!자료취합] 언어스킬·PDF 인제스트")
    try:
        ls = toolbox.execute("ingest_language_skill_corpus") or ""
        lines.append(f"언어스킬 인제스트: {ls[:90]}")
    except Exception as e:
        lines.append(f"언어스킬: {type(e).__name__}")

    try:
        pdf = toolbox.execute("ingest_local_pdf_corpus") or ""
        lines.append(f"PDF 인제스트: {pdf[:90]}")
    except Exception as e:
        lines.append(f"PDF: {type(e).__name__}")

    lines.append(
        "\n대용량 HF·AI Hub 자료는 회원/승인 후 local_corpus/language_skill/ 에 넣고 "
        "!학습 을 실행하세요."
    )
    return "\n".join(lines)
