#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""Score mode-18 (Waveform Tempo) extension from a dual-edge render trace of the G02 board.

    score_m18.py <leg_dir> [--edge 1] [--json out.json]

Mode 18 draws its newest dot at 80 + peak_scaled * 80 in the upper half every frame, then
mirrors; the trail scrolls outward and fades. The brightest pixel of the upper half is taken
as the newest dot, so radius = (pos - 80) / 80 reads the published peak envelope.
A frame whose upper half has no pixel above 8/255 is a dark frame (no dot painted).
Clip windows (seconds after the first traced frame): build-up 3-26, drop 29-44.
The CRC of the dump is checked against its header; frames that fail parsing are skipped.
"""
import argparse
import json
import re
import statistics
import sys
import zlib

BUILD = (3.0, 26.0)
DROP = (29.0, 44.0)


def parse(log):
    head, frames = None, []
    for line in open(log, encoding="utf-8", errors="replace"):
        body = line.split("\t", 1)[-1].rstrip("\n")
        if head is None:
            m = re.search(r"\[RTRACE-BEGIN frames=(\d+) every=(\d+) px=(\d+) fmt=(\S+) bpp=(\d+) edges=(\d+) crc32=([0-9a-f]+)\]", body)
            if m:
                head = dict(frames=int(m[1]), every=int(m[2]), px=int(m[3]), crc32=m[7])
            continue
        if body.startswith("[RTRACE-END]"):
            break
        if body.startswith("F,"):
            cut = body.find("[", 2)
            if cut != -1:
                body = body[:cut]
            frames.append(body.split(","))
        elif body.startswith(",") and frames and len(frames[-1]) < 6:
            frames[-1] = (",".join(frames[-1]) + body).split(",")
    if head is None:
        sys.exit("no RTRACE-BEGIN header")
    px = head["px"]
    crc, out = 0, []
    for parts in frames:
        if len(parts) != 6 or any(len(p) != px * 12 for p in parts[4:6]):
            continue
        edges = []
        for hx in parts[4:6]:
            b = bytes.fromhex(hx)
            crc = zlib.crc32(b"".join(b[i + 2:i + 4] + b[i:i + 2] + b[i + 4:i + 6] for i in range(0, len(b), 6)), crc)
            edges.append([max(b[i], b[i + 2], b[i + 4]) for i in range(0, len(b), 6)])  # high byte = 8-bit level
        out.append((int(parts[1]), int(parts[2]), int(parts[3]), edges))
    return head, out, f"{crc & 0xffffffff:08x}"


def window_stats(rows, lo, hi):
    sel = [r for t, r in rows if lo <= t < hi]
    lit = [r for r in sel if r is not None]
    if not sel:
        return None
    full = sum(1 for r in lit if r >= 0.95)
    return dict(frames=len(sel), dark_share=round(1 - len(lit) / len(sel), 3),
                radius_median=round(statistics.median(lit), 3) if lit else None,
                radius_p10=round(sorted(lit)[len(lit) // 10], 3) if lit else None,
                full_share=round(full / len(sel), 3))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("leg")
    ap.add_argument("--edge", type=int, default=1)
    ap.add_argument("--json")
    a = ap.parse_args()
    head, frames, crc = parse(f"{a.leg}/serial.log")
    if not frames:
        sys.exit("no frames")
    t0 = frames[0][1]
    half = head["px"] // 2
    rows = []
    for idx, ms, mode, edges in frames:
        e = edges[a.edge][half:]
        peak = max(e)
        if peak <= 8:
            rows.append(((ms - t0) / 1000.0, None))
            continue
        pos = max(range(len(e)), key=lambda i: (e[i], -i))  # brightest; ties -> innermost
        rows.append(((ms - t0) / 1000.0, pos / float(half)))
    res = dict(leg=a.leg, crc_ok=(crc == head["crc32"]), crc=crc, header_crc=head["crc32"],
               frames=len(frames), header_frames=head["frames"], every=head["every"],
               span_s=round(rows[-1][0], 2), edge=a.edge,
               build=window_stats(rows, *BUILD), drop=window_stats(rows, *DROP),
               series=[(round(t, 3), None if r is None else round(r, 3)) for t, r in rows])
    if a.json:
        json.dump(res, open(a.json, "w"), indent=1)
    short = {k: v for k, v in res.items() if k != "series"}
    print(json.dumps(short, indent=1))


if __name__ == "__main__":
    main()
