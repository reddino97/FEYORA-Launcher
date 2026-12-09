@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_hud_guide_bridge.ps1"
exit /b %ERRORLEVEL%
