@echo off
title __APP_NAME__ - accept this version
"%~dp0..\.venv\Scripts\python.exe" -I -B -u "%~dp0..\workflow\kit\accept.py"
pause
