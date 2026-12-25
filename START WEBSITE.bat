@echo off
title Video Activity Analysis
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo The Python packages are not installed yet. Run SETUP.bat first.
  pause
  exit /b 1
)
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep 3; Start-Process 'http://127.0.0.1:8770'"
".venv\Scripts\python.exe" app\app.py
pause
