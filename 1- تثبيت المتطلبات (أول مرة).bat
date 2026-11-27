@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul && (py setup_deps.py & pause & exit /b)
where python >nul 2>nul && (python setup_deps.py & pause & exit /b)
echo [ERROR] Python is not installed or not in PATH! Download Python 3.11+ from https://www.python.org/downloads/
pause
