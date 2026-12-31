@echo off
setlocal
cd /d "%~dp0"
title FEYORA - build

echo === Incremento versione FEYORA ===
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\bump_version.ps1
if errorlevel 1 goto :fail

set "PYTHON_CMD="

:: Prima usa l'ambiente virtuale del progetto: non richiede Python nel PATH.
if exist "%~dp0.venv\Scripts\python.exe" set "PYTHON_CMD="%~dp0.venv\Scripts\python.exe""

:: Fallback per installazioni globali tramite Python Launcher o PATH.
if not defined PYTHON_CMD (
    where py >nul 2>&1
    if not errorlevel 1 set "PYTHON_CMD=py -3"
)
if not defined PYTHON_CMD (
    where python >nul 2>&1
    if not errorlevel 1 set "PYTHON_CMD=python"
)
if not defined PYTHON_CMD (
    echo [ERRORE] Python non trovato.
    echo Cerca un ambiente .venv oppure installa Python con il launcher "py".
    goto :fail
)

echo Python selezionato: %PYTHON_CMD%
%PYTHON_CMD% --version

echo.
echo === [1/3] Installo le dipendenze ===
%PYTHON_CMD% -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :fail

echo.
echo === [2/4] Compilo l'integrazione Discord opzionale ===
set "DISCORD_SDK_ROOT=%DISCORD_SOCIAL_SDK_ROOT%"
if not defined DISCORD_SDK_ROOT if exist "%LOCALAPPDATA%\FEYORA\dependencies\discord-social-sdk\1.11.24259\discord_social_sdk\include\discordpp.h" set "DISCORD_SDK_ROOT=%LOCALAPPDATA%\FEYORA\dependencies\discord-social-sdk\1.11.24259\discord_social_sdk"
set "DISCORD_BRIDGE_ENABLED="
:: SDK locale presente: integrazione inclusa salvo disattivazione esplicita con 0.
if not defined FEYORA_DISCORD_SOCIAL_ENABLED if defined DISCORD_SDK_ROOT set "FEYORA_DISCORD_SOCIAL_ENABLED=1"
if "%FEYORA_DISCORD_SOCIAL_ENABLED%"=="1" (
    if defined DISCORD_SDK_ROOT (
        call scripts\build_discord_bridge.bat "%DISCORD_SDK_ROOT%"
        if errorlevel 1 goto :fail
        set "DISCORD_BRIDGE_ENABLED=1"
    ) else (
        echo FEYORA_DISCORD_SOCIAL_ENABLED=1 ma il pacchetto SDK non e' stato trovato.
        goto :fail
    )
) else (
    echo Discord Social non abilitato: l'integrazione resta disabilitata.
)

echo.
echo === [3/4] Creo l'exe con PyInstaller ===
%PYTHON_CMD% -m PyInstaller --noconfirm --clean feyora.spec
if errorlevel 1 goto :fail
if not exist "dist\FEYORA\FEYORA.exe" goto :fail
echo === Compilo il bridge LibreHardwareMonitor ===
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_performance_sensors.ps1
if errorlevel 1 goto :fail
del /q "dist\FEYORA\guide_input_bridge.dll" 2>nul
del /q "build\guide_input_bridge.dll" 2>nul
echo === Compilo il bridge GameInput per il tasto Guida (facoltativo) ===
call scripts\build_hud_guide_bridge.bat
if errorlevel 1 (
    echo GameInput bridge non compilato: resta disponibile la combinazione controller alternativa.
) else (
    copy /y "build\guide_input_bridge.dll" "dist\FEYORA\guide_input_bridge.dll" >nul
    if errorlevel 1 goto :fail
)
echo.
echo === Compilo il widget Xbox Game Bar ===
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_hud_widget.ps1
if errorlevel 1 goto :fail
if defined DISCORD_BRIDGE_ENABLED (
    copy /y "build\discord_bridge.dll" "dist\FEYORA\discord_bridge.dll" >nul
    if errorlevel 1 goto :fail
    copy /y "%DISCORD_SDK_ROOT%\bin\release\discord_partner_sdk.dll" "dist\FEYORA\discord_partner_sdk.dll" >nul
    if errorlevel 1 goto :fail
    copy /y "%DISCORD_SDK_ROOT%\License-Notices.txt" "dist\FEYORA\Discord-SDK-License-Notices.txt" >nul
    if errorlevel 1 goto :fail
    >"dist\FEYORA\discord_social_enabled.flag" echo enabled
) else (
    del /q "dist\FEYORA\discord_bridge.dll" "dist\FEYORA\discord_partner_sdk.dll" "dist\FEYORA\Discord-SDK-License-Notices.txt" "dist\FEYORA\discord_social_enabled.flag" 2>nul
)

echo.
echo === [4/4] Installer (Inno Setup) ===
set "ISCC="
if exist "%ProgramFiles%\Inno Setup 7\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 7\ISCC.exe"
if exist "%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe"
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if defined ISCC (
    "%ISCC%" installer.iss
    if errorlevel 1 goto :fail
    echo Setup creato in: installer_output
) else (
    echo Inno Setup non trovato: salto l'installer. L'app e' in dist\FEYORA\FEYORA.exe
)

echo.
echo === FATTO ===
echo Exe:  dist\FEYORA\FEYORA.exe
pause
exit /b 0

:fail
echo.
echo [ERRORE] Build fallita. Copia qui sopra l'ultimo errore e mandamelo.
pause
exit /b 1
