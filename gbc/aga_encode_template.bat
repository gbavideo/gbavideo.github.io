@echo off
REM ===========================================================================
REM EZ-FLASH Omega / DE .AGA Audio & Podcast Batch Launcher (v5.0g)
REM Zero-if, drag-and-drop safe (even with parentheses/spaces in folder paths!)
REM Place this .bat file and aga_batch_encode.py in the folder with your
REM .mp3 / .flac / .m4a / .wav / .ogg / .mp4 / .mkv files and double-click,
REM or drag-and-drop files or folders onto this .bat file!
REM ===========================================================================
cd /d "%~dp0"

REM Choose ONE audio mode & sample rate below (uncomment your preferred line):

REM Option 1: Hi-Fi 21024 Hz Music Mode (Crispest treble for music & chiptunes; ~1.2 MB/min)
set "AGA_RATE=--rate 21024"

REM Option 2: Standard 16384 Hz Balanced Mode (Great all-around music & talk; ~0.95 MB/min)
REM set "AGA_RATE=--rate 16384"

REM Option 3: Spoken-Word 13379 Hz Podcast & Lecture Mode (90Hz-6kHz vocal clarity boost; ~0.78 MB/min)
REM set "AGA_RATE=--voice --rate 13379"

set "AGA_VOL=1.6"
set "AGA_OUT=aga_out"

echo.
echo Starting EZ-FLASH .AGA Batch Encoder (v5.0g)...
python "%~dp0aga_batch_encode.py" %* %AGA_RATE% --vol %AGA_VOL% -o "%AGA_OUT%"
echo.
pause
