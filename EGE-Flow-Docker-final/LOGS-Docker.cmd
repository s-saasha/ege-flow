@echo off
setlocal
cd /d "%~dp0"
set "EGEFLOW_ENV=%LOCALAPPDATA%\EGE-Flow\docker.env"
docker compose --env-file "%EGEFLOW_ENV%" -f compose.demo.yaml ps
docker compose --env-file "%EGEFLOW_ENV%" -f compose.demo.yaml logs --tail 80
pause
