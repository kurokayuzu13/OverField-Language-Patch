@echo off
setlocal EnableExtensions
title OverField Japanese Patch v0.5
set "ROOT=%~dp0"
set "GAME=%~1"

if defined GAME goto havegame
echo Drag your OverField game folder ^(the one containing launcher.exe^) onto
echo this file, or type the full path below and press Enter.
echo Example: C:\Games\OverField
echo.
set /p "GAME=OverField path: "
if not defined GAME exit /b 1

:havegame
set "GAME=%GAME:"=%"
if not exist "%GAME%\launcher.exe" goto badgame
if not exist "%~dp0bundles\" goto nobundles
if not exist "%GAME%\launcher_Data\yoo\DefaultPackage\ManifestFiles\PackageManifest_DefaultPackage.version" goto badgame

where py >nul 2>nul
if %errorlevel%==0 (
    set "PY=py -3"
    goto runcheck
)
where python >nul 2>nul
if %errorlevel%==0 (
    set "PY=python"
    goto runcheck
)
echo ERROR: Python 3.10 or newer was not found. Install it from python.org
echo or the Microsoft Store, then run this file again.
pause
exit /b 1

:nobundles
echo.
echo ERROR: this patch folder has no bundles directory.
echo        It looks like the small installer-only zip was extracted.
echo        Extract the full zip ^(or the .7z package^) instead - it
echo        contains both install.cmd and the bundles directory.
echo Nothing was changed.
pause
exit /b 1

:badgame
echo ERROR: %GAME% is not an OverField game folder
echo        ^(launcher.exe / launcher_Data\yoo\DefaultPackage\ManifestFiles not found^).
pause
exit /b 1

:runcheck
cd /d "%ROOT%"
rem Probe-only mode. Exit 0 = game closed, 1 = game running, 2 = probe failed.
rem The probe is scoped to this game folder, so another launcher.exe elsewhere
rem on the machine cannot cancel the install.
%PY% install.py --process-state --game "%GAME%" >nul 2>nul
if %errorlevel%==1 goto gamerunning
if %errorlevel%==2 goto processunknown

echo WARNING: CLOSE OVERFIELD BEFORE CONTINUING.
echo          The patch overwrites bundle files the game keeps open. If the
echo          game is running, install and restore are cancelled.
echo.
%PY% install.py --game "%GAME%" --check --human --progress
if not %errorlevel%==0 goto checkfail

echo.
echo Choose an action:
echo   [1] Install (overwrite) the Japanese patch
echo       Backs up the original bundle files first ^(skipped when the patch
echo       is already installed, so the original backup stays untouched^).
echo   [2] Restore the original bundle files from that backup
echo   [3] Quit without changing anything
echo.
set /p "CHOICE= Enter 1, 2 or 3: "
if "%CHOICE%"=="1" goto doinstall
if "%CHOICE%"=="2" goto dorestore
if "%CHOICE%"=="3" goto quit
echo Invalid choice.
pause
exit /b 1

:checkfail

:gamerunning
echo.
echo CANCELED: OverField is still running.
echo Close launcher.exe / OverField.exe completely, then run this file again.
echo Nothing was changed.
pause
exit /b 1

:processunknown
echo.
echo CANCELED: could not verify whether OverField is running.
echo Close the game, then run this file again. Nothing was changed.
pause
exit /b 1

:checkfail
echo.
echo Check FAILED. The patch was NOT applied. Nothing was changed.
pause
exit /b 1

:quit
echo Nothing was changed.
pause
exit /b 0

:doinstall
echo.
echo Installing (overwriting) the Japanese patch ...
echo Progress bar below: [ 50%%]############### means half done.
%PY% install.py --game "%GAME%" --apply --human --progress
echo.
if %errorlevel%==0 (
    echo PATCHING SUCCESS : Japanese Patch v0.5
    echo.
    echo APPLIED. Start OverField to verify.
) else (
    echo PATCHING FAILED. See the messages above.
)
pause
exit /b 0

:dorestore
set "BACKUP=%GAME%\PatchBackups\unmodified"
if not exist "%BACKUP%\state.json" goto nobackup
echo.
echo Unmodified backup found:
echo   %BACKUP%
echo.
choice /c YN /m "Restore this backup and remove the patch"
if errorlevel 2 goto quit
%PY% install.py --game "%GAME%" --restore "%BACKUP%" --human --progress
echo.
if %errorlevel%==0 (
    echo RESTORED. The original bundle files active now.
) else (
    echo Restore FAILED. See the messages above.
)
pause
exit /b 0

:nobackup
echo.
echo No backup found in %GAME%\PatchBackups\unmodified
echo Choose option [1] once to create one, then you can restore it here.
pause
exit /b 1
