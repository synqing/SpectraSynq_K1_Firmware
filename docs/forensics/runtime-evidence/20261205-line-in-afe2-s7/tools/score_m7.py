#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""Waveform Fast (mode 7), secondary edge: lit share, mean lit pixels, share of frames that changed."""
import sys; sys.path.insert(0, '.')
from score_m18 import parse
for leg in sys.argv[1:]:
    head, frames, crc = parse(f"{leg}/serial.log"); t0 = frames[0][1]
    out = [f"{leg} crc={crc == head['crc32']}"]
    for name, lo, hi in (("build", 3, 26), ("drop", 29, 44)):
        sel = [ed[1] for _, ms, _, ed in frames if lo <= (ms - t0) / 1000 < hi]
        lit = [sum(1 for v in e if v > 8) for e in sel]
        ch = sum(1 for a, b in zip(sel, sel[1:]) if a != b) / max(len(sel) - 1, 1)
        out.append(f"{name}: lit frames {sum(1 for n in lit if n)/len(sel):.0%}, mean lit px {sum(lit)/len(sel):.0f}, changing {ch:.0%}")
    print(" | ".join(out))
