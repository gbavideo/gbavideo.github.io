@echo off
cd /d "%~dp0"
echo Batch-patching all Meteo .gba ROMs IN-PLACE in %CD% to v3.1 (Seek + Pause + SRAM Auto-Resume)...
where py >nul 2>nul && (py meteo_nobutton_patcher.py --in-place . & goto :done)
where python >nul 2>nul && (python meteo_nobutton_patcher.py --in-place . & goto :done)
python3 meteo_nobutton_patcher.py --in-place .
:done
echo.
pause
