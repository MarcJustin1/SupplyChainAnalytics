@echo off
cd /d "%~dp0"
set "JUPYTER_CONFIG_DIR=%~dp0.jupyter-work\config"
set "JUPYTER_DATA_DIR=%~dp0.jupyter-work\data"
set "JUPYTER_RUNTIME_DIR=%~dp0.jupyter-work\runtime"
set "IPYTHONDIR=%~dp0.jupyter-work\ipython"
set "MPLCONFIGDIR=%~dp0.jupyter-work\matplotlib"
if not exist ".venv\Scripts\python.exe" (
    echo Project environment missing. Follow README.md to create it.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m notebook "notebooks\01_postgresql_import.ipynb"
if errorlevel 1 pause
