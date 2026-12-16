@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  py -3 -m venv .venv || goto fail
)
if not exist .venv\glidepad-ready (
  .venv\Scripts\python.exe -m pip install . || goto fail
  type nul > .venv\glidepad-ready
)
.venv\Scripts\python.exe -m glidepad || goto fail
exit /b
:fail
echo Install Python 3.11 or newer from python.org with Tk and the Python launcher. Check your internet connection.
pause
