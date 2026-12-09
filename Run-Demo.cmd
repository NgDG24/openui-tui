@echo off
cd /d "%~dp0"
.\.venv\Scripts\openui-tui.exe demo
if errorlevel 1 pause
