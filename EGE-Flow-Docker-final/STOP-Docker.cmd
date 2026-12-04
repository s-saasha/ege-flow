@echo off
setlocal
cd /d "%~dp0"
set "EGEFLOW_ENV=%LOCALAPPDATA%\EGE-Flow\docker.env"
docker compose --env-file "%EGEFLOW_ENV%" -f compose.demo.yaml stop
if errorlevel 1 goto failed
echo EGE-Flow stopped. PostgreSQL data and local settings are preserved.
pause
exit /b 0
:failed
echo Could not stop containers. Make sure Docker Desktop is running.
pause
exit /b 1
