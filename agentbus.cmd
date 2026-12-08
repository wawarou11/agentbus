@echo off
rem agentbus launcher (no install needed)
rem usage: agentbus.cmd whoami
setlocal
chcp 65001 >nul 2>nul
set "HERE=%~dp0"
set "PYTHONPATH=%HERE%src;%PYTHONPATH%"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

rem 1) local venv next to this script
if exist "%HERE%.venv\Scripts\python.exe" (
  "%HERE%.venv\Scripts\python.exe" -m agentbus %*
  exit /b %errorlevel%
)

rem 2) python on PATH (verified, not the Store stub)
set "PYEXE="
python -c "import sys" >nul 2>nul && set "PYEXE=python"
if not defined PYEXE py -3 -c "import sys" >nul 2>nul && set "PYEXE=py -3"
if not defined PYEXE (
  echo [agentbus] Python not found.
  echo Install: https://www.python.org/downloads/  ^(check "Add to PATH"^)
  exit /b 1
)

%PYEXE% -m agentbus %*