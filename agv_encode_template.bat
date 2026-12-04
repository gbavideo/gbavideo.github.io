@echo off
REM ============================================================================
REM Argie's EZ-FLASH .AGV & .GBA Batch Encoder - Windows .bat Template (v4.9f)
REM Zero-if edition: immune to cmd.exe quote / parenthesis / backslash errors!
REM Put this .bat and agv_batch_encode.py inside your videos folder and double-click,
REM or edit INPUT_PATH below, or drag-and-drop a video file/folder onto this .bat!
REM ============================================================================

REM 1. Input video file or folder (leave as . to scan the folder this .bat is in!)
set "INPUT_PATH=."

REM 2. Output folder (leave blank to save next to the source videos)
set "OUTPUT_DIR="

REM 3. Output Format: --agv (SD stream, default), --gba (ROM), or --both
set "FORMAT_FLAG=--agv"

REM 4. Video & Audio Settings
REM Leave FPS blank (or 0 / source) to automatically use the source video's FPS!
REM Leave KBPS blank for automatic 150 kbps (100 kbps for >48m movies)
set "FPS="
set "KBPS=150"
REM AUDIO_RATE options: 21024 (Ultra Hi-Fi default), 18157, 16384, 13379, or 10512
set "AUDIO_RATE=21024"
REM Set VOICE_COMP=1 to enable spoken-word / lecture / dialogue clarity compression (independent of AUDIO_RATE!)
set "VOICE_COMP=0"
set "VOLUME=1.0"
set "BASS_BOOST=1.0"

REM 5. GBA LCD Color & Aspect Framing Settings
set "CONTRAST=1.10"
set "SATURATION=1.25"
REM Aspect ratio: auto, 16:9, 4:3, 3:2, or square
set "ASPECT=auto"
REM Set LETTERBOX=1 to preserve full frame with black bars (0 = 3:2 center-crop)
set "LETTERBOX=0"

REM 6. Subtitle Language, Styling & Folder Behavior
REM SUB_LANG = preferred embedded subtitle language (eng, jpn, spa, fre, ger, ita, por, rus, or track # like 0, 1)
set "SUB_LANG=eng"
REM SUB_HEIGHT = font height as %% of frame height (default: 8.5, supports decimals)
REM SUB_OUTLINE = black outline thickness on 480x320 2x canvas (default: 2.0 -> 1px on 240x160)
set "SUB_HEIGHT=8.5"
set "SUB_OUTLINE=2.0"
set "SUB_FONT=Arial"
REM Set KEEP_SUB_COLORS=1 to keep original .ass colors instead of crisp white
set "KEEP_SUB_COLORS=0"
REM Set NO_SUBS=1 to disable automatic subtitle burn-in
set "NO_SUBS=0"
REM Set OVERWRITE=1 to re-encode even if output file already exists
set "OVERWRITE=0"
REM Set NO_RECURSIVE=1 to only scan top-level folder (skip subfolders)
set "NO_RECURSIVE=0"

echo ============================================================================
echo Launching Argie's Batch Encoder v4.9f...
echo ============================================================================

python "%~dp0agv_batch_encode.py" %*

echo.
pause
