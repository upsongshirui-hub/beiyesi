@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_server.ps1" %*
set "server_exit=%errorlevel%"
popd
if not "%server_exit%"=="0" pause
exit /b %server_exit%
