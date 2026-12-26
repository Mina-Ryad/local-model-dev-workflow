@echo off
title __APP_NAME__ - keeps the build running
start "" /min "%~dp0..\.venv\Scripts\python.exe" -I -B -u "%~dp0..\workflow\kit\keep_building.py"
