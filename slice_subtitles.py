#!/usr/bin/env python3
import re, json
from pathlib import Path

SRT_TS = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})")

def ts_to_sec(ts: str) -> float:
    h,m,s,ms = map(int, SRT_TS.match(ts).groups())
    return h*3600 + m*60 + s + ms/1000.0

def sec_to_ts(x: float) -> str:
    if x < 0: x = 0.0
    ms = int(round((x - int(x)) * 1000))
    tot = int(x)
    s = tot % 60
    m = (tot // 60) % 60
    h = tot // 3600
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def parse_srt(text: str):
    blocks = []
    cur = {"idx":None,"start":None,"end":None,"lines":[]}
    stage = 0
    for line in text.splitlines():
        line = line.rstrip("\n")
        if stage == 0:
            if line.strip().isdigit():
                cur = {"idx":int(line.strip()),"start":None,"end":None,"lines":[]}
                stage = 1
        elif stage == 1:
            if "-->" in line:
                a,b = [t.strip() for t in line.split("-->")]
                cur["start"] = ts_to_sec(a); cur["end"] = ts_to_sec(b)
                stage = 2
        elif stage == 2:
            if line.strip() == "":
                if cur["start"] is not None:
                    blocks.append(cur)
                stage = 0
            else:
                cur["lines"].append(line)
    # last block
    if stage == 2 and cur["start"] is not None:
        blocks.append(cur)
    return blocks

def write_srt(blocks, path: Path):
    out = []
    for i,b in enumerate(blocks,1):
        if not b["lines"]: continue
        out.append(str(i))
        out.append(f"{b['start']} --> {b['end']}")
        out.extend(b["lines"])
        out.append("")  # blank line
    path.write_text("\n".join(out), encoding="utf-8")

def slice_for_clip(all_blocks, start: float, end: float):
    out = []
    for b in all_blocks:
        # keep if overlaps clip window
        if b["end"] >= start and b["start"] <= end:
            ns = max(0.0, b["start"] - start)
            ne = max(0.0, b["end"]   - start)
            out.append({
                "start": sec_to_ts(ns),
                "end":   sec_to_ts(ne),
                "lines": b["lines"]
            })
    return out

def main(
    highlights_path="Transcriptions/highlights.json",
    master_srt="Transcriptions/output.srt",
    out_dir="Transcriptions"
):
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    highlights = json.loads(Path(highlights_path).read_text(encoding="utf-8"))
    srt_text = Path(master_srt).read_text(encoding="utf-8")
    blocks = parse_srt(srt_text)

    for i, h in enumerate(highlights, 1):
        start, end = float(h["start"]), float(h["end"])
        sliced = slice_for_clip(blocks, start, end)
        path = out_dir / f"clip_{i:02}.srt"
        write_srt(sliced, path)
        print(f"✅ wrote {path} ({len(sliced)} cues)")

if __name__ == "__main__":
    main()
