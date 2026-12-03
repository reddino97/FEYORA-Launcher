@echo off
setlocal
if "%~1"=="" exit /b 2
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_discord_bridge.ps1" -SdkRoot "%~1"
exit /b %ERRORLEVEL%
