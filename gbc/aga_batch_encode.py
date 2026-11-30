#!/usr/bin/env python3
"""
Argie EZ-FLASH Omega DE .AGA Audio & Podcast/Lecture Batch Converter (v5.0g)
===========================================================================
Converts ANY audio or video file (.mp3, .flac, .m4a, .wav, .ogg, .opus, .aac,
.mp4, .mkv, .webm, .mov, .avi) into a compact .AGA (Argie GBA Audio) file for
argie_ezflash_aga_player.gba on EZ-FLASH Omega Definitive Edition!

What's New in v5.0g (Windows Python 3.13 Unicode & 300-Track Playlist Fix):
- 100% Unicode & Emoji Safe on Windows (Python 3.11 / 3.12 / 3.13):
  * Eliminates `subprocess.run(..., text=True)` Windows cp1252 `_readerthread`
    crashes (`UnicodeDecodeError: 'charmap' codec can't decode byte 0x8d`) by
    reading raw binary pipes and decoding with `utf-8 (errors='replace')`.
  * Reconfigures `sys.stdout` and `sys.stderr` to UTF-8 with replacement so
    filenames with emoji (🤍, ✨), Nordic/European letters (Ø, ö, é), or special
    slashes (⁄) never crash the Windows console.
  * Automatically transliterates output `.aga` filenames to clean FAT32/GBA-safe
    ASCII (`Ø -> O`, `⁄ -> -`, stripping emoji & trailing spaces) so GBA FatFs
    always displays the full song title instead of falling back to `8.3` (`SWUM~1.AGA`).
  * Smart Resume / Auto-Rename: if you re-run after an interrupted batch, any
    already-converted `.aga` tracks in `aga_out/` (even with old Unicode names)
    are automatically renamed to clean ASCII and skipped in 0.00s (pass
    `--overwrite` to force re-encoding).
"""

import argparse
import glob
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import unicodedata

# Ensure Windows cp1252 console never crashes when printing Unicode/emoji filenames
try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

try:
    import numpy as np
except ImportError:
    np = None

SUPPORTED_EXTS = {
    ".mp3", ".flac", ".m4a", ".wav", ".ogg", ".opus", ".aac", ".wma", ".aiff",
    ".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".ts", ".flv", ".mpg", ".mpeg"
}

TRANSLIT_MAP = {
    "Ø": "O", "ø": "o", "Æ": "AE", "æ": "ae", "Œ": "OE", "œ": "oe",
    "ß": "ss", "Ł": "L", "ł": "l", "Đ": "D", "đ": "d", "Ð": "D", "ð": "d",
    "Þ": "Th", "þ": "th", "⁄": "-", "∕": "-", "／": "-", "＼": "-",
    "–": "-", "—": "-", "―": "-", "−": "-", "…": "...",
    "‘": "'", "’": "'", "‚": "'", "´": "'", "`": "'",
    "“": "'", "”": "'", "„": "'", "«": "'", "»": "'",
    "×": "x", "÷": "/", "｜": "-", "|": "-"
}


def sanitize_gba_stem(stem):
    """
    Transliterates a Unicode/emoji filename stem into a clean, readable ASCII
    filename stem safe for Windows, FAT32, and GBA FatFs (CP437).
    """
    s = str(stem or "")
    for k, v in TRANSLIT_MAP.items():
        if k in s:
            s = s.replace(k, v)
    # Decompose accented Latin characters (e.g., é -> e) and drop combining marks / emoji
    s = unicodedata.normalize("NFKD", s)
    out_chars = []
    for ch in s:
        code = ord(ch)
        if 32 <= code <= 126:
            if ch in '<>:"/\\|?*':
                out_chars.append("-")
            else:
                out_chars.append(ch)
        else:
            out_chars.append(" ")
    cleaned = "".join(out_chars)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ._-")
    if not cleaned:
        cleaned = "Track"
    # Keep stem under 110 chars so FAT32 LFN + folder path stays compact
    if len(cleaned) > 110:
        cleaned = cleaned[:110].rstrip(" ._-")
    return cleaned


def find_windows_ffmpeg_candidates():
    cands = []
    script_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
    cands.append(os.path.join(script_dir, "ffmpeg.exe"))
    cands.append(os.path.join(os.getcwd(), "ffmpeg.exe"))
    cands.append(r"C:\ffmpeg\bin\ffmpeg.exe")
    cands.append(r"C:\ProgramData\chocolatey\bin\ffmpeg.exe")

    local_app = os.environ.get("LOCALAPPDATA", "")
    user_prof = os.environ.get("USERPROFILE", "")
    if local_app:
        cands.append(os.path.join(local_app, "Microsoft", "WinGet", "Links", "ffmpeg.exe"))
        winget_pkgs = os.path.join(local_app, "Microsoft", "WinGet", "Packages")
        if os.path.isdir(winget_pkgs):
            for root, _dirs, files in os.walk(winget_pkgs):
                if "ffmpeg.exe" in files:
                    cands.append(os.path.join(root, "ffmpeg.exe"))
    if user_prof:
        cands.append(os.path.join(user_prof, "scoop", "shims", "ffmpeg.exe"))
        cands.append(os.path.join(user_prof, "scoop", "apps", "ffmpeg", "current", "bin", "ffmpeg.exe"))

    cands.append(os.path.expanduser("~/.local/bin/ffmpeg"))
    return cands


def find_ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return os.path.abspath(exe)
    for cand in find_windows_ffmpeg_candidates():
        if cand and os.path.isfile(cand):
            return os.path.abspath(cand)
    try:
        import imageio_ffmpeg
        return os.path.abspath(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        pass
    raise RuntimeError("FFmpeg not found! Install ffmpeg or run: pip install imageio-ffmpeg")


def get_duration_sec(ffmpeg_exe, path):
    """Reads media duration using raw bytes pipe (never triggers Windows cp1252 _readerthread!)."""
    p = subprocess.run(
        [ffmpeg_exe, "-hide_banner", "-i", path],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )
    text = (p.stderr or b"").decode("utf-8", errors="replace")
    for line in text.splitlines():
        if "Duration:" in line:
            try:
                part = line.split("Duration:")[1].split(",")[0].strip()
                h, m, s = part.split(":")
                return int(h) * 3600 + int(m) * 60 + float(s)
            except Exception:
                pass
    return 0.0


def make_fallback_cover_rgb24(title_text, subtitle_text="AGA AUDIO + 5 GBA VISUALIZERS"):
    """Generates a clean 240x160 RGB24 cover card if no album art / video stream exists."""
    W, H = 240, 160
    buf = bytearray(W * H * 3)
    for y in range(H):
        for x in range(W):
            idx = (y * W + x) * 3
            r = 22 + (y * 18) // H
            g = 24 + (x * 20) // W
            b = 44 + ((x + y) * 28) // (W + H)
            if y < 22 or y >= H - 22:
                r, g, b = 14, 16, 28
            elif (x in (8, W - 9)) or (y in (22, H - 23)):
                r, g, b = 90, 175, 245
            buf[idx] = min(255, r)
            buf[idx + 1] = min(255, g)
            buf[idx + 2] = min(255, b)
    return bytes(buf)


def extract_cover_rgb24(ffmpeg_exe, input_path, cover_path=None, dur_sec=0.0):
    """Extracts a 240x160 RGB24 thumbnail from --cover, embedded artwork, or video frame."""
    src = cover_path if (cover_path and os.path.isfile(cover_path)) else input_path
    seek_args = []
    if src == input_path and dur_sec > 4.0:
        seek_t = min(30.0, max(1.0, dur_sec * 0.15))
        seek_args = ["-ss", f"{seek_t:.2f}"]

    cmd = [
        ffmpeg_exe, "-hide_banner", "-loglevel", "error",
        *seek_args, "-i", src,
        "-frames:v", "1",
        "-vf", "scale=240:160:force_original_aspect_ratio=decrease,pad=240:160:(ow-iw)/2:(oh-ih)/2:color=0x161824",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"
    ]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode == 0 and len(p.stdout) == 240 * 160 * 3:
        return p.stdout

    if seek_args:
        cmd_no_seek = [
            ffmpeg_exe, "-hide_banner", "-loglevel", "error",
            "-i", src, "-frames:v", "1",
            "-vf", "scale=240:160:force_original_aspect_ratio=decrease,pad=240:160:(ow-iw)/2:(oh-ih)/2:color=0x161824",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"
        ]
        p2 = subprocess.run(cmd_no_seek, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if p2.returncode == 0 and len(p2.stdout) == 240 * 160 * 3:
            return p2.stdout

    return make_fallback_cover_rgb24(os.path.basename(input_path))


def encode_single_keyframe_agv_slot(rgb24_bytes):
    """
    Encodes a single 240x160 RGB24 image into an AGV1 Mode 3 16-bit BGR555 4x4 cell keyframe block
    (600 bytes of 2-bit cell modes + 16-bit BGR555 payload, <= 9,600 bytes total < 10 KB g_frame_buf)
    that decodes both full-screen in decode_agv_frame() and as a 60x40 thumbnail in decode_agv_thumbnail_60x40()!
    """
    W, H = 240, 160
    modes = bytearray(600)
    payload = bytearray()

    cell_infos = []
    for cy in range(0, H, 4):
        for cx in range(0, W, 4):
            pixels = []
            lumas = []
            r_sum = g_sum = b_sum = 0
            for dy in range(4):
                row_off = ((cy + dy) * W + cx) * 3
                for dx in range(4):
                    p = row_off + dx * 3
                    r = rgb24_bytes[p]
                    g = rgb24_bytes[p + 1]
                    b = rgb24_bytes[p + 2]
                    r_sum += r
                    g_sum += g
                    b_sum += b
                    c555 = (r >> 3) | ((g >> 3) << 5) | ((b >> 3) << 10)
                    lum = (r * 77 + g * 150 + b * 29) >> 8
                    pixels.append(c555)
                    lumas.append(lum)
            avg_c = ((r_sum >> 4) >> 3) | (((g_sum >> 4) >> 3) << 5) | (((b_sum >> 4) >> 3) << 10)
            min_l = min(lumas)
            max_l = max(lumas)
            span = max_l - min_l
            if span <= 10:
                cell_infos.append((0, avg_c, avg_c, 0))
            else:
                min_idx = lumas.index(min_l)
                max_idx = lumas.index(max_l)
                c0 = pixels[min_idx]
                c1 = pixels[max_idx]
                mid = (min_l + max_l) >> 1
                mask = 0
                for bit_i in range(16):
                    if lumas[bit_i] > mid:
                        mask |= (1 << bit_i)
                cell_infos.append((span, c0, c1, mask))

    spans = sorted([info[0] for info in cell_infos if info[0] > 0], reverse=True)
    thr = spans[999] if len(spans) > 1000 else 1

    for idx, (span, c0, c1, mask) in enumerate(cell_infos):
        if span >= thr and span > 0:
            m = 2
            modes[idx >> 2] |= (m << ((idx & 3) << 1))
            payload.extend(struct.pack("<3H", c0, c1, mask))
        else:
            m = 1
            modes[idx >> 2] |= (m << ((idx & 3) << 1))
            payload.extend(struct.pack("<H", c0))

    out = modes + payload
    while len(out) % 16 != 0:
        out.append(0)
    return bytes(out)


def is_valid_aga_file(path):
    try:
        if not os.path.isfile(path) or os.path.getsize(path) < 1024:
            return False
        with open(path, "rb") as f:
            magic = f.read(4)
        return magic == b"AGV1"
    except Exception:
        return False


def convert_to_aga(
    ffmpeg_exe,
    input_path,
    output_path,
    audio_rate=16384,
    fps=15,
    volume=1.0,
    voice_mode=False,
    cover_path=None
):
    t0 = time.perf_counter()
    dur_sec = get_duration_sec(ffmpeg_exe, input_path)

    # 1. Extract and encode single shared 240x160 cover art / lecture thumbnail in AGV1 Mode 3 4x4 cell format
    rgb24 = extract_cover_rgb24(ffmpeg_exe, input_path, cover_path=cover_path, dur_sec=dur_sec)
    frame_blob = encode_single_keyframe_agv_slot(rgb24)

    # 2. Extract and normalize 8-bit signed PCM audio
    if voice_mode:
        af = f"highpass=f=80,lowpass=f=7200,dynaudnorm=f=250:g=15:p=0.90:m=4.0:t=0.03:b=1,volume={volume:.2f},alimiter=limit=0.95:level=false"
    else:
        af = f"dynaudnorm=f=400:g=21:p=0.92:m=2.2:t=0.04:b=1,volume={volume:.2f},alimiter=limit=0.95:level=false"

    cmd_aud = [
        ffmpeg_exe, "-hide_banner", "-loglevel", "error",
        "-i", input_path,
        "-vn", "-ac", "1", "-ar", str(audio_rate),
        "-af", af,
        "-f", "s8", "pipe:1"
    ]
    pa = subprocess.run(cmd_aud, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if pa.returncode != 0 or len(pa.stdout) == 0:
        err_msg = (pa.stderr or b"").decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Audio extraction failed for {input_path}: {err_msg}")

    raw_pcm = pa.stdout
    real_dur = len(raw_pcm) / float(audio_rate)
    fps = max(5, min(60, int(fps)))
    total_frames = max(1, int(round(real_dur * fps)))
    vpf = max(1, int(round(60.0 / fps)))
    kf_int = 1
    seek15 = 15 * fps
    seek30 = 30 * fps
    audio_step = max(32, int(round(audio_rate / 60.0)))
    timer0_reload = (65536 - int(round(16777216.0 / audio_rate))) & 0xFFFF

    # 3. Build exact 40-byte AgvHeaderFixed (<10I) + 16-byte aligned byte-offset index table
    hdr_words = 10 + total_frames
    hdr_bytes = hdr_words * 4
    pad_hdr = (16 - (hdr_bytes % 16)) % 16
    data_start = hdr_bytes + pad_hdr
    single_off_word = (data_start | 0x80000000) & 0xFFFFFFFF
    audio_off = data_start + len(frame_blob)

    needed_audio = ((int((total_frames * audio_rate) // fps) + 4096 + 15) & ~15)
    if needed_audio < len(raw_pcm) + 64:
        needed_audio = (len(raw_pcm) + 4096 + 15) & ~15
    audio_bytes = bytearray(needed_audio)
    audio_bytes[:len(raw_pcm)] = raw_pcm
    if needed_audio >= 16:
        audio_bytes[-16:-8] = b"ARV45OK!"

    hdr_buf = bytearray(data_start)
    struct.pack_into(
        "<10I", hdr_buf, 0,
        0x31564741,  # "AGV1"
        total_frames,
        vpf,
        audio_rate,
        audio_step,
        audio_off,
        kf_int,
        seek15,
        seek30,
        timer0_reload
    )
    struct.pack_into(f"<{total_frames}I", hdr_buf, 40, *([single_off_word] * total_frames))

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "wb") as f:
        f.write(hdr_buf)
        f.write(frame_blob)
        f.write(audio_bytes)

    elapsed = max(0.001, time.perf_counter() - t0)
    out_mb = os.path.getsize(output_path) / (1024.0 * 1024.0)
    speed_x = real_dur / elapsed
    print(
        f"[OK] {os.path.basename(output_path)} | {real_dur:.1f}s ({real_dur/60.0:.1f}m) | "
        f"{audio_rate} Hz | {out_mb:.2f} MiB | encoded in {elapsed:.2f}s ({speed_x:.1f}x realtime)"
    )


def collect_inputs(paths):
    files = []
    for p in paths:
        if os.path.isdir(p):
            for root, _, fns in os.walk(p):
                for fn in sorted(fns):
                    ext = os.path.splitext(fn)[1].lower()
                    if ext in SUPPORTED_EXTS:
                        files.append(os.path.join(root, fn))
        elif os.path.isfile(p):
            files.append(p)
        else:
            for g in sorted(glob.glob(p)):
                if os.path.isfile(g):
                    files.append(g)
    return files


def main():
    ap = argparse.ArgumentParser(
        description="Argie EZ-FLASH Omega DE .AGA Audio & Podcast/Lecture Batch Converter (v5.0g)"
    )
    ap.add_argument("inputs", nargs="*", help="Input audio/video files or folders (.mp3, .flac, .m4a, .wav, .mp4, .mkv, .webm, .mov)")
    ap.add_argument("-i", "--input", help="Single input file or folder")
    ap.add_argument("-o", "--output", help="Output .aga file or output folder (default: './aga_out')")
    ap.add_argument("--rate", type=int, default=16384, choices=[13379, 16384, 21024], help="PCM sample rate in Hz (16384=Standard, 21024=Hi-Fi Music, 13379=Long Podcast/Lecture)")
    ap.add_argument("--fps", type=int, default=15, help="Timeline tick rate (default: 15; visualizers always render at 60fps VBlank!)")
    ap.add_argument("--volume", type=float, default=1.0, help="Audio gain multiplier after dynaudnorm + soft limiter (default: 1.0)")
    ap.add_argument("--voice", action="store_true", help="Enable Spoken-Word / Podcast / Lecture vocal bandpass + clarity filter")
    ap.add_argument("--cover", help="Optional custom cover image (.png / .jpg) for the 240x160 thumbnail slot")
    ap.add_argument("--overwrite", action="store_true", help="Re-encode even if the output .aga file already exists in aga_out")
    ap.add_argument("--keep-unicode-names", action="store_true", help="Keep raw Unicode characters in output .aga filenames instead of GBA-safe ASCII transliteration")
    args = ap.parse_args()

    raw_inputs = list(args.inputs or [])
    if args.input:
        raw_inputs.append(args.input)
    if not raw_inputs:
        for fn in sorted(os.listdir(".")):
            if os.path.splitext(fn)[1].lower() in SUPPORTED_EXTS:
                raw_inputs.append(fn)

    files = collect_inputs(raw_inputs)
    if not files:
        print("No audio or video files found. Pass files/folders or place .mp3/.flac/.m4a/.wav/.mp4/.mkv/.webm files in this directory.")
        sys.exit(1)

    ffmpeg_exe = find_ffmpeg()
    out_arg = args.output or "aga_out"

    print(f"=== Argie .AGA Audio & Podcast/Lecture Converter v5.0g ({len(files)} file(s), {args.rate} Hz) ===")
    ok_count = 0
    skip_count = 0
    err_count = 0
    for idx, in_path in enumerate(files, 1):
        raw_stem = os.path.splitext(os.path.basename(in_path))[0]
        clean_stem = raw_stem.strip() if args.keep_unicode_names else sanitize_gba_stem(raw_stem)
        if len(files) == 1 and out_arg.lower().endswith(".aga"):
            out_path = out_arg
        else:
            os.makedirs(out_arg, exist_ok=True)
            out_path = os.path.join(out_arg, f"{clean_stem}.aga")
            # Check if an older run already wrote raw_stem.aga with Unicode characters
            old_unicode_path = os.path.join(out_arg, f"{raw_stem}.aga")
            if old_unicode_path != out_path and os.path.isfile(old_unicode_path) and not os.path.isfile(out_path):
                try:
                    os.replace(old_unicode_path, out_path)
                    print(f"[{idx}/{len(files)}] Renamed existing Unicode track -> {os.path.basename(out_path)}")
                except Exception:
                    pass

        if not args.overwrite and is_valid_aga_file(out_path):
            print(f"[{idx}/{len(files)}] [SKIP - ALREADY CONVERTED] {os.path.basename(out_path)}")
            skip_count += 1
            continue

        print(f"[{idx}/{len(files)}] Converting: {in_path} -> {out_path}")
        try:
            convert_to_aga(
                ffmpeg_exe=ffmpeg_exe,
                input_path=in_path,
                output_path=out_path,
                audio_rate=args.rate,
                fps=args.fps,
                volume=args.volume,
                voice_mode=args.voice,
                cover_path=args.cover
            )
            ok_count += 1
        except Exception as e:
            print(f"[ERROR] {in_path}: {e}")
            err_count += 1

    print(f"=== Finished! Converted: {ok_count} | Skipped (already done): {skip_count} | Errors: {err_count} ===")


if __name__ == "__main__":
    main()
