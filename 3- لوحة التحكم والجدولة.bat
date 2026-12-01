@echo off
chcp 65001 >nul
cd /d "%~dp0"
py -c "import sys" >nul 2>nul && (start "" pyw launcher.pyw & exit /b)
python -c "import sys" >nul 2>nul && (start "" pythonw launcher.pyw & exit /b)
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*" "C:\Program Files\Python3*") do (
    if exist "%%~D\pythonw.exe" (
        start "" "%%~D\pythonw.exe" launcher.pyw
        exit /b
    )
)
msg * "Python 3.10+ not found! Please install Python from python.org"
