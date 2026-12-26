@echo off
setlocal
title __APP_NAME__ - set up this PC
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3 -m venv .venv || goto failed
.venv\Scripts\python.exe -m pip install --quiet -r requirements.txt || goto failed
.venv\Scripts\python.exe -I -B workflow\kit\library.py || goto failed
if exist toolchain\msys64\ucrt64\bin\cmake.exe (echo The compiler is there.) else (echo The compiler is missing. See docs\NEW_PROJECT.md in the workflow repository.)
echo Done.
pause
exit /b 0
:failed
echo The setup stopped. The lines above say why.
pause
exit /b 1
