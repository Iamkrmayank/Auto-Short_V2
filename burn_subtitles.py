#!/usr/bin/env python3
import subprocess
from pathlib import Path

def escape_sub_path(path: Path) -> str:
    p = str(path).replace("\\", "/")
    if len(p) > 1 and p[1] == ":":
        p = p[0] + "\\:" + p[2:]
    return p

def run(cmd):
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)

def burn_subtitles(composite_dir="data/composite", srt_dir="Transcriptions", out_dir="data/final"):
    Path(out_dir).mkdir(parents=True, exist_ok=True)

    for file in Path(composite_dir).glob("*.mp4"):
        # e.g., clip_01_landscape_bg.mp4 -> clip_01
        parts = file.stem.split("_")
        base = "_".join(parts[:2]) if len(parts) >= 2 else file.stem

        srt_path = Path(srt_dir) / f"{base}.srt"
        if not srt_path.exists():
            print(f"⚠️ No subtitles for {base}, skipping...")
            continue

        out_file = Path(out_dir) / f"{base}_final.mp4"
        srt_escaped = escape_sub_path(srt_path)

        # add quotes around the path inside the filter to be extra-safe
        vf = f"subtitles='{srt_escaped}':force_style='FontName=Arial,FontSize=16,MarginV=20,Outline=2'"

        cmd = ["ffmpeg", "-y", "-i", str(file), "-vf", vf, "-c:a", "copy", str(out_file)]
        run(cmd)
        print(f"✅ Subtitles burned: {out_file}")

if __name__ == "__main__":
    burn_subtitles()
