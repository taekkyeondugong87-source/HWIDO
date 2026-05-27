"""hwido_advanced_resource_guide.py — v43 추론·연산·주식 자료 가이드."""
from __future__ import annotations

REASONING_RESOURCES = {
    "gsm8k_korean": {
        "name": "GSM8K (Grade School Math 8K) — 수학 추론",
        "url": "https://huggingface.co/datasets/openai/gsm8k",
        "size": "~5MB",
        "license": "MIT",
        "instructions": [
            "1. https://huggingface.co/datasets/openai/gsm8k → main → train.jsonl 다운로드",
            "2. local_corpus/language_skill/reasoning/gsm8k.jsonl",
        ],
        "priority": 5,
    },
    "numinamath": {
        "name": "NuminaMath — 86만개 수학 문제·풀이",
        "url": "https://huggingface.co/datasets/AI-MO/NuminaMath-CoT",
        "size": "~500MB",
        "license": "Apache 2.0",
        "instructions": [
            "1. HuggingFace에서 git lfs clone",
            "2. local_corpus/language_skill/reasoning/numina/",
            "3. 큰 파일이므로 일부만 다운로드 권장",
        ],
        "priority": 4,
    },
    "mmlu_pro": {
        "name": "MMLU-Pro — 다분야 논리 추론",
        "url": "https://huggingface.co/datasets/TIGER-Lab/MMLU-Pro",
        "size": "~50MB",
        "license": "MIT",
        "instructions": [
            "1. URL → Files → CSV/JSON 다운로드",
            "2. local_corpus/language_skill/reasoning/mmlu_pro/",
        ],
        "priority": 4,
    },
    "kormo_korean": {
        "name": "KORMo — 한국어 추론 코퍼스 (10B 모델)",
        "url": "https://huggingface.co/papers/2510.09426",
        "size": "변동",
        "license": "공개",
        "instructions": [
            "1. 논문 페이지에서 데이터셋 링크 확인",
            "2. local_corpus/language_skill/reasoning/kormo/",
        ],
        "priority": 4,
    },
}

COMPUTATION_RESOURCES = {
    "math_qa": {
        "name": "MathQA — 수학 문제 해결",
        "url": "https://huggingface.co/datasets/math_qa",
        "size": "~10MB",
        "license": "Apache 2.0",
        "instructions": [
            "1. URL → train/test json 다운로드",
            "2. local_corpus/language_skill/computation/mathqa/",
        ],
        "priority": 5,
    },
    "aihub_math": {
        "name": "AI Hub 수학 과목 자동 풀이 (한국 중·고교)",
        "url": "https://www.aihub.or.kr/aihubdata/data/view.do?dataSetSn=71716",
        "size": "수십 MB",
        "license": "AI 학습 무료 (회원·승인)",
        "instructions": [
            "1. AI Hub 회원가입 → 데이터셋 신청",
            "2. 1-3일 후 다운로드",
            "3. local_corpus/language_skill/computation/aihub_math/",
        ],
        "priority": 5,
        "note": "한국어 수학 추론의 핵심 — 강력 추천",
    },
    "sympy_docs": {
        "name": "SymPy 공식 문서 (Python 심볼릭 수학)",
        "url": "https://docs.sympy.org/latest/tutorial/index.html",
        "size": "PDF 1-5MB",
        "license": "BSD",
        "instructions": [
            "1. 공식 문서 PDF 다운로드 (Tutorial PDF)",
            "2. local_corpus/pdf/sympy_tutorial.pdf",
            "3. pip install sympy (옵션 — 심볼릭 계산 보강)",
        ],
        "priority": 3,
    },
}

STOCK_RESOURCES = {
    "fingpt_open": {
        "name": "FinGPT — 오픈소스 금융 LLM 데이터셋",
        "url": "https://github.com/AI4Finance-Foundation/FinGPT",
        "size": "수백 MB",
        "license": "MIT",
        "instructions": [
            "1. GitHub 저장소 클론 또는 README의 데이터 링크",
            "2. local_corpus/language_skill/stock/fingpt/",
            "3. 영문 위주 — HWIDO 번역 엔진이 자동 자기화",
        ],
        "priority": 5,
    },
    "twitter_finance_sentiment": {
        "name": "Twitter Financial News Sentiment",
        "url": "https://huggingface.co/datasets/zeroshot/twitter-financial-news-sentiment",
        "size": "~5MB",
        "license": "MIT",
        "instructions": [
            "1. URL → CSV 다운로드",
            "2. local_corpus/language_skill/stock/twitter_sentiment.csv",
        ],
        "priority": 4,
    },
    "krx_openapi": {
        "name": "KRX Open API — 한국거래소 공식 데이터",
        "url": "https://openapi.krx.co.kr/",
        "size": "API",
        "license": "공식 무료 (인증키 필요)",
        "instructions": [
            "1. KRX OPEN API 회원가입 → 인증키 발급",
            "2. .env에 KRX_API_KEY=... 추가",
            "3. HWIDO_STOCK_KRX=1 활성화 (별도 구현 필요)",
            "4. 코스피·코스닥 일별 매매·재무 정보 조회",
        ],
        "priority": 5,
        "note": "한국 시장 핵심 데이터 소스",
    },
    "data_go_kr_stock": {
        "name": "공공데이터포털 — 주식시세정보",
        "url": "https://www.data.go.kr/data/15094808/openapi.do",
        "size": "API",
        "license": "공공누리 (인증키)",
        "instructions": [
            "1. data.go.kr 회원가입 → 활용 신청",
            "2. .env에 DATAGOKR_API_KEY=...",
        ],
        "priority": 4,
    },
    "yfinance_python": {
        "name": "yfinance — Yahoo Finance 무료 Python 패키지",
        "url": "https://pypi.org/project/yfinance/",
        "size": "패키지",
        "license": "Apache 2.0",
        "instructions": [
            "1. pip install yfinance",
            "2. .env에 HWIDO_STOCK_YFINANCE=1 추가",
            "3. 글로벌 주식·ETF·환율 실시간 조회 가능 (마스터 명령으로)",
        ],
        "priority": 5,
        "note": "별도 인증키 불필요 — 즉시 사용 가능",
    },
    "bloomberg_financial_news": {
        "name": "Bloomberg Financial News (영문)",
        "url": "https://huggingface.co/datasets/danidanou/Bloomberg_Financial_News",
        "size": "~100MB",
        "license": "공개",
        "instructions": [
            "1. HuggingFace에서 다운로드",
            "2. local_corpus/language_skill/stock/bloomberg/",
        ],
        "priority": 3,
    },
}


def _build_guide(header: str, resources: dict) -> str:
    lines = [header, ""]
    sorted_res = sorted(resources.items(), key=lambda x: -x[1]["priority"])
    for _key, info in sorted_res:
        stars = "★" * info["priority"]
        lines.append(f"{stars} {info['name']}")
        lines.append(f"   URL: {info['url']}")
        lines.append(f"   크기: {info['size']} · {info['license']}")
        if info.get("note"):
            lines.append(f"   📌 {info['note']}")
        lines.append("   다운로드:")
        for step in info["instructions"]:
            lines.append(f"     {step}")
        lines.append("")
    lines.append("💾 저장 후: !추론학습 / !연산학습 / !주식학습")
    return "\n".join(lines)


def build_reasoning_guide() -> str:
    return _build_guide("🧠 [HWIDO v43 추론 자료 가이드]", REASONING_RESOURCES)


def build_computation_guide() -> str:
    return _build_guide("🧮 [HWIDO v43 연산 자료 가이드]", COMPUTATION_RESOURCES)


def build_stock_guide() -> str:
    return _build_guide("📈 [HWIDO v43 주식 자료 가이드]", STOCK_RESOURCES)
