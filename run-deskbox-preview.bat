@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0run-deskbox-preview.ps1"
if errorlevel 1 pause
