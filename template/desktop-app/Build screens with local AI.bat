@echo off
title __APP_NAME__ - building screens
cd /d "%~dp0"
start "" "Development progress.html"
start "Model live" "%~dp0Watch the model think.bat"
"..\.venv\Scripts\python.exe" -I -B -u "%~dp0..\workflow\kit\build_screens.py" %*
:again
rem 75 means that the build tools were updated between two screens. Go on with the new version.
if not %errorlevel%==75 goto documents
"..\.venv\Scripts\python.exe" -I -B -u "%~dp0..\workflow\kit\build_screens.py" %* --yes
goto again
:documents
"..\.venv\Scripts\python.exe" -I -B -u "%~dp0..\workflow\kit\write_docs.py"
if %errorlevel%==75 goto documents
pause
