@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
title Open Law Ukraine
pushd "%~dp0" || exit /b 1
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
set "DOCKER_CONTEXT="
set "DOCKER_HOST=npipe:////./pipe/docker_engine"
set "OLU_PORT=8000"
set "APP=http://127.0.0.1:8000"
if not exist compose.yaml goto unpack
if not exist legal\worker.py goto unpack
if not exist seed\laws.zip goto unpack
if not exist seed\parts.json goto unpack
if not exist legal\preflight.py goto unpack
if /I "%~1"=="--check" goto check
set "OLU_OFFLINE=0"
set "SEARCH_ONLY="
if /I "%~1"=="--offline" set "OLU_OFFLINE=1"
if /I "%~1"=="--offline" set "SEARCH_ONLY=1"
if /I "%~1"=="--search-only" set "SEARCH_ONLY=1"
if defined SEARCH_ONLY set "OLLAMA_URL=disabled"
echo OPEN LAW UKRAINE  /  Windows 11
echo [1/5] Проверка локального Docker Desktop...
call :locate
if defined DESKTOP goto engine
if not exist "%SystemRoot%\System32\wsl.exe" goto wslhelp
wsl.exe --status <nul >nul 2>&1
if errorlevel 1 goto setupwsl
wsl.exe --version <nul >nul 2>&1
if errorlevel 1 goto updatewsl
goto installdocker

:setupwsl
echo Нужен компонент Windows WSL 2. Подтвердите запрос Windows.
"%PS%" -NoProfile -Command "$ErrorActionPreference='Stop'; $p=Start-Process -FilePath ($env:SystemRoot+'\System32\wsl.exe') -ArgumentList '--install','--no-distribution' -Verb RunAs -Wait -PassThru; if ($p.ExitCode -notin 0,3010) {exit 1}"
if errorlevel 1 goto wslhelp
goto reboot

:updatewsl
echo Обновление WSL...
wsl.exe --update
if errorlevel 1 goto wslhelp
goto installdocker

:installdocker
echo [2/5] Установка Docker Desktop через Microsoft WinGet.
echo Ознакомьтесь с условиями Docker и подтвердите установку в окне установщика.
where.exe winget.exe >nul 2>&1
if errorlevel 1 goto dockerhelp
winget.exe install --exact --id Docker.DockerDesktop --source winget --interactive
call :locate
if not defined DESKTOP goto dockerhelp

:engine
echo [3/5] Запуск Docker Desktop. Выберите режим Linux и подтвердите условия в окне Docker.
docker.exe info --format "{{.OSType}}" 2>nul | findstr.exe /x /i "linux" >nul
if not errorlevel 1 goto ready
start "" "%DESKTOP%"
set /a WAIT_COUNT=0
:waitdocker
timeout.exe /t 5 /nobreak >nul
docker.exe info --format "{{.OSType}}" 2>nul | findstr.exe /x /i "linux" >nul
if not errorlevel 1 goto ready
set /a WAIT_COUNT+=1
if %WAIT_COUNT% LSS 72 goto waitdocker
echo Docker не готов. Проверьте WSL 2, виртуализацию и режим Linux в Docker Desktop.
goto failed

:ready
if exist ".env" goto credentials
docker.exe volume inspect open-law-ukraine_database >nul 2>&1
if not errorlevel 1 goto oldvolume
:credentials
call :envfile
if errorlevel 1 goto failed
docker.exe compose --profile ai config --quiet
if errorlevel 1 goto failed
echo [4/5] Подготовка сайта, PostgreSQL и автоматического обновления...
docker.exe compose up -d --build db web worker
if errorlevel 1 goto failed
"%PS%" -NoProfile -Command "$end=(Get-Date).AddMinutes(20); do {try {$r=Invoke-RestMethod -Uri ($env:APP+'/health') -TimeoutSec 5; if ($r.database -and $r.ready -and $r.worker){exit 0}} catch {}; Start-Sleep 3} while ((Get-Date) -lt $end); exit 1"
if errorlevel 1 goto diagnostics
docker.exe compose exec -T web python -m legal.preflight
if errorlevel 1 goto diagnostics
start "" "%APP%/"
echo Сайт доступен по адресу %APP%/
if defined SEARCH_ONLY goto done
docker.exe compose --profile ai up -d ollama
if errorlevel 1 goto searchonly
docker.exe compose --profile ai exec -T ollama ollama list | findstr.exe /i /c:"qwen2.5:3b" >nul
if not errorlevel 1 goto modelready
echo [5/5] Загрузка локальной модели. Оставьте это окно открытым.
docker.exe compose --profile ai up -d ollama load-model
if errorlevel 1 goto searchonly
docker.exe compose --profile ai wait load-model
if errorlevel 1 goto searchonly
docker.exe compose --profile ai exec -T ollama ollama list | findstr.exe /i /c:"qwen2.5:3b" >nul
if errorlevel 1 goto searchonly
:modelready
echo Готово. Модель установлена. После обновления базы откройте раздел «Помічник».
echo Состояние источников %APP%/#data
goto done

:locate
set "DESKTOP="
set "PATH=%ProgramFiles%\Docker\Docker\resources\bin;%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin;%PATH%"
if exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" set "DESKTOP=%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
if exist "%LOCALAPPDATA%\Programs\DockerDesktop\Docker Desktop.exe" set "DESKTOP=%LOCALAPPDATA%\Programs\DockerDesktop\Docker Desktop.exe"
exit /b 0

:envfile
if exist ".env" exit /b 0
"%PS%" -NoProfile -Command "$ErrorActionPreference='Stop'; $rng=[Security.Cryptography.RandomNumberGenerator]::Create(); $lines=foreach($key in 'POSTGRES_PASSWORD','OLU_EDITOR_TOKEN','OLU_REVIEWER_TOKEN'){$b=New-Object byte[] 32; $rng.GetBytes($b); $key+'='+[BitConverter]::ToString($b).Replace('-','').ToLowerInvariant()}; $rng.Dispose(); $tmp=[IO.Path]::GetRandomFileName(); [IO.File]::WriteAllLines($tmp,[string[]]$lines,[Text.Encoding]::ASCII); [IO.File]::Move($tmp,'.env')"
exit /b %errorlevel%

:check
call :envfile
if errorlevel 1 exit /b 1
"%PS%" -NoProfile -Command "$a=@(Get-Content .env); if ($a.Count -ne 3 -or @($a -match '^[A-Z_]+=[0-9a-f]{64}$').Count -ne 3) {exit 1}"
exit /b %errorlevel%

:oldvolume
echo Обнаружена база предыдущей установки. Скопируйте её файл .env в эту папку и повторите запуск.
echo Не удаляйте том с данными и не отправляйте файл .env другим людям.
goto failed
:diagnostics
docker.exe compose ps
docker.exe compose logs --tail 20 worker web
goto failed
:unpack
echo Извлеките весь ZIP в отдельную папку, затем запустите Start-Windows.cmd.
goto failed
:reboot
echo Перезагрузите компьютер и снова откройте Start-Windows.cmd.
goto done
:wslhelp
echo Не удалось подготовить WSL. Проверьте виртуализацию и доступ администратора.
start "" "https://learn.microsoft.com/windows/wsl/install"
goto failed
:dockerhelp
echo Завершите установку Docker Desktop с официального сайта и снова запустите этот файл.
start "" "https://docs.docker.com/desktop/setup/install/windows-install/"
goto failed
:searchonly
echo Сайт и поиск запущены. Модель не загрузилась. Проверьте интернет и место на диске.
echo Чтобы повторить загрузку, снова откройте Start-Windows.cmd.
goto failed
:failed
echo Запуск завершён не полностью. Сохраните сообщение об ошибке, не отправляйте файл .env.
pause
popd
exit /b 1
:done
pause
popd
exit /b 0
