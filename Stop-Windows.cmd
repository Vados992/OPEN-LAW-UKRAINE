@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "DOCKER_CONTEXT="
set "DOCKER_HOST=npipe:////./pipe/docker_engine"
set "PATH=%ProgramFiles%\Docker\Docker\resources\bin;%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin;%PATH%"
docker.exe compose --profile ai stop
if errorlevel 1 pause
popd
