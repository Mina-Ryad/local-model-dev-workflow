@echo off
title Model live
cd /d "%~dp0"
"..\.venv\Scripts\python.exe" -I -B -u "%~dp0..\workflow\kit\watch.py"
exit
