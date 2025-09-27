#!/usr/bin/env python3
# transcribe.py
import os, sys, json, mimetypes, requests, subprocess, shutil, tempfile, time
from pathlib import Path
from typing import List, Dict, Optional, Tuple

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

AZURE_WHISPER_URL = os.getenv("AZURE_WHISPER_URL")   # e.g. https://<res>.openai.azure.com/openai/deployments/<dep>/audio/transcriptions?api-version=2024-06-01
AZURE_API_KEY     = os.getenv("AZURE_API_KEY")

# ---------- utilities ----------
def die(msg: str, code: int = 2):
    print(msg, file=sys.stderr)
    sys.exit(code)

def _assert_env():
    if not AZURE_WHISPER_URL or not AZURE_API_KEY:
        die("Missing AZURE_WHISPER_URL or AZURE_API_KEY in .env")

def _guess_mime(p: Path) -> str:
    return mimetypes.guess_type(p.name)[0] or "application/octet-stream"

def _ffprobe_duration(path: str) -> Optional[float]:
    if not shutil.which("ffprobe"):
        return None
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error",
             "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1",
             path],
            text=True
        ).strip()
        return float(out)
    except Exception:
        return None

def _extract_audio_16k(src: str) -> Tuple[str, float]:
    """
    Extract/convert audio to 16kHz mono WAV for stable transcription.
    Returns (wav_path, duration_seconds).
    """
    if not shutil.which("ffmpeg"):
        # fallback: return original path
        dur = _ffprobe_duration(src) or 0.0
        return src, dur

    tmpdir = tempfile.mkdtemp(prefix="whisper_")
    wav = os.path.join(tmpdir, "audio16k.wav")
    cmd = [
        "ffmpeg", "-y", "-i", src,
        "-ac", "1",          # mono
        "-ar", "16000",      # 16 kHz
        "-vn",
        "-f", "wav", wav
    ]
    print("[transcribe] extracting audio 16 kHz mono…")
    subprocess.run(cmd, check=True)
    dur = _ffprobe_duration(wav) or 0.0
    return wav, dur

def _to_segments_verbose_json(data: dict) -> List[dict]:
    """
    Azure/OpenAI verbose_json format:
      { "text": "...", "segments": [{"start":0.0,"end":3.0,"text":"..."}] }
    """
    segs = []
    for s in data.get("segments", []):
        if "start" in s and "end" in s and "text" in s:
            segs.append({
                "start": float(s["start"]),
                "end": float(s["end"]),
                "text": str(s["text"])
            })
    return segs

def _write_json(path: Path, obj: dict | list):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)

def _fmt_ts(t: float) -> str:
    ms = int(round((t - int(t)) * 1000))
    s = int(t) % 60
    m = int(t // 60) % 60
    h = int(t // 3600)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def _segments_to_srt(segs: List[dict]) -> str:
    lines = []
    for i, s in enumerate(segs, 1):
        start = _fmt_ts(float(s["start"]))
        end   = _fmt_ts(float(s["end"]))
        text  = str(s.get("text", "")).strip()
        if not text:
            continue
        lines.append(f"{i}\n{start} --> {end}\n{text}\n")
    return "\n".join(lines)

def build_naive_segments(text: str, media_path: str) -> List[dict]:
    """
    Fallback when only 'text' exists:
    - Split into sentences
    - Spread evenly across duration (>=2.5s each)
    """
    import re
    sents = [s.strip() for s in re.split(r'(?<=[.!?])\s+', text) if s.strip()]
    if not sents:
        return []
    dur = _ffprobe_duration(media_path) or (len(sents) * 3.0)
    per = max(2.5, dur / max(1, len(sents)))
    segs, t = [], 0.0
    for s in sents:
        start = t
        end = min(dur, t + per)
        segs.append({"start": float(start), "end": float(end), "text": s})
        t = end
        if t >= dur: break
    return segs

# ---------- core ----------
def transcribe_audio(src_media: str, out_json: Path, make_srt: bool = True, extract_audio: bool = True) -> List[dict]:
    _assert_env()
    p = Path(src_media)
    if not p.exists():
        die(f"Not found: {p}", 1)

    # Pre-extract audio (recommended)
    media_for_api, _ = _extract_audio_16k(src_media) if extract_audio else (src_media, _ffprobe_duration(src_media) or 0.0)

    headers = {"api-key": AZURE_API_KEY}
    files = {
        "file": (Path(media_for_api).name, open(media_for_api, "rb"), _guess_mime(Path(media_for_api))),
        "response_format": (None, "verbose_json"),
        # Optional knobs:
        # "temperature": (None, "0"),
        # "language": (None, "en"),
    }

    # Simple retry loop
    last_exc = None
    for attempt in range(1, 4):
        try:
            print(f"[transcribe] sending to Azure Whisper (attempt {attempt})…")
            r = requests.post(AZURE_WHISPER_URL, headers=headers, files=files, timeout=900)
            r.raise_for_status()
            try:
                raw = r.json()
            except Exception:
                # if server returned non-JSON, surface text for debugging
                raise RuntimeError(f"Non-JSON response: {r.text[:500]}")
            break
        except Exception as e:
            last_exc = e
            print(f"[transcribe] attempt {attempt} failed: {e}")
            time.sleep(2 * attempt)
    else:
        raise RuntimeError(f"Transcription failed after retries: {last_exc}")

    # Save raw response for debugging (alongside)
    raw_path = out_json.with_suffix(".raw_verbose.json")
    _write_json(raw_path, raw)

    # Normalize to segments list expected downstream
    segs = _to_segments_verbose_json(raw)
    if not segs:
        print("[transcribe] No 'segments' in response; falling back to naive segmentation.")
        text = raw.get("text", "")
        segs = build_naive_segments(text, src_media)

    _write_json(out_json, segs)
    print(f"[transcribe] wrote {len(segs)} segments → {out_json}")

    # Also emit SRT next to JSON
    if make_srt and segs:
        srt_path = out_json.with_suffix(".srt")
        srt_text = _segments_to_srt(segs)
        srt_path.write_text(srt_text, encoding="utf-8")
        print(f"[transcribe] wrote SRT → {srt_path}")

    # Cleanup temp audio
    if extract_audio and media_for_api != src_media:
        try:
            Path(media_for_api).unlink(missing_ok=True)
            Path(media_for_api).parent.rmdir()
        except Exception:
            pass

    return segs

# ---------- cli ----------
if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python transcribe.py <AUDIO_OR_VIDEO_FILE> <OUTPUT_JSON>")
        sys.exit(1)
    src, out = sys.argv[1], Path(sys.argv[2])
    transcribe_audio(src, out)
