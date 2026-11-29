@echo off
REM ============================================================================
REM Argie EZ-FLASH Omega DE .AGA Audio & Podcast/Lecture Launcher (v5.0)
REM Zero-IF Windows Batch Template - Drop audio OR video files (.mp3, .flac,
REM .m4a, .wav, .ogg, .mp4, .mkv, .webm, .mov) onto this .bat or double-click
REM to convert all media files in the current folder to .AGA!
REM ============================================================================

set "AGA_RATE=16384"
set "AGA_VOL=1.6"
set "AGA_OUT=aga_out"

REM Uncomment the line below for Spoken-Word Podcasts & YouTube Lectures (13379 Hz + Vocal Clarity):
REM set "AGA_VOICE=--voice --rate 13379"

REM Uncomment the line below for Hi-Fi 21024 Hz Music Mode:
REM set "AGA_HI=--rate 21024"

echo ======================================================================
echo  Argie .AGA Audio ^& YouTube Podcast/Lecture Batch Converter (v5.0)
echo  Output Folder: %AGA_OUT%   Sample Rate: %AGA_RATE% Hz
echo ======================================================================

python "%~dp0aga_batch_encode.py" --rate %AGA_RATE% --volume %AGA_VOL% %AGA_VOICE% %AGA_HI% -o "%AGA_OUT%" %*

echo.
echo Done! Copy your .aga files and argie_ezflash_aga_player.gba to your SD card.
pause
