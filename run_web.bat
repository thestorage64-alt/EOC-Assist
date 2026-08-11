@echo off
title EOC Assistant - Web
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment...
    python -m venv .venv
)
echo Checking dependencies...
.venv\Scripts\python.exe -c "import fastapi, uvicorn, sqlalchemy, PIL, requests, pytesseract" 2>nul || (
    echo Installing dependencies...
    call .venv\Scripts\pip.exe install -q -r requirements.txt
)
echo.
echo Starting server...
start "EOC Web Server" /MIN .venv\Scripts\python.exe web_app.py 5000
timeout /t 3 /nobreak >nul
echo.
echo ============================================
echo   Server running at http://127.0.0.1:5000
echo ============================================
echo.
echo Open that URL in Chrome. Close the browser tab
echo when done, then run stop_web.bat to kill the server.
echo.
pause
