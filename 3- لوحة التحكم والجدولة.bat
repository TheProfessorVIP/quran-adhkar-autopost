@echo off
chcp 65001 >nul
cd /d "%~dp0"
where pyw >nul 2>nul && (start "" pyw control_panel.pyw & exit /b)
start "" pythonw control_panel.pyw
