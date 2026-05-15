"""
hwido_self_maintain.py — 런타임 설정 자가 보정 (URL·RSS 등) + 선택적 의존성 갱신.

- 원격 매니페스트(JSON)를 받아 허용된 키만 `hwido_runtime_overrides.json`에 병합.
- Python 소스(.py)는 네트워크로 직접 덮어쓰지 않음 (안전).
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import time
from typing import Any, Dict, List, Tuple

logger = logging.getLogger("HwidoSelfMaintain")

OVERRIDES_PATH = os.path.join(os.path.dirname(__file__), "hwido_runtime_overrides.json")
LAST_MAINTAIN_TS = os.path.join(os.path.dirname(__file__), ".hwido_last_self_maintain_ts")
LAST_PIP_TS = os.path.join(os.path.dirname(__file__), ".hwido_last_pip_upgrade_ts")

ALLOWED_MANIFEST_KEYS = frozenset(
    {
        "news_rss_kr",
        "news_rss_intl",
        "learning_wiki",
        "arxiv_query_overrides",
        "openalex_search_overrides",
    }
)


def load_runtime_overrides() -> Dict[str, Any]:
    if not os.path.isfile(OVERRIDES_PATH):
        return {}
    try:
        with open(OVERRIDES_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as e:
        logger.debug(f"[SelfMaintain] overrides 읽기 실패: {e}")
        return {}


def _save_overrides(data: Dict[str, Any]) -> None:
    with open(OVERRIDES_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _is_https_url(s: str) -> bool:
    s = (s or "").strip()
    return s.startswith("https://") and len(s) < 2000


def _is_httpish_url(s: str) -> bool:
    s = (s or "").strip()
    return (s.startswith("https://") or s.startswith("http://")) and len(s) < 2000


def _sanitize_feed_list(raw: Any, max_items: int = 24) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    if not isinstance(raw, list):
        return out
    for it in raw[:max_items]:
        if isinstance(it, (list, tuple)) and len(it) >= 2:
            name, url = str(it[0]).strip()[:80], str(it[1]).strip()
        elif isinstance(it, dict):
            name = str(it.get("name", "rss")).strip()[:80]
            url = str(it.get("url", "")).strip()
        else:
            continue
        if name and _is_httpish_url(url):
            out.append((name, url))
    return out


def _sanitize_learning_wiki(raw: Any) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        dom = str(k).strip()[:64]
        url = str(v).strip()
        if dom and _is_httpish_url(url):
            out[dom] = url
    return out


def _sanitize_str_map(raw: Any, max_pairs: int = 32) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not isinstance(raw, dict):
        return out
    for k, v in list(raw.items())[:max_pairs]:
        ks = str(k).strip()[:64]
        vs = str(v).strip()[:500]
        if ks and vs:
            out[ks] = vs
    return out


def validate_manifest_fragment(patch: Dict[str, Any]) -> Dict[str, Any]:
    """원격/로컬 매니페스트에서 허용 키만 추출."""
    if not isinstance(patch, dict):
        return {}
    out: Dict[str, Any] = {}
    for key in ALLOWED_MANIFEST_KEYS:
        if key not in patch:
            continue
        val = patch[key]
        if key in ("news_rss_kr", "news_rss_intl"):
            feeds = _sanitize_feed_list(val)
            if feeds:
                out[key] = [[a, b] for a, b in feeds]
        elif key == "learning_wiki":
            m = _sanitize_learning_wiki(val)
            if m:
                out[key] = m
        elif key in ("arxiv_query_overrides", "openalex_search_overrides"):
            m = _sanitize_str_map(val)
            if m:
                out[key] = m
    return out


def merge_manifest_fragment(fragment: Dict[str, Any]) -> Dict[str, Any]:
    cur = load_runtime_overrides()
    for k, v in fragment.items():
        cur[k] = v
    _save_overrides(cur)
    return cur


def fetch_and_merge_manifest_url(url: str) -> Tuple[bool, str]:
    import requests

    if not _is_https_url(url):
        return False, "매니페스트 URL은 https:// 만 허용"
    try:
        r = requests.get(
            url,
            timeout=28,
            headers={"User-Agent": "HWIDO/25.0 (self-maintain-manifest)"},
        )
        if r.status_code != 200:
            return False, f"매니페스트 HTTP {r.status_code}"
        data = r.json()
        if not isinstance(data, dict):
            return False, "매니페스트는 JSON 객체여야 함"
        frag = validate_manifest_fragment(data)
        if not frag:
            return False, "허용된 키·형식에 맞는 항목 없음"
        merge_manifest_fragment(frag)
        return True, f"병합 완료: {', '.join(frag.keys())}"
    except Exception as e:
        return False, f"매니페스트 실패: {e}"


def should_run_maintain(interval_sec: float) -> bool:
    if interval_sec <= 0:
        return False
    try:
        if not os.path.isfile(LAST_MAINTAIN_TS):
            return True
        with open(LAST_MAINTAIN_TS, "r", encoding="utf-8") as f:
            last = float(f.read().strip() or "0")
        return (time.time() - last) >= interval_sec
    except Exception:
        return True


def mark_maintain_done() -> None:
    try:
        with open(LAST_MAINTAIN_TS, "w", encoding="utf-8") as f:
            f.write(str(time.time()))
    except Exception:
        pass


def pip_upgrade_requirements_if_due(interval_sec: float, req_file: str) -> str:
    """requirements 기준 선택적 업그레이드 (주기·플래그)."""
    if os.getenv("HWIDO_AUTO_PIP_UPGRADE", "").strip().lower() not in ("1", "true", "yes", "on"):
        return ""
    root = os.path.dirname(__file__)
    req_path = os.path.join(root, req_file)
    if not os.path.isfile(req_path):
        return f"(pip 스킵: {req_file} 없음)"
    try:
        if os.path.isfile(LAST_PIP_TS):
            with open(LAST_PIP_TS, "r", encoding="utf-8") as f:
                last = float(f.read().strip() or "0")
            if (time.time() - last) < interval_sec:
                return "(pip 주기 미도래)"
    except Exception:
        pass
    try:
        import sys

        r = subprocess.run(
            [sys.executable, "-m", "pip", "install", "-r", req_path, "--upgrade", "-q"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=600,
        )
        with open(LAST_PIP_TS, "w", encoding="utf-8") as f:
            f.write(str(time.time()))
        if r.returncode == 0:
            return "pip upgrade -r 완료"
        tail = (r.stderr or r.stdout or "")[:400]
        return f"pip 실패 rc={r.returncode} {tail}"
    except Exception as e:
        return f"pip 예외: {e}"


def run_self_maintain_cycle() -> Tuple[str, bool]:
    """
    한 사이클: (1) 매니페스트 URL 병합 (2) pip 선택.
    호출 전 should_run_maintain으로 주기 게이트.
    반환 (로그 문자열, 재시작 권장 여부) — 매니페스트 병합 성공 또는 pip 전체 업그레이드 완료 시 True.
    """
    if os.getenv("HWIDO_SELF_MAINTAIN", "").strip().lower() in ("0", "false", "off", "no"):
        return "⏸️ 자가 유지보수 비활성(HWIDO_SELF_MAINTAIN=0)", False

    parts = []
    want_restart = False
    murl = os.getenv("HWIDO_MAINTAIN_MANIFEST_URL", "").strip()
    if murl:
        ok, msg = fetch_and_merge_manifest_url(murl)
        parts.append(f"매니페스트: {'✅' if ok else '❌'} {msg}")
        if ok and "병합 완료" in msg:
            want_restart = True
    else:
        parts.append("매니페스트: URL 미설정(스킵)")

    pip_iv = float(os.getenv("HWIDO_PIP_UPGRADE_INTERVAL_SEC", "604800") or 604800)
    pip_msg = pip_upgrade_requirements_if_due(
        pip_iv, os.getenv("HWIDO_REQUIREMENTS_FILE", "requirements.txt").strip() or "requirements.txt"
    )
    if pip_msg:
        parts.append(f"pip: {pip_msg}")
        if pip_msg.strip() == "pip upgrade -r 완료":
            want_restart = True

    mark_maintain_done()
    return " | ".join(parts), want_restart


def resolve_news_feed_lists(
    kr_default: List[Tuple[str, str]],
    intl_default: List[Tuple[str, str]],
) -> Tuple[List[Tuple[str, str]], List[Tuple[str, str]]]:
    """환경변수 > 런타임 overrides > 코드 기본값 순."""
    kr_c = os.getenv("HWIDO_NEWS_RSS_KR", "").strip()
    intl_c = os.getenv("HWIDO_NEWS_RSS_INTL", "").strip()
    o = load_runtime_overrides()
    if kr_c:
        kr = []
        for i, u in enumerate(kr_c.split(",")):
            u = u.strip()
            if u and _is_httpish_url(u):
                kr.append((f"c{i+1}", u))
        kr = kr[:12]
        if not kr:
            kr = list(kr_default)
    else:
        kr_o = _sanitize_feed_list(o.get("news_rss_kr"))
        kr = kr_o if kr_o else list(kr_default)
    if intl_c:
        intl = []
        for i, u in enumerate(intl_c.split(",")):
            u = u.strip()
            if u and _is_httpish_url(u):
                intl.append((f"c{i+1}", u))
        intl = intl[:12]
        if not intl:
            intl = list(intl_default)
    else:
        intl_o = _sanitize_feed_list(o.get("news_rss_intl"))
        intl = intl_o if intl_o else list(intl_default)
    return kr, intl
