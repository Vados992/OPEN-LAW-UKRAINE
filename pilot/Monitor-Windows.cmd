@echo off
cd /d "%~dp0"
py -3 runner.py live --watch
pause
