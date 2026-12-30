@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3.13 -m venv .venv || goto :fail
)
".venv\Scripts\python.exe" -m pip install -r portal\requirements.txt || goto :fail
".venv\Scripts\python.exe" -B start.py
if not errorlevel 1 exit /b 0
:fail
echo Please check Python 3.13 and the installation steps in README.md.
pause
exit /b 1
