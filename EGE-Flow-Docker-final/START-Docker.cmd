@echo off
setlocal
cd /d "%~dp0"
set "EGEFLOW_ENV=%LOCALAPPDATA%\EGE-Flow\docker.env"
where docker >nul 2>&1
if errorlevel 1 goto no_docker
docker compose version >nul 2>&1
if errorlevel 1 goto no_docker
docker info >nul 2>&1
if errorlevel 1 goto not_running
if exist "%EGEFLOW_ENV%" goto configured
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $rng=[Security.Cryptography.RandomNumberGenerator]::Create(); $a=New-Object byte[] 32; $b=New-Object byte[] 48; $rng.GetBytes($a); $rng.GetBytes($b); $rng.Dispose(); $pw=([BitConverter]::ToString($a)).Replace('-','').ToLower(); $secret=([BitConverter]::ToString($b)).Replace('-','').ToLower(); [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($env:EGEFLOW_ENV)); [IO.File]::WriteAllLines($env:EGEFLOW_ENV,@(('POSTGRES_PASSWORD='+$pw),('JWT_SECRET='+$secret)),[Text.Encoding]::ASCII)"
if errorlevel 1 goto config_error
:configured
echo Starting EGE-Flow with PostgreSQL...
echo First start downloads Docker images and Python packages. Please wait.
docker compose --env-file "%EGEFLOW_ENV%" -f compose.demo.yaml up --build --wait --wait-timeout 180
if errorlevel 1 goto failed
echo.
echo EGE-Flow is ready: http://127.0.0.1:8765
echo You can close this window. Containers will keep running.
start "" "http://127.0.0.1:8765"
pause
exit /b 0
:no_docker
echo Docker Desktop with Compose is required. Install it from https://www.docker.com/products/docker-desktop/
echo Python and Node.js are NOT required on your computer.
pause
exit /b 1
:not_running
echo Start Docker Desktop and wait until its Linux engine is running, then run this file again.
echo Your Windows WSL2/virtualization setup must support Docker Desktop.
pause
exit /b 1
:config_error
echo Could not create local settings. Extract the entire ZIP to a writable folder and try again.
pause
exit /b 1
:failed
echo.
echo Startup failed. Details above are important; take a screenshot.
echo If images/packages cannot download, check Docker Desktop network/proxy settings.
echo Docker does not guarantee a fix for VPN, proxy, DNS or blocked Internet access.
echo If port 8765 is occupied, stop the other EGE-Flow version first.
docker compose --env-file "%EGEFLOW_ENV%" -f compose.demo.yaml ps
docker compose --env-file "%EGEFLOW_ENV%" -f compose.demo.yaml logs --tail 30
pause
exit /b 1
