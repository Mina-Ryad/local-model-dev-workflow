@echo off
title __APP_NAME__ - test the local model
"%~dp0..\.venv\Scripts\python.exe" -I -B -u "%~dp0..\workflow\kit\model_check.py" %*
pause
