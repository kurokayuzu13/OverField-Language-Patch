@echo off
setlocal EnableExtensions
chcp 65001 >nul
title OverField 英語パッチ
set "GAME=%~1"
if defined GAME goto havegame
echo OverField のゲームフォルダ（launcher.exe が入っているフォルダ）を
echo このファイルにドラッグするか、下にフルパスを入力して Enter を押してください。
echo 例: C:\Games\OverField
echo.
set /p "GAME=OverField のパス: "
if not defined GAME exit /b 1
:havegame
set "GAME=%GAME:"=%"
if exist "%GAME%\launcher.exe" goto havegame2
echo エラー: %GAME% に launcher.exe が見つかりません
pause
exit /b 1
:havegame2
where py >nul 2>nul
if %errorlevel%==0 set "PY=py -3" & goto runcheck
where python >nul 2>nul
if %errorlevel%==0 set "PY=python" & goto runcheck
echo エラー: Python 3.10 以降が見つかりません。python.org または
echo Microsoft Store からインストールしてから、もう一度実行してください。
pause
exit /b 1
:runcheck
cd /d "%~dp0"
echo === 互換性チェック ===
%PY% install.py --game "%GAME%" --check
if %errorlevel%==0 goto checkok
echo.
echo チェックに失敗しました。パッチは適用されていません。
pause
exit /b 1
:checkok
echo.
choice /c YN /m "このインストールに英語パッチを適用しますか"
if errorlevel 2 exit /b 0
%PY% install.py --game "%GAME%" --apply
echo.
if %errorlevel%==0 echo 適用しました。OverField を起動して確認してください。
if not %errorlevel%==0 echo 適用に失敗しました。上のメッセージを確認してください。
pause
