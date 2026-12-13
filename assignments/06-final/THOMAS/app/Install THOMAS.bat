@echo off
rem Installs THOMAS: Python, Ollama, packages, voice and the right brain for this PC.
rem THOMAS.exe runs this the first time. Anything already installed is skipped, so it's safe to run again.
cd /d "%~dp0"
title Installing THOMAS
echo.
echo   Installing THOMAS. This takes about 15 to 30 minutes, mostly downloading.
echo   Leave this window open. If Windows asks for permission, click Yes.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" -Launch
if errorlevel 1 (
  echo.
  echo   The install stopped before finishing. The reason is in red above.
  echo   Fix that if you can, then double-click THOMAS.exe again: it picks up where it left off.
  echo.
  pause
  exit /b 1
)
echo.
echo   All done. THOMAS is starting. You can close this window.
echo.
pause
