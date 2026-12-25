@echo off
title Video check
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo The Python packages are not installed yet. Run SETUP.bat first.
  pause
  exit /b 1
)
set "FOLDER=%~1"
if not defined FOLDER for /f "usebackq delims=" %%F in (`powershell -NoProfile -STA -Command "Add-Type -AssemblyName System.Windows.Forms; $d = New-Object Windows.Forms.FolderBrowserDialog; $d.Description = 'Choose the folder with the videos'; if ($d.ShowDialog() -eq 'OK') { $d.SelectedPath }"`) do set "FOLDER=%%F"
if not defined FOLDER exit /b 0
".venv\Scripts\python.exe" code\pick_videos.py "%FOLDER%" %2
pause