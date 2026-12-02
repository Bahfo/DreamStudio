@echo off
rem (C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
rem DreamStudio launcher for Windows 10/11 - the Windows counterpart of run.sh.
rem Creates the virtual environment when missing, starts DreamStudio, then removes
rem Python/ruff/pytest caches outside the virtual environment.

setlocal EnableExtensions
set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"
set "VENV_DIR=%ROOT_DIR%\venv"
set "PYTHON=%VENV_DIR%\Scripts\python.exe"

echo DreamStudio ^| Gizmo Microsystems
echo Copyright (C) 2026 - All Rights Reserved.
echo DreamStudio is licensed under the GPLv3 License.
echo.

if not exist "%ROOT_DIR%\startup.py" (
    echo [ERROR] startup.py not found.
    exit /b 1
)

if exist "%PYTHON%" (
    echo [STATUS] Virtual environment found.
) else (
    echo [STATUS] Creating virtual environment...
    where py >nul 2>nul
    if not errorlevel 1 (
        py -3 -m venv "%VENV_DIR%"
    ) else (
        python -m venv "%VENV_DIR%"
    )
    if not exist "%PYTHON%" (
        echo [ERROR] Could not create the virtual environment. Install Python 3 from python.org.
        exit /b 1
    )
    echo [SUCCESS] Virtual environment created.
    echo [INFO] Install the dependencies with: "%PYTHON%" -m pip install -r requirements.txt
)

echo [INFO] Launching DreamStudio...
"%PYTHON%" "%ROOT_DIR%\startup.py" %*
set "EXIT_CODE=%ERRORLEVEL%"

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$root = '%ROOT_DIR%'; $venv = '%VENV_DIR%';" ^
  "Get-ChildItem -LiteralPath $root -Recurse -Directory -Force -Include '__pycache__','.ruff_cache','.pytest_cache' -ErrorAction SilentlyContinue |" ^
  "Where-Object { -not $_.FullName.StartsWith($venv, [System.StringComparison]::OrdinalIgnoreCase) } |" ^
  "Remove-Item -Recurse -Force -ErrorAction SilentlyContinue"

echo [SUCCESS] DreamStudio closed.
exit /b %EXIT_CODE%
