@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "TAURI_REL=%~dp0src-tauri\target\release\arch-agent-desktop.exe"
set "TAURI_DBG=%~dp0src-tauri\target\debug\arch-agent-desktop.exe"

if exist "%TAURI_REL%" (
    set "ARCH_AGENT_DIR=%~dp0"
    start "" "%TAURI_REL%" %*
    exit /b 0
)

if exist "%TAURI_DBG%" (
    set "ARCH_AGENT_DIR=%~dp0"
    start "" "%TAURI_DBG%" %*
    exit /b 0
)

where py >nul 2>nul
if %errorlevel%==0 (
    py -3 "%~dp0launch.py" %*
    goto :done
)

where python >nul 2>nul
if %errorlevel%==0 (
    python "%~dp0launch.py" %*
    goto :done
)

where python3 >nul 2>nul
if %errorlevel%==0 (
    python3 "%~dp0launch.py" %*
    goto :done
)

echo.
echo [Arch Agent] Python 3 was not found on PATH.
echo Please install Python 3.10+ from https://www.python.org/downloads/
echo (check "Add Python to PATH" during installation) and double-click again.
echo.
pause
exit /b 1

:done
if %errorlevel% neq 0 (
    echo.
    echo [Arch Agent] Exited with error code %errorlevel%.
    pause
)
exit /b %errorlevel%
