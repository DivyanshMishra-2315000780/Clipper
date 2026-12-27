@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

if not exist "storage\.tmp" mkdir "storage\.tmp"
if not exist "storage\.cache\huggingface" mkdir "storage\.cache\huggingface"
set "TMP=%~dp0storage\.tmp"
set "TEMP=%~dp0storage\.tmp"
set "PIP_CACHE_DIR=%~dp0storage\.cache\pip"
set "HF_HOME=%~dp0storage\.cache\huggingface"

echo ==================================================
echo   ClipForge AI - Local Windows Startup
echo ==================================================

REM 1. Locate Python
set "PYTHON_BIN="
if exist ".venv\Scripts\python.exe" (
    set "PYTHON_BIN=%~dp0.venv\Scripts\python.exe"
) else (
    where python >nul 2>nul
    if %errorlevel%==0 (
        set "PYTHON_BIN=python"
    ) else if exist "G:\New folder\python.exe" (
        set "PYTHON_BIN=G:\New folder\python.exe"
    )
)

if "%PYTHON_BIN%"=="" (
    echo [ERROR] Python 3.10+ not found. Please install Python and re-run start.bat.
    pause
    exit /b 1
)
echo [OK] Python: %PYTHON_BIN%

REM 2. Check Node.js
where node >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Node.js not found. Please install Node.js 18+ and re-run start.bat.
    pause
    exit /b 1
)
for /f "tokens=*" %%v in ('node -v') do echo [OK] Node.js: %%v

REM 3. Create venv if missing
if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Creating virtual environment in .venv...
    "%PYTHON_BIN%" -m venv .venv
    set "PYTHON_BIN=%~dp0.venv\Scripts\python.exe"
)

REM 4. Validate/install Python dependencies
"%PYTHON_BIN%" -c "import fastapi, uvicorn, cv2, scenedetect, faster_whisper, imageio_ffmpeg" >nul 2>nul
if %errorlevel% neq 0 (
    echo [INFO] Installing Python dependencies from requirements.txt...
    "%PYTHON_BIN%" -m pip install -r requirements.txt
)
echo [OK] Python dependencies verified.

REM 5. Validate/install Frontend dependencies
if not exist "frontend\node_modules" (
    echo [INFO] Installing frontend npm dependencies...
    pushd frontend
    call npm install
    popd
)
if not exist "frontend\dist" (
    echo [INFO] Building frontend production bundle...
    pushd frontend
    call npm run build
    popd
)
echo [OK] Frontend dependencies verified.

REM 6. Check FFmpeg (system or static-ffmpeg)
"%PYTHON_BIN%" -c "from backend.utils.ffmpeg_helper import get_ffmpeg_bins; print('[OK] FFmpeg:', get_ffmpeg_bins())"
if %errorlevel% neq 0 (
    echo [ERROR] FFmpeg check failed. Ensure static-ffmpeg installed or ffmpeg.exe is on PATH.
    pause
    exit /b 1
)

REM 7. Initialize SQLite + Storage Folders
if not exist ".env" copy .env.example .env >nul
"%PYTHON_BIN%" init_db.py

REM 8. Launch ClipForge AI
echo [INFO] Launching ClipForge AI...
"%PYTHON_BIN%" run.py
