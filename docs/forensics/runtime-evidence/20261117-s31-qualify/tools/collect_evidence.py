#!/usr/bin/env python3
"""Copy the small, citable parts of each bench capture from scratch into this evidence folder.

    python3 collect_evidence.py <scratch laneB folder> <evidence captures folder>

Kept per capture: the serial log with render-trace frame lines removed (they are megabytes of
hex), the session record without the per-frame camera index, every analysis JSON and every
picture. Not kept: the camera movie and the full trace dump. Their sizes and sha256 are written
to MANIFEST.json so a kept number can be tied to the raw file it came from while that file
still exists in scratch.
"""
import hashlib
import json
import os
import shutil
import sys

KEEP_EXT = (".png", ".jpg", ".json", ".txt", ".csv")
SKIP = {"session.json", "movie.mjpg", "serial.raw", "serial.log", "series.npy", "camstrip.csv", "peek.jpg"}


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    src, dst = sys.argv[1], sys.argv[2]
    manifest = {}
    for name in sorted(os.listdir(src)):
        s = os.path.join(src, name)
        if not os.path.isdir(s) or not os.path.exists(os.path.join(s, "session.json")):
            continue
        d = os.path.join(dst, name)
        os.makedirs(d, exist_ok=True)
        entry = {"raw_not_kept": {}}
        ses = json.load(open(os.path.join(s, "session.json")))
        frames = ses.pop("frames", [])
        ses["camera_frames"] = len(frames)
        if frames:
            ses["camera_first_last_s"] = [frames[0]["t"], frames[-1]["t"]]
        json.dump(ses, open(os.path.join(d, "session.json"), "w"), indent=1)
        log = os.path.join(s, "serial.log")
        if os.path.exists(log) and os.path.getsize(log):
            dropped = 0
            with open(log, errors="replace") as fin, open(os.path.join(d, "serial.log"), "w") as fout:
                for line in fin:
                    if "\tF," in line and len(line) > 400:
                        dropped += 1
                        continue
                    fout.write(line)
            entry["trace_frame_lines_removed"] = dropped
        for raw in ("movie.mjpg", "serial.raw", "serial.log"):
            p = os.path.join(s, raw)
            if os.path.exists(p) and os.path.getsize(p):
                entry["raw_not_kept"][raw] = {"bytes": os.path.getsize(p), "sha256": sha(p)}
        for f in sorted(os.listdir(s)):
            if f in SKIP or not f.lower().endswith(KEEP_EXT):
                continue
            p = os.path.join(s, f)
            if os.path.isfile(p) and os.path.getsize(p) < 3_000_000:
                shutil.copyfile(p, os.path.join(d, f))
        manifest[name] = entry
    json.dump(manifest, open(os.path.join(dst, "MANIFEST.json"), "w"), indent=1)
    print("collected", len(manifest), "captures into", dst)


if __name__ == "__main__":
    main()
