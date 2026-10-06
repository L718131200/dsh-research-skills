@echo off
REM Start Edge/Chrome with a CDP debugging port, for web-research / paper-search skills.
REM Authoritative copy: paper-search\scripts\start-edge.cmd -- keep both files in sync.
REM Usage: start-edge.cmd [profileDir]      default: %TEMP%\dsh-edge-cdp
REM
REM NOTE 1: keep this file pure ASCII -- cmd.exe parses it as GBK on zh-CN Windows,
REM         so non-ASCII comments/echo would break the script.
REM NOTE 2: the browser's stdio is redirected to nul; otherwise Edge inherits the parent's
REM         pipe handles and a caller that captures output blocks until Edge exits.
REM         Launch it as:
REM           Start-Process cmd -ArgumentList '/c','<this script>' -RedirectStandardOutput <log>
REM         Do NOT use: Start-Process -FilePath start-edge.cmd
REM         (measured 2026-10-05: browser never starts AND the caller hangs >120s)
REM         Stop it with: node stop-edge.mjs   (CDP Browser.close)
REM         (Stop-Process / taskkill fail with "Access is denied" in this environment)

REM NOTE 3: the window is placed ON-SCREEN by default so that a human can solve
REM         CAPTCHAs / log into library portals. For unattended automation set
REM         CDP_HIDDEN=1 (moves it off-screen), or CDP_WINDOW_POS="x,y" to place it.

setlocal
set "BROWSER=C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
if not exist "%BROWSER%" set "BROWSER=C:\Program Files\Microsoft\Edge\Application\msedge.exe"
if not exist "%BROWSER%" set "BROWSER=C:\Program Files\Google\Chrome\Application\chrome.exe"
if not exist "%BROWSER%" (
  echo [ERROR] Edge/Chrome not found
  exit /b 1
)

set "PROF=%~1"
if "%PROF%"=="" set "PROF=%TEMP%\dsh-edge-cdp"

set "PORT=9222"
if not "%CDP_PORT%"=="" set "PORT=%CDP_PORT%"

set "POS=40,40"
if /i "%CDP_HIDDEN%"=="1" set "POS=-3000,0"
if not "%CDP_WINDOW_POS%"=="" set "POS=%CDP_WINDOW_POS%"

echo Starting browser: %BROWSER%
echo CDP port %PORT%, profile %PROF%, window %POS%
start "" "%BROWSER%" --remote-debugging-port=%PORT% --user-data-dir="%PROF%" --no-first-run --no-default-browser-check --disable-blink-features=AutomationControlled --window-size=1440,1000 --window-position=%POS% about:blank 1>nul 2>nul

timeout /t 4 /nobreak >nul
curl -s --max-time 8 http://127.0.0.1:%PORT%/json/version
echo.
echo Ready. Stop ONLY this instance by filtering its profile in the command line --
echo   do NOT run: taskkill /F /IM msedge.exe   (it kills the user's own windows too)
exit /b 0
