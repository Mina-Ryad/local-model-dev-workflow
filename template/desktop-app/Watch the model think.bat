@echo off
title Model live
cd /d "%~dp0"
"..\.venv\Scripts\python.exe" -I -B -u "..\workflow\kit\watch.py"
exit
