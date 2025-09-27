#!/usr/bin/env python3
# extract_audio.py
"""
Extract clean audio for transcription.

Usage:
  python extract_audio.py <INPUT_VIDEO> [--out data/audio] [--rate 16000] [--channels 1] [--format wav] [--overwrite]

Defaults:
  - 16 kHz mono WAV (pcm_s16le) -> best for Whisper
  - Writes to data/audio/<basename>_16k_mono.wav

Behavior:
  - If input has no audio, creates a silent WAV matching the video duration.
  - Prints the output path on success.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

# ---------- helpers ----------
def sh(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, text=True)

def sh_out(cmd: list[str]) -> str:
    return subprocess.check_output(cmd, text=True).strip()

def ffprobe_json(path: str) -> dict:
    return json.loads(sh_out([
        "ffprobe", "-v", "error",
        "-print_format", "json",
        "-show_format", "-show_streams",
        path
    ]))

def has_audio(meta: dict) -> bool:
    return any(s.get("codec_type") == "audio" for s in meta.get("streams", []))

def duration_seconds(meta: dict) -> float:
    # Prefer format.duration; fall back to stream duration
    dur = meta.get("format", {}).get("duration")
    if dur is not None:
        try: return float(dur)
        except: pass
    for s in meta.get("streams", []):
        d = s.get("duration")
        if d:
            try: return float(d)
            except: pass
    return 0.0

def safe_basename(p: Path) -> str:
    return p.stem.replace(" ", "_")

# ---------- main ----------
def main():
    ap = argparse.ArgumentParser(description="Extract audio for transcription (16k mono WAV by default).")
    ap.add_argument("input", help="Input video/audio file (e.g., downloads/xxx.mp4)")
    ap.add_argument("--out", default="data/audio", help="Output folder (default: data/audio)")
    ap.add_argument("--rate", type=int, default=16000, help="Sample rate (default: 16000)")
    ap.add_argument("--channels", type=int, default=1, help="Channels (default: 1 = mono)")
    ap.add_argument("--format", choices=["wav", "m4a"], default="wav", help="Output format (default: wav)")
    ap.add_argument("--overwrite", action="store_true", help="Overwrite existing output")
    args = ap.parse_args()

    inp = Path(args.input)
    if not inp.exists():
        print(f"❌ Not found: {inp}", file=sys.stderr)
        return 2

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    base = safe_basename(inp)
    suffix = f"_{args.rate//1000}k_{'mono' if args.channels==1 else str(args.channels)+'ch'}"
    ext = ".wav" if args.format == "wav" else ".m4a"
    out_path = outdir / f"{base}{suffix}{ext}"

    if out_path.exists() and not args.overwrite:
        print(f"➡️  Already exists: {out_path}")
        print(out_path)
        return 0

    # Probe input
    try:
        meta = ffprobe_json(str(inp))
    except Exception as e:
        print(f"❌ ffprobe failed: {e}", file=sys.stderr)
        return 3

    dur = max(0.0, duration_seconds(meta))
    got_audio = has_audio(meta)

    # Build ffmpeg command
    ff = ["ffmpeg", "-y" if args.overwrite else "-n", "-hide_banner", "-loglevel", "error"]

    if got_audio:
        # Map the first audio stream (if exists) and resample
        ff += ["-i", str(inp), "-vn", "-map", "0:a:0?"]
        if args.format == "wav":
            ff += ["-c:a", "pcm_s16le", "-ar", str(args.rate), "-ac", str(args.channels)]
        else:
            # m4a (AAC)
            ff += ["-c:a", "aac", "-b:a", "160k", "-ar", str(args.rate), "-ac", str(args.channels)]
    else:
        # No audio track → synthesize silence to match duration
        if dur <= 0.0:
            print("❌ Could not determine duration to synthesize silent audio.", file=sys.stderr)
            return 4
        ff += [
            "-f", "lavfi",
            "-i", f"anullsrc=channel_layout={'mono' if args.channels==1 else 'stereo'}:sample_rate={args.rate}",
            "-t", f"{dur}"
        ]
        if args.format == "wav":
            ff += ["-c:a", "pcm_s16le"]
        else:
            ff += ["-c:a", "aac", "-b:a", "160k"]

    ff += [str(out_path)]

    # Run ffmpeg
    ret = subprocess.run(ff).returncode
    if ret != 0:
        print("❌ ffmpeg failed.", file=sys.stderr)
        return 5

    print(f"✅ Audio written: {out_path}")
    # Print the absolute path on the last line (handy for scripts)
    print(out_path.resolve())
    return 0

if __name__ == "__main__":
    sys.exit(main())
