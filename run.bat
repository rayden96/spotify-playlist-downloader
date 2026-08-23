@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

REM ===========================================================================
REM  Playlist to WAV - one-click launcher
REM  Double-click this file. The first run sets everything up (a few minutes);
REM  later runs start almost instantly. Close the window to stop the app.
REM ===========================================================================

where python >nul 2>&1 || (echo [X] Python was not found. Install Python 3.10+ from https://python.org ^(tick "Add to PATH"^) and run this again. & pause & exit /b 1)

set "VENV=.venv"
set "PY=%VENV%\Scripts\python.exe"

if not exist "%PY%" (
  echo Creating Python environment...
  python -m venv "%VENV%" || (echo [X] Could not create the Python environment. & pause & exit /b 1)
)

REM Reinstall only when requirements.txt has changed (content hash in .installed).
set "REQHASH="
for /f %%h in ('powershell -NoProfile -Command "(Get-FileHash requirements.txt -Algorithm MD5).Hash"') do set "REQHASH=%%h"
set "OLDHASH="
if exist "%VENV%\.installed" set /p OLDHASH=<"%VENV%\.installed"
if "%REQHASH%"=="%OLDHASH%" goto checkweb

echo Installing dependencies (first run or updated requirements; this can take a few minutes)...
"%PY%" -m pip install --upgrade pip >nul 2>&1
"%PY%" -m pip install -r requirements.txt || (echo [X] Installing dependencies failed - see the messages above. & pause & exit /b 1)
> "%VENV%\.installed" echo %REQHASH%

:checkweb
if exist "web\dist\index.html" goto launch
where npm >nul 2>&1 || (echo [!] The web interface is not built and Node.js/npm is not installed. & echo     Install Node.js from https://nodejs.org and run this again, or have & echo     the developer commit the built web\dist folder. & pause & goto launch)
echo Building the web interface (first run only)...
pushd web
call npm install
call npm run build
popd

:launch
echo.
echo ===========================================================
echo   Playlist to WAV is starting at http://127.0.0.1:8000
echo   Your browser opens as soon as the app is ready.
echo   Keep this window open while using the app; close it to stop.
echo ===========================================================
echo.
REM Wait until the server actually answers before opening the browser: on a run
REM that reinstalls dependencies it isn't up for minutes, and opening early
REM leaves the user staring at an error page or a cached copy of the old UI.
start "" powershell -NoProfile -WindowStyle Hidden -Command "$u='http://127.0.0.1:8000'; for ($i=0; $i -lt 600; $i++) { try { Invoke-WebRequest -UseBasicParsing -Uri $u -TimeoutSec 3 | Out-Null; Start-Process $u; break } catch { Start-Sleep -Milliseconds 500 } }"
"%PY%" -m uvicorn server.main:app --host 127.0.0.1 --port 8000

endlocal
