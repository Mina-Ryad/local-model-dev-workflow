@echo off
title __APP_NAME__ - make the documentation page
cd /d "%~dp0"
echo Making the page. This takes a minute or two.
"..\.venv\Scripts\python.exe" -I -B "docs\make_page.py" --open
if errorlevel 1 pause
