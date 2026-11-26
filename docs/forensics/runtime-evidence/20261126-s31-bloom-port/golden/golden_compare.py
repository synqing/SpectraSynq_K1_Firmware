#!/usr/bin/env python3
"""Byte comparisons for the S31 Bloom Hybrid golden replay (26 Nov 2026). Standard library only.

    python3 golden_compare.py repeat [--a run1 --b run2]   # every capture file byte for byte; exit 1 on ANY difference
    python3 golden_compare.py pairs  [--run run1]          # Hybrid vs Bloom counts and their expectations; exit 1 if one fails
    python3 golden_compare.py all                          # both, then exit 1 if either failed

Capture file layout (golden_run.py): <case>.frames.bin = per captured frame, edge A's 160 pixels then edge B's,
6 bytes a pixel (G16BE R16BE B16BE). The bench tap stores each 8-bit leds_out level as 257 x level, so one
changed LED channel shows as one changed 16-bit channel value = 2 changed file bytes. Counts below are given
in both units, per edge, with their denominators.
"""
from __future__ import annotations

import argparse
import json
import sys
from array import array
from pathlib import Path

HERE = Path(__file__).resolve().parent
PX, BPP = 160, 6
EDGE_BYTES = PX * BPP
FRAME_BYTES = 2 * EDGE_BYTES


def byte_diff(a: bytes, b: bytes) -> int:
    n = sum(1 for x, y in zip(a, b) if x != y)
    return n + abs(len(a) - len(b))


def repeat(a_dir: Path, b_dir: Path) -> dict:
    files = sorted({p.name for p in (a_dir / "captures").iterdir()} | {p.name for p in (b_dir / "captures").iterdir()})
    rows, ok = [], True
    for name in files:
        pa, pb = a_dir / "captures" / name, b_dir / "captures" / name
        if not (pa.is_file() and pb.is_file()):
            rows.append({"file": name, "status": "FAIL", "detail": "missing in one run"})
            ok = False
            continue
        da, db = pa.read_bytes(), pb.read_bytes()
        n = byte_diff(da, db)
        first = next((i for i, (x, y) in enumerate(zip(da, db)) if x != y), None)
        rows.append({"file": name, "bytes_a": len(da), "bytes_b": len(db), "differing_bytes": n,
                     "first_differing_byte": first, "status": "PASS" if n == 0 else "FAIL"})
        ok = ok and n == 0
    return {"kind": "repeat", "a": str(a_dir.name), "b": str(b_dir.name), "files": len(files),
            "status": "PASS" if ok and files else "FAIL", "rows": rows}


def edge_counts(fa: bytes, fb: bytes) -> dict:
    if len(fa) != len(fb) or len(fa) % FRAME_BYTES:
        raise SystemExit("frame files of different or invalid length")
    frames = len(fa) // FRAME_BYTES
    out = {}
    for e, name in ((0, "A"), (1, "B")):
        ea = b"".join(fa[f * FRAME_BYTES + e * EDGE_BYTES:f * FRAME_BYTES + (e + 1) * EDGE_BYTES] for f in range(frames))
        eb = b"".join(fb[f * FRAME_BYTES + e * EDGE_BYTES:f * FRAME_BYTES + (e + 1) * EDGE_BYTES] for f in range(frames))
        va, vb = array("H", ea), array("H", eb)
        chans = sum(1 for x, y in zip(va, vb) if x != y)
        fr = sum(1 for f in range(frames)
                 if ea[f * EDGE_BYTES:(f + 1) * EDGE_BYTES] != eb[f * EDGE_BYTES:(f + 1) * EDGE_BYTES])
        out[name] = {"differing_bytes": byte_diff(ea, eb), "bytes": len(ea),
                     "differing_channel_values": chans, "channel_values": len(va),
                     "share_channel_values": round(chans / len(va), 6),
                     "frames_differing": fr, "frames": frames}
    return out


# (id, case a, case b, expectation on edge A, expectation on edge B, why)
PAIRS = [
    ("hyb3-vs-bloom-p0", "hyb3-p0", "bloom-p0", "nonzero", "zero",
     "Hybrid motion (fix 3) runs on edge A; edge B (secondary, mode 18) untouched"),
    ("hyb3-vs-bloom-p3", "hyb3-p3", "bloom-p3", "nonzero", "zero",
     "Hybrid motion (fix 3) runs on edge A at Prism 3; edge B untouched"),
    ("hyb0-vs-bloom-p0", "hyb0-p0", "bloom-p0", "zero", "zero",
     "bloom_fix 0 = Bloom's motion through the Hybrid code: same FE motion path, byte for byte"),
    ("hyb0-vs-bloom-p3", "hyb0-p3", "bloom-p3", "zero", "zero",
     "bloom_fix 0 equals Bloom at Prism 3 too"),
    ("hyb3-vs-hyb2-p3", "hyb3-p3", "hyb2-p3", "nonzero", "zero",
     "C2 (bit 1) changes bytes at Prism 3"),
    ("hyb3-vs-hyb2-p0", "hyb3-p0", "hyb2-p0", "zero", "zero",
     "C2 is a no-op without Prism"),
]


def pairs(run_dir: Path) -> dict:
    rows, ok = [], True
    for pid, a, b, want_a, want_b, why in PAIRS:
        fa = (run_dir / "captures" / f"{a}.frames.bin").read_bytes()
        fb = (run_dir / "captures" / f"{b}.frames.bin").read_bytes()
        c = edge_counts(fa, fb)
        checks = {}
        for edge, want in (("A", want_a), ("B", want_b)):
            n = c[edge]["differing_bytes"]
            checks[edge] = (n == 0) if want == "zero" else (n > 0)
        status = "PASS" if all(checks.values()) else "FAIL"
        ok = ok and status == "PASS"
        rows.append({"id": pid, "a": a, "b": b, "expect": {"A": want_a, "B": want_b}, "why": why,
                     "status": status, "edges": c})
    return {"kind": "pairs", "run": run_dir.name, "status": "PASS" if ok else "FAIL", "rows": rows}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("what", choices=("repeat", "pairs", "all"))
    ap.add_argument("--a", default="run1")
    ap.add_argument("--b", default="run2")
    ap.add_argument("--run", default="run1")
    args = ap.parse_args()
    status = 0
    if args.what in ("repeat", "all"):
        r = repeat(HERE / args.a, HERE / args.b)
        (HERE / f"compare-{args.a}-vs-{args.b}.json").write_text(json.dumps(r, indent=2) + "\n")
        for row in r["rows"]:
            print(f"{row['status']} {row['file']} differing_bytes={row.get('differing_bytes', 'n/a')}")
        print(f"REPEAT {r['status']} ({r['files']} files)")
        status |= r["status"] != "PASS"
    if args.what in ("pairs", "all"):
        p = pairs(HERE / args.run)
        (HERE / f"compare-pairs-{args.run}.json").write_text(json.dumps(p, indent=2) + "\n")
        for row in p["rows"]:
            ea, eb = row["edges"]["A"], row["edges"]["B"]
            print(f"{row['status']} {row['id']}: A {ea['differing_channel_values']}/{ea['channel_values']} channel values "
                  f"({ea['differing_bytes']} bytes, {ea['frames_differing']}/{ea['frames']} frames); "
                  f"B {eb['differing_channel_values']}/{eb['channel_values']}")
        print(f"PAIRS {p['status']}")
        status |= p["status"] != "PASS"
    return 1 if status else 0


if __name__ == "__main__":
    raise SystemExit(main())
