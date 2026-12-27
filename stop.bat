@echo off
echo Stopping ClipForge AI backend and frontend processes...
taskkill /F /FI "WINDOWTITLE eq ClipForge*" >nul 2>nul
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000 " ^| findstr "LISTENING"') do (
    taskkill /F /PID %%a >nul 2>nul
)
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":5173 " ^| findstr "LISTENING"') do (
    taskkill /F /PID %%a >nul 2>nul
)
echo ClipForge AI stopped.
