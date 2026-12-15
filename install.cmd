@echo off
setlocal EnableExtensions
title OverField English Patch v0.1.3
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
echo The installer checks the server resource version first. If your client is not on the
echo version the server expects, it updates the manifest files before applying the patch.
echo.
echo Choose an action:
echo   [1] Install the English patch
echo       First backup your unmodified manifest to PatchBackups\unmodified, then writes the patch.
echo   [2] Restore the unmodified backup
echo       Puts the backed-up manifest back and removes the patch again.
echo   [3] Quit without changing anything
echo.
set /p "CHOICE=Enter 1, 2 or 3: "
if "%CHOICE%"=="1" goto doinstall
if "%CHOICE%"=="2" goto dorestore
if "%CHOICE%"=="3" goto quit
echo Invalid choice.
pause
exit /b 1
:quit
echo Nothing was changed.
pause
exit /b 0
:doinstall
echo.
echo Step 1 of 2: backing up the unmodified manifest to PatchBackups\unmodified\ ...
echo Step 2 of 2: writing the English patch ...
choice /c YN /m "Apply the English patch to this installation"
if errorlevel 2 goto quit
%PY% install.py --game "%GAME%" --apply
echo.
if %errorlevel%==0 echo APPLIED. Start OverField to verify.
if not %errorlevel%==0 echo Apply FAILED. See the messages above.
pause
exit /b 0
:dorestore
set "BACKUPROOT=%GAME%\PatchBackups\unmodified"
if not exist "%BACKUPROOT%" goto nobackup
set "LATEST=%BACKUPROOT%"
if not exist "%LATEST%\PackageManifest_DefaultPackage_2026-11-25-19-54-41.bytes" goto nobackup
echo.
echo Unmodified backup found:
echo   %LATEST%
echo.
choice /c YN /m "Restore this backup and remove the patch"
if errorlevel 2 goto quit
%PY% install.py --game "%GAME%" --restore "%LATEST%"
echo.
if %errorlevel%==0 echo RESTORED. The unmodified Chinese client is active again.
if not %errorlevel%==0 echo Restore FAILED. See the messages above.
pause
exit /b 0
:nobackup
echo.
echo No backup found in %BACKUPROOT%.
echo Choose option [1] once to create one, then you can restore it here.
pause
exit /b 1
