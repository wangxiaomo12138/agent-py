@echo off
setlocal
if "%~1"=="" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0server.ps1" restart
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0server.ps1" %1
)
exit /b %ERRORLEVEL%
