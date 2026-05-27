@echo off
REM v32.8 — Python 3.12 venv 자동 구성 (수동 실행 전용)
REM   주의: HWIDO 런처를 먼저 종료한 뒤 실행하세요 (DB 락 회피).
setlocal

echo [HWIDO v32.8] Python 3.12 venv 구성 시작
where py >nul 2>&1
if errorlevel 1 (
    echo [ERR] Python launcher(py) 없음 — Python 3.12 설치 필요
    echo       https://www.python.org/downloads/release/python-3128/
    exit /b 1
)

py -3.12 --version >nul 2>&1
if errorlevel 1 (
    echo [ERR] Python 3.12 미설치
    echo       https://www.python.org/downloads/release/python-3128/
    exit /b 1
)

cd /d "%~dp0.."
if exist ".venv312\Scripts\activate.bat" (
    echo [INFO] 기존 .venv312 발견 — 재사용
) else (
    py -3.12 -m venv .venv312
    if errorlevel 1 (
        echo [ERR] venv 생성 실패
        exit /b 1
    )
)

call .venv312\Scripts\activate.bat
python -m pip install --upgrade pip wheel setuptools

if exist requirements.txt (
    python -m pip install -r requirements.txt
) else (
    echo [WARN] requirements.txt 없음 — 핵심 패키지만 설치
    python -m pip install PyQt5 python-dotenv aiohttp psutil
)

REM CPU-only torch (안정성 우선)
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install sentence-transformers onnxruntime scikit-learn

echo.
echo [HWIDO v32.8] 완료
echo   다음 실행:
echo     .venv312\Scripts\activate.bat
echo     py tools\v328_runtime_doctor.py
echo     py tools\v326_warm_embeddings.py
echo     py hwido_launcher.py
endlocal
