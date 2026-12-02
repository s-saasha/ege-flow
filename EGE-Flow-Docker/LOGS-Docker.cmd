@echo off
setlocal
cd /d "%~dp0"
docker compose -f compose.demo.yaml ps
docker compose -f compose.demo.yaml logs --tail 80
pause
