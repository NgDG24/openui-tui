@echo off
cd /d "%~dp0"
.\.venv\Scripts\openui-tui.exe conformance
echo.
pause
