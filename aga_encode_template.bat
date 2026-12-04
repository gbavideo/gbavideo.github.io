@echo off
REM ===========================================================================
REM EZ-FLASH Omega / DE .AGA Audio & Podcast Batch Launcher (v5.0M)
REM Zero-if, drag-and-drop safe (even with parentheses/spaces in folder paths!)
REM Place this .bat file and aga_batch_encode.py in the folder with your
REM .mp3 / .flac / .m4a / .wav / .ogg / .mp4 / .mkv files and double-click,
REM or drag-and-drop files or folders onto this .bat file!
REM ===========================================================================
cd /d "%~dp0"

REM 1. Choose ONE sample rate below (uncomment your preferred line):
REM    21024 Hz = Ultra Hi-Fi Music & Crisp Speech (~1.22 MB/min)
REM    18157 Hz = High-Clarity Music & Talk (~1.05 MB/min)
REM    16384 Hz = Standard Balanced Mode (~0.95 MB/min)
REM    13379 Hz = Compact Long Lecture / Audiobook (~0.78 MB/min)
set "AGA_RATE=--rate 21024"
REM set "AGA_RATE=--rate 18157"
REM set "AGA_RATE=--rate 16384"
REM set "AGA_RATE=--rate 13379"

REM 2. Voice / Lecture Clarity Compression (independent of sample rate!):
REM    Uncomment "--voice" below for spoken-word lectures/podcasts at ANY sample rate,
REM    or leave blank ("") for balanced music normalization:
set "AGA_VOICE="
REM set "AGA_VOICE=--voice"

set "AGA_VOL=1.6"
set "AGA_OUT=aga_out"

echo.
echo Starting EZ-FLASH .AGA Batch Encoder (v5.0M)...
python "%~dp0aga_batch_encode.py" %* %AGA_RATE% %AGA_VOICE% --vol %AGA_VOL% -o "%AGA_OUT%"
echo.
pause
