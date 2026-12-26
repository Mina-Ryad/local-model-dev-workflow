@echo off
title __APP_NAME__ - review finished screens
cd /d "%~dp0"
start "" "Development progress.html"
"..\.venv\Scripts\python.exe" -I -B -u "..\workflow\kit\build_screens.py" --review
pause
