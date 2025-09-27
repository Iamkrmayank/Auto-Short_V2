# score_highlights.py
# Usage:
#   python score_highlights.py <VIDEO_PATH> <TRANSCRIPT_JSON> [OUTPUT_JSON]
# Produces a highlights JSON with top-scoring 20–40s windows.

import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import List, Dict, Tuple

# -------- Settings --------
MIN_LEN = float(os.getenv("HIGHLIGHT_MIN_LEN", 20))
MAX_LEN = float(os.getenv("HIGHLIGHT_MAX_LEN", 40))
STEP    = float(os.getenv("HIGHLIGHT_STEP", 5))
TOP_N   = int(os.getenv("HIGHLIGHT_TOP_N", 4))
SCENE_THRESHOLD = float(os.getenv("SCENE_THRESHOLD", 0.3))  # set <=0 to disable

# --- Teacher/Education focused keywords (with weights) ---
# Heavier weights = stronger highlight signal.
TEACHER_KEYWORDS_WEIGHTS: List[Tuple[str, float]] = [
    # strong callouts
    ("important",        1.00), ("very important", 1.00), ("remember",       0.95),
    ("must know",        0.95), ("note this",      0.90), ("common mistake", 0.90),
    ("avoid this",       0.90), ("warning",        0.85), ("tip",            0.85),
    ("trick",            0.85), ("shortcut",       0.85), ("hack",           0.80),
    ("strategy",         0.80), ("in summary",     0.80), ("recap",          0.80),
    ("key point",        0.80), ("takeaway",       0.80), ("do not",         0.75),
    ("don’t do",         0.75), ("final advice",   0.75),

    # exam / syllabus / scoring
    ("exam",             0.95), ("board exam",     0.95), ("marks",          0.90),
    ("scoring",          0.85), ("syllabus",       0.80), ("homework",       0.75),
    ("assignment",       0.75), ("question",       0.85), ("answer",         0.80),
    ("previous year question", 0.95), ("pyq",      0.95),
    ("cbse",             0.85), ("icse",           0.85), ("upsc",           0.85),
    ("ssc",              0.80), ("jee",            0.85), ("neet",           0.85),

    # teaching actions / structure
    ("definition",       0.90), ("formula",        0.95), ("theorem",        0.90),
    ("proof",            0.85), ("example",        0.90), ("worked example", 0.95),
    ("exercise",         0.80), ("practice",       0.80), ("solution",       0.85),
    ("step by step",     0.95), ("steps",          0.80), ("method",         0.80),
    ("procedure",        0.80), ("concept",        0.80), ("explain",        0.75),
    ("explanation",      0.75), ("overview",       0.70), ("summary",        0.80),

    # subjects / topics (broad cues)
    ("math", 0.70), ("algebra", 0.75), ("geometry", 0.75), ("calculus", 0.80),
    ("trigonometry", 0.80), ("physics", 0.75), ("chemistry", 0.75), ("biology", 0.75),
    ("english", 0.70), ("hindi", 0.70), ("grammar", 0.75), ("essay", 0.70),
    ("comprehension", 0.70), ("reasoning", 0.75),

    # generic how/why/compare
    ("how to", 0.80), ("why", 0.65), ("how", 0.65), ("compare", 0.60), ("difference between", 0.75),
]

# Fallback generic list kept for compatibility (low weight if used)
GENERIC_KEYWORDS = [
    "secret", "tip", "mistake", "hack", "lesson", "why", "how",
    "help", "trick", "warning", "best", "worst", "avoid", "finally"
]

# Allow overrides:
# 1) HIGHLIGHT_KEYWORDS="comma,separated,phrases"
# 2) HIGHLIGHT_KEYWORDS_FILE=path/to/file (one per line)
def _load_overrides() -> List[Tuple[str, float]]:
    pairs = TEACHER_KEYWORDS_WEIGHTS.copy()
    # Add generic at lower weight
    for k in GENERIC_KEYWORDS:
        pairs.append((k, 0.55))

    if os.getenv("HIGHLIGHT_KEYWORDS"):
        for k in os.getenv("HIGHLIGHT_KEYWORDS").split(","):
            k = k.strip()
            if k:
                pairs.append((k, 0.80))

    if os.getenv("HIGHLIGHT_KEYWORDS_FILE") and Path(os.getenv("HIGHLIGHT_KEYWORDS_FILE")).exists():
        for line in Path(os.getenv("HIGHLIGHT_KEYWORDS_FILE")).read_text(encoding="utf-8").splitlines():
            kw = line.strip()
            if kw and not kw.startswith("#"):
                pairs.append((kw, 0.80))
    # dedupe, keep max weight
    dedup = {}
    for k, w in pairs:
        k2 = k.lower()
        dedup[k2] = max(w, dedup.get(k2, 0.0))
    return sorted(dedup.items(), key=lambda x: -x[1])

KEYWORD_WEIGHTS = _load_overrides()

# --------------------------

def _run(cmd: List[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

def mean_loudness_db(video: str, start: float, end: float) -> float:
    """Return mean_volume (dB) for the slice using ffmpeg volumedetect. If ffmpeg fails, return -60 dB."""
    try:
        p = _run([
            "ffmpeg","-hide_banner","-loglevel","error",
            "-ss", str(max(0, start)), "-to", str(end),
            "-i", video, "-vn",
            "-filter:a","volumedetect",
            "-f","null","-"
        ])
        if p.returncode != 0:
            return -60.0
        m = re.search(r"mean_volume:\s*([-\d\.]+) dB", p.stderr)
        return float(m.group(1)) if m else -60.0
    except Exception:
        return -60.0

def scene_change_times(video: str, thr: float) -> List[float]:
    if thr <= 0:
        return []
    p = _run([
        "ffmpeg","-hide_banner","-loglevel","error",
        "-i", video,
        "-vf", f"select='gt(scene,{thr})',showinfo",
        "-an","-f","null","-"
    ])
    times = []
    for line in p.stderr.splitlines():
        if "showinfo" in line and "pts_time:" in line:
            try:
                t = float(line.split("pts_time:")[1].split()[0])
                times.append(t)
            except Exception:
                pass
    return times

# --- keyword scoring ---
_WORD = r"[A-Za-z0-9]+"
def _count_kw(text: str, kw: str) -> int:
    # word-boundary-ish matching; allow phrases
    pattern = r"\b" + re.escape(kw) + r"\b"
    return len(re.findall(pattern, text, flags=re.IGNORECASE))

def keyword_score(text: str) -> float:
    t = text.lower()
    if not t:
        return 0.0
    score = 0.0
    for kw, w in KEYWORD_WEIGHTS:
        hits = _count_kw(t, kw)
        if hits:
            score += min(3, hits) * w  # cap per keyword to avoid runaway
    # squash to [0,1] with a simple logistic
    # tuned so multiple strong keywords push close to 1
    return 1.0 / (1.0 + math.exp(- (score - 1.2)))

def merge_segments(segments: List[Dict], max_gap: float = 1.0) -> List[Dict]:
    merged = []
    cur = None
    for s in segments:
        if not cur:
            cur = {"start": float(s["start"]), "end": float(s["end"]), "text": s.get("text","")}
        else:
            if float(s["start"]) - cur["end"] <= max_gap:
                cur["end"] = float(s["end"])
                cur["text"] += " " + s.get("text","")
            else:
                merged.append(cur)
                cur = {"start": float(s["start"]), "end": float(s["end"]), "text": s.get("text","")}
    if cur:
        merged.append(cur)
    return merged

def clip_candidates(blocks: List[Dict], min_len=MIN_LEN, max_len=MAX_LEN, step=STEP):
    cands = []
    for b in blocks:
        base_s = max(0.0, float(b["start"]) - 3.0)
        base_e = float(b["end"]) + 3.0
        t = base_s
        while t + min_len <= base_e:
            w_end = min(t + max_len, base_e)
            cands.append((t, w_end, b["text"]))
            t += step
    return cands

def deoverlap_top(scored: List[Dict], top_n: int) -> List[Dict]:
    chosen = []
    def overlaps(a,b):
        return not (a["end"] <= b["start"] or b["end"] <= a["start"])
    for c in scored:
        if all(not overlaps(c, x) for x in chosen):
            chosen.append(c)
        if len(chosen) == top_n:
            break
    return chosen

def main():
    if len(sys.argv) < 3:
        print("Usage: python score_highlights.py <VIDEO_PATH> <TRANSCRIPT_JSON> [OUTPUT_JSON]")
        sys.exit(1)

    video = sys.argv[1]
    transcript_path = Path(sys.argv[2])
    out_path = Path(sys.argv[3]) if len(sys.argv) > 3 else Path("highlights.json")

    segments = json.loads(transcript_path.read_text(encoding="utf-8"))
    if isinstance(segments, dict) and "segments" in segments:
        segments = segments["segments"]

    blocks = merge_segments(segments)
    cands = clip_candidates(blocks)

    scenes = scene_change_times(video, SCENE_THRESHOLD)

    def scene_bonus(s, e):
        for t in scenes:
            if abs(t - s) < 1.0 or abs(t - e) < 1.0:
                return 0.15
        return 0.0

    scored = []
    for (s, e, txt) in cands:
        k = keyword_score(txt)                    # 0..1
        loud = mean_loudness_db(video, s, e)      # -60 .. 0 dB
        loud_norm = max(0.0, min(1.0, (loud + 60) / 60))
        scb = scene_bonus(s, e)
        score = 0.62 * k + 0.28 * loud_norm + scb
        scored.append({
            "start": round(s, 3),
            "end": round(e, 3),
            "text": txt.strip(),
            "score": round(score, 4)
        })

    scored.sort(key=lambda x: x["score"], reverse=True)
    chosen = deoverlap_top(scored, TOP_N)

    out_path.write_text(json.dumps(chosen, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[score_highlights] wrote {out_path} with {len(chosen)} clips")

if __name__ == "__main__":
    main()
