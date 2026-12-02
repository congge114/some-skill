@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo [1/3] Creating Python virtual environment (venv)...
python -m venv venv
if errorlevel 1 (
    echo [Error] Failed to create venv. Please install Python 3.10+ and add it to PATH.
    pause
    exit /b 1
)

echo [2/3] Installing dependencies from requirements.txt...
venv\Scripts\python.exe -m pip install --upgrade pip
venv\Scripts\pip.exe install -r requirements.txt
if errorlevel 1 (
    echo [Error] pip install failed.
    pause
    exit /b 1
)

echo [3/3] Configuring Windows CUDA DLL loader (sitecustomize.py)...
venv\Scripts\python.exe -c "import pathlib, site; p = pathlib.Path(site.getsitepackages()[-1]) / 'sitecustomize.py'; p.write_text('import os\n_r = os.path.join(os.path.dirname(__file__), \"nvidia\")\nif os.path.isdir(_r):\n    _b = [os.path.join(_r, x, \"bin\") for x in os.listdir(_r) if os.path.isdir(os.path.join(_r, x, \"bin\"))]\n    for d in _b:\n        if hasattr(os, \"add_dll_directory\"):\n            os.add_dll_directory(d)\n    if _b:\n        os.environ[\"PATH\"] = os.pathsep.join(_b) + os.pathsep + os.environ.get(\"PATH\", \"\")\n', encoding='utf-8'); print('Created:', p)"

echo.
echo Setup completed! You can now drag a video onto run_workflow.bat.
pause
