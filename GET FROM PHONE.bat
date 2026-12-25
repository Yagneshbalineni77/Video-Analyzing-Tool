@echo off
title Get videos from the phone
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo The Python packages are not installed yet. Run SETUP.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" code\from_phone.py %*
pause