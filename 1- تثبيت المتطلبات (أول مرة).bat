@echo off
chcp 65001 >nul
cd /d "%~dp0"
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*" "C:\Program Files\Python3*") do (
    if exist "%%~D\python.exe" (
        for /f "usebackq delims=" %%P in (`"%%~D\python.exe" py_resolver.py --install --py`) do (
            "%%P" setup_deps.py
            pause
            exit /b
        )
    )
)
python setup_deps.py
pause
