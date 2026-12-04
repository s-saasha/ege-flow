@echo off
setlocal
cd /d "%~dp0"
set "EGEFLOW_ENV=%LOCALAPPDATA%\EGE-Flow\docker.env"
docker compose --env-file "%EGEFLOW_ENV%" -f compose.demo.yaml exec -T app python -m backend.analytics_admin show-token
echo Private integration token. Keep it outside shared files.
pause
