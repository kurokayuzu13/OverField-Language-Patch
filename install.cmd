@echo off
setlocal EnableExtensions
title OverField Japanese Patch
set "GAME=%~1"
if defined GAME goto havegame
echo Drag your OverField game folder (the one containing launcher.exe) onto
echo this file, or type the full path below and press Enter.
echo Example: C:\Games\OverField
echo.
set /p "GAME=OverField path: "
if not defined GAME exit /b 1
:havegame
set "GAME=%GAME:"=%"
if exist "%GAME%\launcher.exe" goto havegame2
echo ERROR: launcher.exe not found in: %GAME%
pause
exit /b 1
:havegame2
where py >nul 2>nul
if %errorlevel%==0 set "PY=py -3" & goto runcheck
where python >nul 2>nul
if %errorlevel%==0 set "PY=python" & goto runcheck
echo ERROR: Python 3.10 or newer was not found. Install it from python.org
echo or the Microsoft Store, then run this file again.
pause
exit /b 1
:runcheck
cd /d "%~dp0"
echo === Compatibility check ===
%PY% install.py --game "%GAME%" --check
if %errorlevel%==0 goto checkok
echo.
echo Check FAILED. The patch was NOT applied.
pause
exit /b 1
:checkok
echo.
choice /c YN /m "Apply the Japanese patch to this installation"
if errorlevel 2 exit /b 0
%PY% install.py --game "%GAME%" --apply
echo.
if %errorlevel%==0 echo APPLIED. Start OverField to verify.
if not %errorlevel%==0 echo Apply FAILED. See the messages above.
pause
