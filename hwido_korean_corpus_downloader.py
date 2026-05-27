"""hwido_korean_corpus_downloader.py — v32.14 무료 한국어 자료 가이드.

검증된 자료원 목록과 마스터 실행 절차. 자동 HTTP 대량 다운로드는 사이트별 인증·
저작권 차이로 가이드+수동/반자동 수집을 권장한다.
"""
from __future__ import annotations

from typing import Dict

KOREAN_CORPUS_SOURCES: Dict[str, dict] = {
    "kogl_public": {
        "name": "공공누리 자유이용 저작물",
        "base_url": "https://www.kogl.or.kr",
        "license": "공공누리 1-4유형",
        "priority": 5,
    },
    "korean_go_kr": {
        "name": "국립국어원 학습 자료",
        "base_url": "https://kcenter.korean.go.kr",
        "license": "공공누리 4유형",
        "priority": 5,
    },
    "nl_go_kr": {
        "name": "국립중앙도서관 디지털 자료",
        "base_url": "https://www.nl.go.kr",
        "license": "저작권 소멸 또는 이용허락",
        "priority": 5,
    },
    "korea_kr": {
        "name": "대한민국 정책브리핑 전문자료",
        "base_url": "https://www.korea.kr/archive/expDocMainList.do",
        "license": "공공누리 1유형",
        "priority": 4,
    },
    "sejong_korea": {
        "name": "세종한글고전",
        "base_url": "http://db.sejongkorea.org",
        "license": "저작권 만료(고전) + 현대어 번역",
        "priority": 4,
    },
    "itkc_or_kr": {
        "name": "한국고전종합DB",
        "base_url": "https://db.itkc.or.kr",
        "license": "공공누리",
        "priority": 4,
    },
    "kocw_net": {
        "name": "KOCW 강의자료",
        "base_url": "https://www.kocw.net",
        "license": "각 강좌별 (CC 또는 공공누리 다수)",
        "priority": 3,
    },
    "oak_go_kr": {
        "name": "OAK 국가리포지터리",
        "base_url": "https://oak.go.kr",
        "license": "오픈액세스",
        "priority": 3,
    },
    "aihub": {
        "name": "AI Hub 한-영 병렬말뭉치",
        "base_url": "https://aihub.or.kr",
        "license": "AI 학습 무료 (회원가입 필요)",
        "priority": 5,
        "note": "수동 다운로드 필요 (회원가입+신청)",
    },
}


def korean_corpus_guide() -> str:
    """마스터에게 보여줄 한국어 자료원 가이드."""
    lines = ["🇰🇷 [한국어 학습 자료원 가이드 v32.14]\n"]

    for _key, src in sorted(
        KOREAN_CORPUS_SOURCES.items(), key=lambda x: -x[1]["priority"]
    ):
        stars = "★" * src["priority"]
        lines.append(f"{stars} {src['name']}")
        lines.append(f"   주소: {src['base_url']}")
        lines.append(f"   저작권: {src['license']}")
        if src.get("note"):
            lines.append(f"   ※ {src['note']}")
        lines.append("")

    lines.append("⚡ 즉시 실행 — 5단계 권장:")
    lines.append("1. 국립국어원 학습 자료 다운로드 → local_corpus/pdf/")
    lines.append("2. AI Hub 한-영 병렬말뭉치 신청 (가장 큰 효과)")
    lines.append("3. 공공누리에서 관심 분야 자료 검색")
    lines.append("4. 한국고전종합DB에서 사서삼경 한국어 번역본")
    lines.append("5. KOCW에서 '학습심리학' 등 강의 PDF")
    lines.append("")
    lines.append("🧬 다언어 학습 + 한국어화: HWIDO_TRANSLATION_ENGINE=1 (기본 ON)")
    lines.append("   → 영어·외국어 PDF/OA/RSS도 학습하고, 한국어 translation|* 자기화 병행")
    lines.append("   → 한국어 전용 코퍼스가 아님 — 외국 정보를 한국어로 습득하는 가속")
    lines.append("")
    lines.append("HUD 명령: !한국어자료 | !번역")

    return "\n".join(lines)
