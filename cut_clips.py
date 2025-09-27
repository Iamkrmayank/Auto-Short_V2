#!/usr/bin/env python3
# cut_clips.py
import json, subprocess, sys
from pathlib import Path

def run(cmd):
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)

def cut_clips(video_path: str, highlights_json: str, out_dir: str = "data/clips"):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    highlights = json.loads(Path(highlights_json).read_text(encoding="utf-8"))

    for i, h in enumerate(highlights, 1):
        start = h["start"]
        end   = h["end"]
        out   = out_dir / f"clip_{i:02d}.mp4"

        # use stream copy for speed if possible
        cmd = [
            "ffmpeg", "-y",
            "-ss", str(start),
            "-to", str(end),
            "-i", video_path,
            "-c:v", "libx264", "-crf", "18", "-preset", "fast",
            "-c:a", "aac", "-b:a", "128k",
            str(out)
        ]
        run(cmd)

    print(f"[cut_clips] wrote {len(highlights)} clips to {out_dir}")

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python cut_clips.py <VIDEO_PATH> <HIGHLIGHTS_JSON> [OUT_DIR]")
        sys.exit(1)
    video, highlights = sys.argv[1], sys.argv[2]
    outdir = sys.argv[3] if len(sys.argv) > 3 else "data/clips"
    cut_clips(video, highlights, outdir)
