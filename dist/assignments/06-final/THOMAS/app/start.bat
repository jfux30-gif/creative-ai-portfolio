@echo off
cd /d "%~dp0"
rem Not installed yet? Run the installer first.
if not exist ".venv\Scripts\python.exe" (
  echo THOMAS isn't installed yet. Running the installer first...
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
)
rem Use python.exe (not pythonw) so errors show in this window while testing.
".venv\Scripts\python.exe" main.py
pause
