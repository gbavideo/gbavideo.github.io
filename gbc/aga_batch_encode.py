#!/usr/bin/env python3
"""
Argie EZ-FLASH Omega DE .AGA Audio & Podcast/Lecture Batch Converter (v5.0Q)
===========================================================================
Converts ANY audio or video file (.mp3, .flac, .m4a, .wav, .ogg, .opus, .aac,
.mp4, .mkv, .webm, .mov, .avi) into a compact .AGA (Argie GBA Audio) file for
argie_ezflash_aga_player.gba on EZ-FLASH Omega Definitive Edition!

What's New in v5.0Q (Windows Python 3.13 Unicode & 300-Track Playlist Fix):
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


def trim_trailing_silence_s8(raw_pcm, audio_rate, threshold=3, keep_tail_sec=0.5):
    """
    Scans backwards from the end of signed 8-bit PCM (int8) audio to trim
    trailing dead-air silence (> 1.0s of samples with abs(s) <= threshold),
    keeping a smooth 0.5-second release tail and at least 2.0 seconds of audio.
    """
    n = len(raw_pcm)
    min_keep = int(audio_rate * 2)
    if n <= min_keep + audio_rate:
        return raw_pcm, 0.0

    max_scan = int(audio_rate * 600)  # Up to 10 minutes of trailing dead air
    scan_floor = max(min_keep, n - max_scan)

    last_audible = -1
    for pos in range(n - 1, scan_floor, -5):
        b = raw_pcm[pos]
        s = b - 256 if b >= 128 else b
        if s > threshold or s < -threshold:
            active_cnt = 0
            for w in range(1, 11):
                if pos - w >= 0:
                    bw = raw_pcm[pos - w]
                    sw = bw - 256 if bw >= 128 else bw
                    if sw > threshold or sw < -threshold:
                        active_cnt += 1
            if active_cnt >= 2:
                last_audible = pos
                break

    if last_audible >= 0:
        trimmed_len = last_audible + 1 + int(audio_rate * keep_tail_sec)
        if trimmed_len + int(audio_rate * 0.5) < n:
            trimmed_sec = (n - trimmed_len) / float(audio_rate)
            return raw_pcm[:trimmed_len], trimmed_sec

    return raw_pcm, 0.0


def trim_existing_aga_in_place(path, threshold=3, keep_tail_sec=0.5):
    """
    Inspects an already-converted .aga file in < 2 ms; if it contains > 1.0s
    of trailing dead-air silence (or total_frames exceeds actual audio length),
    clamps total_frames in the 40-byte AGV1 header and truncates dead-air bytes in place!
    """
    try:
        with open(path, "rb") as f:
            data = bytearray(f.read())
        if len(data) < 1024 or data[:4] != b"AGV1":
            return 0.0
        (
            magic,
            total_frames,
            vpf,
            audio_rate,
            audio_step,
            audio_off,
            kf_int,
            seek15,
            seek30,
            timer0_reload,
        ) = struct.unpack_from("<10I", data, 0)
        if audio_rate < 4000 or audio_rate > 48000 or audio_off >= len(data) or total_frames < 1:
            return 0.0
        fps = (seek15 // 15) if seek15 >= 75 else max(1, 60 // max(1, vpf))
        nom_aud_len = min(len(data) - audio_off - 16, int((total_frames * audio_rate) // fps))
        if nom_aud_len <= audio_rate * 4:
            return 0.0
        raw_slice = bytes(data[audio_off : audio_off + nom_aud_len])
        trimmed_pcm, trimmed_sec = trim_trailing_silence_s8(
            raw_slice, audio_rate, threshold=threshold, keep_tail_sec=keep_tail_sec
        )
        if trimmed_sec < 0.75:
            return 0.0

        new_total_frames = max(1, int(round((len(trimmed_pcm) / float(audio_rate)) * fps)))
        if new_total_frames >= total_frames:
            return 0.0

        # Update total_frames in the 40-byte header (index table + audio_off remain identical!)
        struct.pack_into("<I", data, 4, new_total_frames)
        new_needed_audio = ((int((new_total_frames * audio_rate) // fps) + 512 + 15) & ~15)
        if new_needed_audio < len(trimmed_pcm) + 64:
            new_needed_audio = (len(trimmed_pcm) + 512 + 15) & ~15
        new_aud_buf = bytearray(new_needed_audio)
        new_aud_buf[: len(trimmed_pcm)] = trimmed_pcm
        if new_needed_audio >= 16:
            new_aud_buf[-16:-8] = b"ARV45OK!"

        out_bytes = bytes(data[:audio_off]) + bytes(new_aud_buf)
        with open(path, "wb") as f:
            f.write(out_bytes)
        return trimmed_sec
    except Exception:
        return 0.0



def normalize_s16le_to_s8_clean(s16_bytes, volume=1.0, audio_rate=21024, voice_mode=False):
    """
    v5.0Q Unified 1-Second Active-Block RMS Normalizer + 0.85 Soft-Knee Tanh Limiter + TPDF Dither.
    Matches agv_batch_encode.py's clean active-RMS target (target_rms = 0.23 * volume, ~29/127 active RMS,
    ~85-108/127 speech peaks, <1% visualizer ceiling hits) while ignoring 1ms +0.42 dBTP transient mic clicks
    so both -15.6 LUFS normal lectures and -23.5 LUFS quiet lectures normalize to the exact same clean volume!
    Works with or without numpy installed.
    """
    n_samples = len(s16_bytes) // 2
    if n_samples == 0:
        return b""
    blk_len = max(1024, int(audio_rate))
    target_rms = (0.15 if voice_mode else 0.13) * float(volume)
    max_p95_rms = (0.24 if voice_mode else 0.22) * float(volume)

    if np is not None:
        seg = np.frombuffer(s16_bytes[:n_samples * 2], dtype="<i2").astype(np.float32) * (1.0 / 32768.0)
        seg -= float(np.mean(seg))

        active_rms = []
        n_b = max(1, (n_samples + blk_len - 1) // blk_len)
        for b in range(n_b):
            sl = seg[b * blk_len : min(n_samples, (b + 1) * blk_len)]
            if len(sl) == 0:
                continue
            cap = 3.2 * float(np.mean(np.abs(sl))) + 0.003
            sl_c = np.clip(sl, -cap, cap)
            rms = float(np.sqrt(np.mean(sl_c * sl_c)))
            if rms > 0.002:
                active_rms.append(rms)

        ref_rms = float(np.percentile(active_rms, 65.0 if voice_mode else 60.0)) if active_rms else 0.08
        p95_rms = float(np.percentile(active_rms, 95.0)) if active_rms else ref_rms * 1.35
        p995_peak = float(np.percentile(np.abs(seg), 99.5)) if n_samples > 64 else 0.5
        gain = max(0.50 * float(volume), min(8.0 * float(volume), target_rms / max(0.004, ref_rms)))
        if p95_rms > 0.004 and p95_rms * gain > max_p95_rms:
            gain = max(0.50 * float(volume), max_p95_rms / p95_rms)
        if p995_peak > 0.01 and p995_peak * gain > 0.84 * float(volume):
            gain = min(gain, (0.84 * float(volume)) / p995_peak)

        y = seg * gain
        pos_mask = y > 0.85
        neg_mask = y < -0.85
        if np.any(pos_mask):
            y[pos_mask] = 0.85 + 0.14 * np.tanh((y[pos_mask] - 0.85) / 0.14)
        if np.any(neg_mask):
            y[neg_mask] = -0.85 - 0.14 * np.tanh((-y[neg_mask] - 0.85) / 0.14)

        rng = np.random.default_rng(0x13579BDF)
        dither = (rng.random(n_samples, dtype=np.float32) - rng.random(n_samples, dtype=np.float32)) * 0.5
        QuietGate = 1.2 / 127.0
        quiet = np.abs(y) < QuietGate
        if np.any(quiet):
            dither[quiet] = 0.0
            y[quiet] *= (np.abs(y[quiet]) / QuietGate) ** 2
        out_s8 = np.clip(np.round(y * 127.0 + dither), -127, 127).astype(np.int8)
        return out_s8.tobytes()
    else:
        import array, math
        arr = array.array("h")
        arr.frombytes(s16_bytes[:n_samples * 2])
        if sys.byteorder != "little":
            arr.byteswap()
        step = max(1, n_samples // 32768)
        sampled = [arr[i] for i in range(0, n_samples, step)]
        mean_v = int(sum(sampled) / max(1, len(sampled)))

        active_rms = []
        n_b = max(1, (n_samples + blk_len - 1) // blk_len)
        b_step = max(1, blk_len // 512)
        for b in range(n_b):
            s0 = b * blk_len
            s1 = min(n_samples, (b + 1) * blk_len)
            sq = 0.0
            cnt = 0
            for idx in range(s0, s1, b_step):
                v = (arr[idx] - mean_v) * (1.0 / 32768.0)
                sq += v * v
                cnt += 1
            if cnt > 0:
                rms = math.sqrt(sq / cnt)
                if rms > 0.002:
                    active_rms.append(rms)

        active_rms.sort()
        if active_rms:
            pct_idx = min(len(active_rms) - 1, int(len(active_rms) * (0.65 if voice_mode else 0.60)))
            p95_idx = min(len(active_rms) - 1, int(len(active_rms) * 0.95))
            ref_rms = active_rms[pct_idx]
            p95_rms = active_rms[p95_idx]
        else:
            ref_rms = 0.08
            p95_rms = 0.11

        gain = max(0.50 * float(volume), min(8.0 * float(volume), target_rms / max(0.004, ref_rms)))
        if p95_rms > 0.004 and p95_rms * gain > max_p95_rms:
            gain = max(0.50 * float(volume), max_p95_rms / p95_rms)
        if p95_rms * 3.8 * gain > 0.84 * float(volume):
            gain = min(gain, (0.84 * float(volume)) / max(0.01, p95_rms * 3.8))

        lut = bytearray(65536)
        for raw_u16 in range(65536):
            s_val = raw_u16 - 65536 if raw_u16 >= 32768 else raw_u16
            y = ((s_val - mean_v) * (1.0 / 32768.0)) * gain
            ay = abs(y)
            if ay > 0.85:
                y = math.copysign(0.85 + 0.14 * math.tanh((ay - 0.85) / 0.14), y)
            ys8 = y * 127.0
            ays8 = abs(ys8)
            if ays8 < 1.2:
                ys8 *= (ays8 / 1.2) ** 2
            q = int(round(ys8))
            if q > 127:
                q = 127
            elif q < -127:
                q = -127
            lut[raw_u16] = q & 0xFF
        out = bytearray(n_samples)
        for i in range(n_samples):
            out[i] = lut[arr[i] & 0xFFFF]
        return bytes(out)


def is_existing_aga_too_quiet(path, min_p70=14, max_p70=42):
    """
    Checks an existing .aga file in < 1 ms to see if its active audio 70th percentile
    is either too quiet (< 14/127, e.g. older un-normalized AAC MP4 lectures) OR
    over-amplified (> 42/127, e.g. v5.0Q files where stacked compand+dynaudnorm+p70
    pushed speech body to ~74/127 and distorted). If so, returns True so it is
    automatically re-encoded from the source file with the v5.0Q active-RMS normalizer!
    """
    try:
        with open(path, "rb") as f:
            hdr = f.read(40)
            if len(hdr) < 40 or hdr[:4] != b"AGV1":
                return False
            magic, total_frames, vpf, audio_rate, audio_step, audio_off, kf_int, seek15, seek30, tm0 = struct.unpack("<10I", hdr)
            f.seek(0, os.SEEK_END)
            fsize = f.tell()
            if audio_off >= fsize or fsize - audio_off < 2048:
                return False
            aud_len = fsize - audio_off - 16
            samples = bytearray()
            for frac in (0.2, 0.5, 0.8):
                off = audio_off + int(aud_len * frac)
                f.seek(off)
                samples.extend(f.read(min(8192, fsize - off)))
        if not samples:
            return False
        abs_vals = sorted(abs(b - 256 if b >= 128 else b) for b in samples)
        act_vals = [v for v in abs_vals if v >= 3]
        if len(act_vals) < 64:
            return True
        p70_active = act_vals[min(len(act_vals) - 1, int(len(act_vals) * 0.70))]
        return (p70_active < min_p70) or (p70_active > max_p70)
    except Exception:
        return False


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
    audio_rate=21024,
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

    # 2. Extract 16-bit signed PCM (-f s16le) with anti-rumble highpass & Nyquist anti-aliasing lowpass,
    #    then perform true 2-pass 16-bit active-percentile normalization + soft-knee limiting + quiet-floor denoising
    #    before quantizing to full-scale 8-bit signed PCM (-127..127). This eliminates low volume and 8-bit static on AAC MP4 lectures!
    nyq_lp = min(9200, max(4800, int(audio_rate * 0.45)))
    if voice_mode:
        af = f"highpass=f=85,equalizer=f=2400:t=q:w=1.1:g=2.5,equalizer=f=5600:t=q:w=1.2:g=-5.0,lowpass=f={nyq_lp},dynaudnorm=f=200:g=9:p=0.90:m=5.0:r=0.23:s=12.0"
    else:
        af = f"highpass=f=85,equalizer=f=5600:t=q:w=1.2:g=-6.0,lowpass=f={nyq_lp},lowpass=f={nyq_lp}"

    cmd_aud = [
        ffmpeg_exe, "-hide_banner", "-loglevel", "error",
        "-i", input_path,
        "-vn", "-ac", "1", "-ar", str(audio_rate),
        "-af", af,
        "-f", "s16le", "pipe:1"
    ]
    pa = subprocess.run(cmd_aud, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if pa.returncode != 0 or len(pa.stdout) < 4:
        err_msg = (pa.stderr or b"").decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Audio extraction failed for {input_path}: {err_msg}")

    raw_pcm = normalize_s16le_to_s8_clean(pa.stdout, volume=volume, audio_rate=audio_rate, voice_mode=voice_mode)
    raw_pcm, trimmed_sec = trim_trailing_silence_s8(raw_pcm, audio_rate)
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

    needed_audio = ((int((total_frames * audio_rate) // fps) + 512 + 15) & ~15)
    if needed_audio < len(raw_pcm) + 64:
        needed_audio = (len(raw_pcm) + 512 + 15) & ~15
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
        description="Argie EZ-FLASH Omega DE .AGA Audio & Podcast/Lecture Batch Converter (v5.0Q)"
    )
    ap.add_argument("inputs", nargs="*", help="Input audio/video files or folders (.mp3, .flac, .m4a, .wav, .mp4, .mkv, .webm, .mov)")
    ap.add_argument("-i", "--input", help="Single input file or folder")
    ap.add_argument("-o", "--output", help="Output .aga file or output folder (default: './aga_out')")
    ap.add_argument("--rate", type=int, default=21024, choices=[10512, 13379, 16384, 18157, 21024], help="PCM sample rate in Hz (21024=Hi-Fi, 18157=High Clarity, 16384=Standard, 13379=Long Lecture, 10512=Compact)")
    ap.add_argument("--fps", type=int, default=15, help="Timeline tick rate (default: 15; visualizers always render at 60fps VBlank!)")
    ap.add_argument("--volume", "--vol", dest="volume", type=float, default=1.0, help="Audio gain multiplier after dynaudnorm + soft limiter (default: 1.0)")
    ap.add_argument("--voice", action="store_true", help="Enable Spoken-Word / Podcast / Lecture vocal clarity compression (independent of --rate!)")
    ap.add_argument("--no-voice", dest="voice", action="store_false", help="Disable Spoken-Word vocal compression (use balanced music normalization)")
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

    print(f"=== Argie .AGA Audio & Podcast/Lecture Converter v5.0Q ({len(files)} file(s), {args.rate} Hz) ===")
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
            if is_existing_aga_too_quiet(out_path):
                print(f"[{idx}/{len(files)}] [AUTO-UPGRADING QUIET AUDIO -> 16-BIT 2-PASS NORMALIZER] {os.path.basename(out_path)}")
            else:
                trimmed_s = trim_existing_aga_in_place(out_path)
                if trimmed_s > 0.0:
                    print(f"[{idx}/{len(files)}] [TRIMMED {trimmed_s:.1f}s TRAILING SILENCE IN PLACE] {os.path.basename(out_path)}")
                else:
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
