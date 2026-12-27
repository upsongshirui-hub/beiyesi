@echo off
setlocal
chcp 65001 >nul
title 智商博学 · 智能教学平台
echo.
echo   智商博学 SMART BUSINESS - 智能教学平台
echo   ----------------------------------
echo.
pushd "%~dp0" || exit /b 1
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_backend.ps1" %*
set "platform_exit=%errorlevel%"
popd
if "%~1"=="" (
  echo.
  echo 启动完成：上面的地址就是登录入口。
  pause
) else if not "%platform_exit%"=="0" pause
exit /b %platform_exit%
