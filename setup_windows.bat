@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
  echo Python launcher "py" was not found. Install Python 3.11 and enable the launcher.
  pause
  exit /b 1
)
py -3.11 --version
if errorlevel 1 (
  echo Python 3.11 is required for this setup.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv
  if errorlevel 1 goto failed
)
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
if errorlevel 1 goto failed
python -m pip install -e ".[dev]"
if errorlevel 1 goto failed

if not exist ".env" copy ".env.example" ".env" >nul
if not exist "data" mkdir "data"
python -m pytest -q
if errorlevel 1 goto failed

echo.
echo Setup and tests completed. Start the paper trader with start_paper_trader.bat.
pause
exit /b 0

:failed
echo.
echo Setup failed. Review the error above before trying again.
pause
exit /b 1
