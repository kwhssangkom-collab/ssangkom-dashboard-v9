@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo.
echo  =============================================
echo   쌍곰 건설시장 영업 인텔리전스 v9
echo  =============================================
echo.

REM ── 기존 포트 8765 프로세스 정리 ──────────────────
for /f "tokens=5" %%a in ('netstat -aon 2^>nul ^| findstr ":8765 "') do (
  taskkill /F /PID %%a >nul 2>&1
)
timeout /t 1 /nobreak >nul

REM ── Python 명령어 결정 (uv 우선, 없으면 python 폴백) ──
set PYTHON_CMD=python
where uv >nul 2>&1
if %errorlevel%==0 set PYTHON_CMD=uv run python

REM ── 서버 백그라운드 실행 ──────────────────────────
echo  [1/3] 서버 시작 중...
start /b "" %PYTHON_CMD% -X utf8 dashboard_server.py

REM ── 서버 기동 대기 (최대 15초) ──────────────────
set count=0
:wait_loop
timeout /t 1 /nobreak >nul
set /a count+=1
curl -sf http://127.0.0.1:8765/api/status >nul 2>&1
if %errorlevel%==0 goto server_ready
if %count% geq 15 goto server_timeout
echo  [1/3] 서버 대기 중... (%count%s)
goto wait_loop

:server_ready
echo  [2/3] 서버 준비 완료 ^(http://127.0.0.1:8765^)
echo  [3/3] 브라우저 열기...
start "" http://127.0.0.1:8765/
echo.
echo  대시보드가 브라우저에서 열렸습니다.
echo  이 창을 닫으면 서버가 종료되어 데이터 갱신이 불가합니다.
echo  (서버를 유지하려면 이 창을 열어두세요)
echo.
pause
goto end

:server_timeout
echo  [오류] 서버 시작 시간 초과 (15초).
echo  Python 환경이 설치되어 있는지 확인하세요.
echo.
echo  수동 실행 방법:
echo    uv run python -X utf8 dashboard_server.py
echo.
pause

:end
