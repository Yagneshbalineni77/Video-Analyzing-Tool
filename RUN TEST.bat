@echo off
rem Runs the full accuracy test on every video in data\videos (several hours). Keep the charger in and the lid open.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "code\run_all.ps1"
pause
