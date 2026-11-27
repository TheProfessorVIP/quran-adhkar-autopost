@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul && (py auto_pipeline.py --login & pause & exit /b)
python auto_pipeline.py --login
pause
