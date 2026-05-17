@echo off
set "APP_DIR=%~dp0"
set "SILENT_LAUNCHER=%APP_DIR%run-desktop-assistant.vbs"

if exist "%SILENT_LAUNCHER%" (
    start "" wscript.exe "%SILENT_LAUNCHER%"
    exit /b
)

if not exist "%APP_DIR%desktop-assistant.py" (
    set "APP_DIR=C:\Users\73161\Desktop\programming\desktop-assistant\"
)

if not exist "%APP_DIR%desktop-assistant.py" (
    echo desktop-assistant.py not found.
    echo Expected project folder:
    echo %APP_DIR%
    pause
    exit /b 1
)

cd /d "%APP_DIR%"
set "PYTHONW=%LOCALAPPDATA%\Programs\Python\Python311\pythonw.exe"
set "LOG=%APP_DIR%desktop-assistant-error.log"

if not exist "%PYTHONW%" (
    echo Python not found:
    echo %PYTHONW%
    pause
    exit /b 1
)

if exist "%LOG%" del "%LOG%"

start "" "%PYTHONW%" "%APP_DIR%desktop-assistant.py"
