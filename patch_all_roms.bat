@echo off
cd /d "%~dp0"
echo Batch-patching all Meteo .gba ROMs in %CD% to v3.1 (Seek + Pause + SRAM Auto-Resume)...
where py >nul 2>nul && (py meteo_nobutton_patcher.py . & goto :done)
where python >nul 2>nul && (python meteo_nobutton_patcher.py . & goto :done)
python3 meteo_nobutton_patcher.py .
:done
echo.
pause
