#!/usr/bin/env python3
# yt_download.py
"""
Robust YouTube downloader (yt-dlp) with smart fallbacks.

Usage:
  python yt_download.py <URL> [--out downloads] [--nocookies] [--proxy PROXY]
                        [--audio-only]

Notes:
- By default it tries Android client + Chrome cookies (best for SABR/403),
  then Android w/o cookies, then Web client with/without cookies, then itag 22.
- Outputs MP4 (or M4A if --audio-only).
"""

import os
import sys
import traceback
import argparse
from typing import Dict, Any, List, Tuple

try:
    from yt_dlp import YoutubeDL
except Exception:
    print("yt-dlp not installed. Install/update:\n  python -m pip install -U --pre yt-dlp")
    sys.exit(2)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
)

def log(msg: str) -> None:
    print(msg, flush=True)

def try_download(url: str, output_dir: str, opts: Dict[str, Any], label: str) -> Tuple[bool, str]:
    os.makedirs(output_dir, exist_ok=True)

    # Base options shared across attempts
    base_opts: Dict[str, Any] = {
        # Safer filenames + tidy paths
        "restrictfilenames": True,
        "paths": {"home": output_dir},                     # all files under output_dir
        "outtmpl": {"default": "%(title).180s.%(ext)s"},  # avoid super-long names

        # Formats & merging
        "merge_output_format": "mp4",
        "postprocessors": [
            {  # belt & suspenders convert if needed
                "key": "FFmpegVideoConvertor",
                "preferedformat": "mp4"
            }
        ],

        # Robustness
        "retries": 5,
        "fragment_retries": 5,
        "file_access_retries": 5,
        "concurrent_fragment_downloads": 5,
        "continuedl": True,            # resume
        "nopart": False,               # .part for resilience
        "nocheckcertificate": True,

        # Headers & UA
        "http_headers": {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"},

        # Output verbosity
        "quiet": False,
        "no_warnings": False,
        "progress": True,
        "noplaylist": True,            # single link

        # Speed tweaks (yt throttling)
        # "throttledratelimit": 1048576,  # uncomment if needed (1 MiB/s)
    }

    final_opts = {**base_opts, **opts}
    log(f"\n=== Attempt: {label} ===")
    try:
        with YoutubeDL(final_opts) as ydl:
            ydl.download([url])
        return True, f"Success with: {label}"
    except Exception as e:
        return False, f"{label} failed: {e}\n{traceback.format_exc(limit=1)}"

def build_attempts(use_cookies: bool, audio_only: bool) -> List[Tuple[str, Dict[str, Any]]]:
    attempts: List[Tuple[str, Dict[str, Any]]] = []

    # Format strings
    if audio_only:
        fmt_best = "ba[ext=m4a]/bestaudio/best"
    else:
        # prefer mp4 video + m4a audio, then fallback
        fmt_best = "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/best"

    # 1) Android client + Chrome cookies
    if use_cookies:
        attempts.append((
            "Android client + Chrome cookies",
            {
                "format": fmt_best,
                "extractor_args": {"youtube": {"player_client": ["android"]}},
                "cookiesfrombrowser": ("chrome",),
            }
        ))

    # 2) Android client, no cookies
    attempts.append((
        "Android client, no cookies",
        {
            "format": fmt_best,
            "extractor_args": {"youtube": {"player_client": ["android"]}},
        }
    ))

    # 3) Web client + Chrome cookies
    if use_cookies:
        attempts.append((
            "Web client + Chrome cookies",
            {
                "format": fmt_best,
                "cookiesfrombrowser": ("chrome",),
            }
        ))

    # 4) Web client, no cookies
    attempts.append((
        "Web client, no cookies",
        {"format": fmt_best}
    ))

    # 5) Legacy itag 22 + cookies (single mp4)
    if not audio_only and use_cookies:
        attempts.append((
            "Legacy itag 22 MP4 + cookies",
            {"format": "22/best[ext=mp4]/best", "cookiesfrombrowser": ("chrome",)}
        ))

    # 6) Legacy itag 22 no cookies
    if not audio_only:
        attempts.append((
            "Legacy itag 22 MP4, no cookies",
            {"format": "22/best[ext=mp4]/best"}
        ))

    return attempts

def main() -> int:
    ap = argparse.ArgumentParser(description="Robust YouTube downloader (yt-dlp) with smart fallbacks.")
    ap.add_argument("url", nargs="?", help="YouTube URL")
    ap.add_argument("--out", default="downloads", help="Output folder (default: downloads)")
    ap.add_argument("--nocookies", action="store_true", help="Do NOT use Chrome cookies")
    ap.add_argument("--proxy", default=None, help="Proxy URL if needed, e.g., http://127.0.0.1:7890")
    ap.add_argument("--audio-only", action="store_true", help="Download audio only (M4A)")

    args = ap.parse_args()
    url = args.url or input("Enter YouTube video URL: ").strip()
    output_dir = args.out
    use_cookies = not args.nocookies
    audio_only = args.audio_only

    attempts = build_attempts(use_cookies=use_cookies, audio_only=audio_only)

    errors: List[str] = []
    for label, opts in attempts:
        # add per-run toggles
        if args.proxy:
            opts = {**opts, "proxy": args.proxy}

        # Audio-only tweaks
        if audio_only:
            opts = {
                **opts,
                "merge_output_format": "m4a",
                "postprocessors": [
                    {"key": "FFmpegAudioConvertor", "preferredcodec": "m4a"}
                ],
            }

        ok, msg = try_download(url, output_dir, opts, label)
        if ok:
            log("\n✅ Download completed! Check the output folder.")
            return 0
        else:
            log(msg)
            errors.append(msg)

    log("\n❌ All attempts failed. Common fixes:")
    log("  • Update yt-dlp:  python -m pip install -U --pre yt-dlp")
    log("  • Try with Chrome cookies:  --nocookies  (omit this flag to use cookies)")
    log("  • Or manually:  yt-dlp --cookies-from-browser chrome -f \"bv*+ba/best\" -o \"downloads/%(title)s.%(ext)s\" <URL>")
    log("  • Disable VPN/proxy or set one with --proxy.")
    if errors:
        log("\nLast error summary:\n" + errors[-1])
    return 1

if __name__ == "__main__":
    sys.exit(main())
