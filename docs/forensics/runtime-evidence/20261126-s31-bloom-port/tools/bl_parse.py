#!/opt/homebrew/bin/python3.14
"""Read one bl_cell.py session folder: the hop log, the render trace and the plan marks.

    bl_parse.py <cell folder>          # prints a one-cell summary as JSON
"""
import json
import os
import re
import sys
import zlib

import numpy as np

PX = 160


def hoplog(cell):
    """-> dict(rms=float array [counts], sil=bool array, hdr=dict, t_arm=host s of the ARMED reply)."""
    hdr, vals, t_arm, lines_bad = None, [], None, 0
    for line in open(os.path.join(cell, "serial.log"), errors="replace"):
        ts, _, txt = line.rstrip("\n").partition("\t")
        if txt.startswith("[HOPLOG] ARMED") and t_arm is None:
            t_arm = float(ts)
        elif txt.startswith("[HOPLOG-BEGIN"):
            hdr = dict(re.findall(r"(\w+)=([\w.:<|]+)", txt)); vals = []
        elif txt.startswith("H,") and hdr is not None:
            p = txt.split(",")
            h = p[2] if len(p) == 3 else ""
            if len(h) % 4 or not re.fullmatch(r"[0-9a-f]*", h):
                lines_bad += 1
                continue
            vals += [int(h[i:i + 4], 16) for i in range(0, len(h), 4)]
    if hdr is None:
        raise SystemExit(f"{cell}: no [HOPLOG-BEGIN]")
    v = np.array(vals, dtype=np.uint16)
    want = int(hdr["hops"])
    return {"rms": (v & 0x7FFF).astype(np.float64) / 4.0, "sil": (v & 0x8000) != 0, "hdr": hdr,
            "t_arm": t_arm, "complete": len(v) == want and lines_bad == 0, "want": want,
            "hop_s": int(hdr["chunk"]) / float(hdr["sr"]), "ref": float(hdr["ref"])}


def rtrace(cell):
    """-> dict(frames[n, edges, 160, 3] uint8, ms[n], mode[n], ok)."""
    begin, frames, ms, mode, damaged, t_arm = None, [], [], [], 0, None
    for line in open(os.path.join(cell, "serial.log"), errors="replace"):
        ts, _, txt = line.rstrip("\n").partition("\t")
        if txt.startswith("[RTRACE] ARMED") and t_arm is None:
            t_arm = float(ts)
        elif txt.startswith("[RTRACE-BEGIN"):
            begin = dict(re.findall(r"(\w+)=(\w+)", txt))
        elif txt.startswith("F,") and begin is not None:
            p = txt.split(",")
            edges = int(begin.get("edges", "1"))
            hexlen = PX * (12 if begin.get("bpp") == "16" else 6)
            if len(p) != 4 + edges or any(len(h) != hexlen for h in p[4:]) or not all(x.isdigit() for x in p[1:4]):
                damaged += 1
                continue
            try:
                frames.append([bytes.fromhex(h) for h in p[4:]])
            except ValueError:
                damaged += 1
                continue
            ms.append(int(p[2])); mode.append(int(p[3]))
    if begin is None:
        raise SystemExit(f"{cell}: no [RTRACE-BEGIN]")
    if begin.get("bpp") == "16":     # R16BE G16BE B16BE per pixel -> 0..255 float
        arr = np.array([[np.frombuffer(e, dtype=">u2").reshape(PX, 3) for e in f] for f in frames],
                       dtype=np.float32) / 257.0
    else:
        arr = np.array([[np.frombuffer(e, dtype=np.uint8).reshape(PX, 3) for e in f] for f in frames],
                       dtype=np.float32)
    return {"frames": arr, "ms": np.array(ms), "mode": np.array(mode), "begin": begin, "damaged": damaged,
            "t_arm": t_arm, "complete": len(frames) == int(begin["frames"]) and damaged == 0}


def marks(cell):
    out = {}
    for line in open(os.path.join(cell, "serial.log"), errors="replace"):
        ts, _, txt = line.rstrip("\n").partition("\t")
        m = re.match(r"#(PLAY|MARK|CMD) (.*)", txt)
        if m:
            out.setdefault(m.group(1), []).append((float(ts), m.group(2)))
    return out


def lines(cell, prefix):
    return [l.rstrip("\n").partition("\t")[2] for l in open(os.path.join(cell, "serial.log"), errors="replace")
            if l.partition("\t")[2].startswith(prefix)]


if __name__ == "__main__":
    c = sys.argv[1]
    h = hoplog(c)
    r = rtrace(c)
    f = r["frames"]
    peak = f.max(axis=(2, 3)) if len(f) else np.zeros((0, 2))
    out = {"cell": c, "build": lines(c, "BUILD:"), "hoplog_hdr": h["hdr"], "hops": int(len(h["rms"])),
           "hops_complete": h["complete"], "silence_share": float(h["sil"].mean()) if len(h["sil"]) else None,
           "rms_pct": {str(p): float(np.percentile(h["rms"], p)) for p in (5, 25, 50, 75, 90, 95, 99, 100)},
           "rtrace_begin": r["begin"], "frames": int(len(f)), "frames_complete": r["complete"],
           "frame_ms_span": [int(r["ms"][0]), int(r["ms"][-1])] if len(f) else None,
           "modes": sorted(set(r["mode"].tolist())),
           "edge_peak_max": peak.max(axis=0).tolist() if len(f) else None,
           "edge_black_share": (peak == 0).mean(axis=0).tolist() if len(f) else None,
           "hoplog_status": lines(c, "[HOPLOG]"), "rtrace_status": lines(c, "[RTRACE]")[:4],
           "bloomref": lines(c, "[BLOOMREF]"), "bloomfix": lines(c, "[BLOOMFIX]")}
    print(json.dumps(out, indent=1))
