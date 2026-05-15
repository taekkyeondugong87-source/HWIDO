@echo off
setlocal EnableExtensions
REM UTF-8 (배너·체크 표시 깨짐 방지). Python 3.7+ UTF-8 모드.
chcp 65001 >nul 2>&1
set "PYTHONUTF8=1"

REM HWIDO v25.0 빠른 시작 스크립트 (Windows)
REM 권장: 실제 설치된 인터프리터는 "py" 런처가 잡는 경우가 많습니다.
REM "python"만 쓰면 Microsoft Store 스텁만 실행되고 스크립트가 안 돌 수 있습니다.

echo ============================================================
echo   HWIDO v25.0 quick start
echo ============================================================
echo.

REM 1. Python 버전 확인
echo [1/4] Python 버전 확인...
where py >nul 2>&1
if %errorlevel% equ 0 (
  py -V
) else (
  python --version
)
echo.

REM 2. 의존성 설치
echo [2/4] 의존성 설치...
where py >nul 2>&1
if %errorlevel% equ 0 (
  py -m pip install -r requirements.txt --quiet
) else (
  python -m pip install -r requirements.txt --quiet
)
echo.

REM 3. .env 파일 확인
echo [3/4] .env 파일 확인...
if not exist .env (
    echo GEMINI_API_KEY= > .env
    echo DISCORD_BOT_TOKEN= >> .env
    echo DISCORD_CHANNEL_ID= >> .env
    echo MASTER_DISCORD_ID= >> .env
    echo   OK: .env template created
    echo   Edit .env and set GEMINI_API_KEY etc.
) else (
    echo   OK: .env exists
)
echo.

REM 4. 부팅
echo [4/4] Starting HWIDO...
echo.
where py >nul 2>&1
if %errorlevel% equ 0 (
  py hwido_launcher.py
) else (
  python hwido_launcher.py
)
