@echo off
REM ============================================================================
REM GBA Video & .ASS/.MKV Hardsub Studio v3.1 — Windows Drag-and-Drop Launcher
REM Drop any .mp4 / .mkv file (or folder) onto this .bat file, or double-click
REM it to convert all .mp4 / .mkv videos in the current folder into .gba ROMs!
REM ============================================================================
setlocal
cd /d "%~dp0"

if "%~1"=="" (
    echo [*] Scanning current folder for .mp4 / .mkv / .avi videos...
    python gba_video_studio.py .
) else (
    echo [*] Converting dropped video(s) to GBA ROM(s)...
    python gba_video_studio.py %*
)

echo.
echo [DONE] All GBA Video ROMs built! Press any key to close...
pause >nul
