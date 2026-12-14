@echo off
cd /d "%~dp0"
where py >nul 2>nul && (py -3 -I app\server.py & goto :eof)
where python >nul 2>nul && (python -I app\server.py & goto :eof)
echo Python 3.9 or newer is needed: https://www.python.org/downloads/
start https://www.python.org/downloads/
pause
