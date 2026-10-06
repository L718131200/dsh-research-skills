@echo off
REM Start the local MinerU stack used by the dsh-pdf-mineru plugin.
REM Chain: read_pdf -> v2 bridge (18000) -> mineru-api (18002) -> local ONNX models
REM
REM MinerU lives in the GLOBAL Python. Models: %USERPROFILE%\.mineru\models
REM Service logs are written by the services themselves; this script only reports health.
REM
REM NOTE 1: keep this file pure ASCII -- cmd.exe parses .cmd as GBK on zh-CN Windows,
REM         so a hard-coded Chinese username in a path would break the script.
REM NOTE 2: NEVER ship a `start` command with a quoted-variable redirect such as
REM         1>"%LOGDIR%\api.out". `start` mis-parses it and the program SILENTLY
REM         never launches (symptom: 0-byte log, port never opens). Use 1>nul 2>nul.
REM NOTE 3: that same 1>nul 2>nul also stops the long-running child from inheriting
REM         this script's stdio, which would otherwise block any caller that
REM         captures output (PowerShell `& script.cmd | Out-String` hangs forever).

setlocal
set "PREFIX=%LOCALAPPDATA%\Programs\Python\Python311"
set "PY=%PREFIX%\python.exe"
set "PYSCRIPTS=%PREFIX%\Scripts"
set "BRIDGE=%~dp0mineru_v2_bridge.py"

if not exist "%PY%" (
  echo [ERROR] python not found: %PY%
  exit /b 1
)
if not exist "%BRIDGE%" (
  echo [ERROR] bridge not found: %BRIDGE%
  exit /b 1
)
if not exist "%PYSCRIPTS%\mineru-api.exe" (
  echo [ERROR] mineru-api.exe not found at %PYSCRIPTS%
  echo         install it with:  "%PY%" -m pip install mineru
  exit /b 1
)

echo [1/2] starting mineru-api on 127.0.0.1:18002 (tier=flash)
start "" "%PYSCRIPTS%\mineru-api.exe" --host 127.0.0.1 --port 18002 --tier flash --log-level warning 1>nul 2>nul
timeout /t 9 /nobreak >nul

echo [2/2] starting MinerU v2 protocol bridge on 127.0.0.1:18000
start "" "%PY%" "%BRIDGE%" --host 127.0.0.1 --port 18000 --mineru-base http://127.0.0.1:18002 --tier flash 1>nul 2>nul
timeout /t 8 /nobreak >nul

echo.
echo --- health check ---
curl -s --max-time 8 http://127.0.0.1:18000/health
echo.
echo.
echo Stop the stack (only these processes):
echo   powershell -NoProfile -Command "Get-CimInstance Win32_Process ^| Where-Object { $_.Name -eq 'mineru-api.exe' -or ($_.Name -eq 'python.exe' -and $_.CommandLine -like '*mineru_v2_bridge*') } ^| ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
exit /b 0
