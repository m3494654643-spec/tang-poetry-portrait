@echo off
cd /d "%~dp0"
cd src
python query_gui.py %*
if errorlevel 1 (
  echo.
  echo Failed to start. Please install Python and run:
  echo   pip install -r requirements.txt
  echo.
  pause
)
