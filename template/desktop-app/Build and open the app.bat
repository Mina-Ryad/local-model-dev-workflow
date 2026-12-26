@echo off
setlocal
title __APP_NAME__ build
cd /d "%~dp0"
set "TOOLS=%~dp0..\toolchain\msys64\ucrt64"
if not exist "%TOOLS%\bin\cmake.exe" (
  echo The compiler was not found in toolchain\msys64.
  pause
  exit /b 1
)
rem Only the bundled tools, so another compiler on this PC cannot interfere.
set "PATH=%TOOLS%\bin;%SystemRoot%\System32;%SystemRoot%"
if not exist build mkdir build
set "LOG=build\build.log"
echo __APP_NAME__ build started %DATE% %TIME% > "%LOG%"

rem A build made with the compiler or this folder in another place cannot be reused.
set "CACHE=build\debug\CMakeCache.txt"
if exist "%CACHE%" findstr /i /l /c:"/toolchain/msys64/ucrt64/bin/cmake.exe" "%CACHE%" >nul || rmdir /s /q build\debug
if exist "%CACHE%" findstr /i /l /c:"HOME_DIRECTORY:INTERNAL=%CD:\=/%" "%CACHE%" >nul || rmdir /s /q build\debug

echo 1 of 4  Preparing...
cmake --preset debug -DCMAKE_PREFIX_PATH="%TOOLS:\=/%" >> "%LOG%" 2>&1 || goto failed
echo 2 of 4  Compiling. The first time takes a few minutes...
cmake --build --preset debug >> "%LOG%" 2>&1 || goto failed
echo 3 of 4  Testing...
ctest --preset debug >> "%LOG%" 2>&1 || goto failed
if not exist build\debug\bin\__APP_NAME__.exe goto nowindow
echo 4 of 4  Checking the window...
build\debug\bin\__APP_NAME__.exe --check build\check.png >> "%LOG%" 2>&1 || goto failed
echo RESULT OK >> "%LOG%"
echo.
echo Done. Opening __APP_NAME__.
start "" build\debug\bin\__APP_NAME__.exe
timeout /t 5 >nul
exit /b 0

:nowindow
echo RESULT OK >> "%LOG%"
echo.
echo Done. All tests pass. The app has no window yet: it comes with the first screens.
pause
exit /b 0

:failed
echo RESULT FAILED >> "%LOG%"
echo.
echo The build stopped. Details are in desktop-app\build\build.log
pause
exit /b 1
