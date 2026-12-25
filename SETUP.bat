@echo off
rem One-time setup: makes a private Python environment in this folder and installs the packages.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3.12 -m venv .venv || python -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
echo.
echo Setup finished. To open the website: START WEBSITE.bat     To repeat the accuracy test: RUN TEST.bat
pause
