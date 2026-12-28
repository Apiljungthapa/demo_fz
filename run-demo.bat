@echo off
rem Start the ForthPOS demo on Windows: double-click this file. Needs Python 3.12 or newer from python.org.
cd /d "%~dp0backend"
if not exist ".venv-windows\Scripts\uvicorn.exe" (
    echo First start: installing. This takes a few minutes...
    py -3 -m venv .venv-windows || goto failed
    ".venv-windows\Scripts\python.exe" -m pip install --quiet -r requirements.txt || goto failed
)
set PYTHONUTF8=1
".venv-windows\Scripts\python.exe" -W ignore -m app.demo %*
pause
exit /b
:failed
echo Could not install. Check that Python 3.12 or newer is installed and the internet works.
pause
