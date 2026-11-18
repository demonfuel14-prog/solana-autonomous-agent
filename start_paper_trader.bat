@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\activate.bat" (
  echo Run setup_windows.bat first.
  pause
  exit /b 1
)
call ".venv\Scripts\activate.bat"
if not exist ".env" copy ".env.example" ".env" >nul
if not exist "data" mkdir "data"

echo Starting paper-only agent and local dashboard...
echo Open http://127.0.0.1:8765. Press Ctrl+C to stop.
solana-agent --dashboard
echo.
echo Paper trader stopped.
pause
