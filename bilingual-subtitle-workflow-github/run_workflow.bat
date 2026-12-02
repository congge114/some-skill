@echo off
chcp 65001 >nul
setlocal

set "SCRIPT_DIR=%~dp0"
set "PYTHON_EXE="

if exist "%SCRIPT_DIR%venv\Scripts\python.exe" set "PYTHON_EXE=%SCRIPT_DIR%venv\Scripts\python.exe"
if not defined PYTHON_EXE if defined WHISPER_PYTHON if exist "%WHISPER_PYTHON%" set "PYTHON_EXE=%WHISPER_PYTHON%"
if not defined PYTHON_EXE set "PYTHON_EXE=python"

if "%~1"=="" (
    cd /d "%SCRIPT_DIR%"
    "%PYTHON_EXE%" "%SCRIPT_DIR%workflow.py"
) else (
    "%PYTHON_EXE%" "%SCRIPT_DIR%workflow.py" "%~1"
)

echo.
pause
