#!/usr/bin/env python3
# add_background.py
import argparse, subprocess
from pathlib import Path

def run(cmd): print(" ".join(cmd)); subprocess.run(cmd, check=True)

def main():
    ap = argparse.ArgumentParser(description="Overlay clips onto a background image.")
    ap.add_argument("--in_dir",  default="data/clips",      help="Input clips directory")
    ap.add_argument("--out_dir", default="data/composite",  help="Output directory")
    ap.add_argument("--bg",      default="assets/backgrounds/bgcontentlabs.jpg", help="Background image")
    ap.add_argument("--mode",    choices=["portrait","landscape"], default="landscape",
                    help="Canvas orientation (default: landscape)")
    ap.add_argument("--fg", type=int, default=None,
                    help="Foreground size: height if portrait, width if landscape. If omitted, uses 1600 (portrait) or 960 (landscape).")
    args = ap.parse_args()

    in_dir  = Path(args.in_dir)
    out_dir = Path(args.out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    clips   = sorted(in_dir.glob("clip_*.mp4"))
    if not clips: 
        print(f"[add_background] No clips found in {in_dir}"); return

    # Canvas
    if args.mode == "portrait":
        CW, CH = 1080, 1920
        fg_size = args.fg or 1600      # foreground HEIGHT
        fg_scale = f"scale=-1:{fg_size}:flags=lanczos"
    else:
        CW, CH = 1920, 1080
        fg_size = args.fg or 960       # foreground WIDTH
        fg_scale = f"scale:{fg_size}:-1:flags=lanczos"  # shorthand allowed: scale=960:-1

        # write as standard "scale=960:-1" for clarity:
        fg_scale = f"scale={fg_size}:-1:flags=lanczos"

    for clip in clips:
        out = out_dir / clip.name.replace(".mp4", f"_{args.mode}_bg.mp4")
        # 1) Make BG exactly canvas (cover)  2) Resize FG  3) Center overlay
        filter_complex = (
            f"[1:v]scale={CW}:{CH}:force_original_aspect_ratio=increase,"
            f"crop={CW}:{CH}[bg];"
            f"[0:v]{fg_scale}[vid];"
            f"[bg][vid]overlay=(W-w)/2:(H-h)/2"
        )
        cmd = [
            "ffmpeg","-y","-i",str(clip), "-loop","1","-i",args.bg,
            "-filter_complex", filter_complex,
            "-shortest", str(out)
        ]
        run(cmd)

    print(f"[add_background] Wrote {len(clips)} composites → {out_dir}")

if __name__ == "__main__":
    main()
