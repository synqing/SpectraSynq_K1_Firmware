#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""Paired idle toggle: one trace, line_floor 0 (4-17 s), 70 (17-32 s), 0 (32-49 s) after arm at 4 s.
Per segment: share of frames where Waveform Tempo paints a dot (any upper-half pixel > 8)."""
import sys; sys.path.insert(0, '.')
from score_m18 import parse
head, frames, crc = parse("T/serial.log"); t0 = frames[0][1]
segs = {"k=0 (0-12.5 s)": (0.5, 12.5), "k=0.70 (13.5-27.5 s)": (13.5, 27.5), "k=0 again (28.5-44 s)": (28.5, 44)}
print(f"T crc_ok={crc == head['crc32']} frames={len(frames)}")
for name, (lo, hi) in segs.items():
    sel = [ed for _, ms, _, ed in frames if lo <= (ms - t0) / 1000 < hi]
    lit = sum(1 for ed in sel if max(ed[1][80:]) > 8)
    print(f"{name}: dot painted in {lit}/{len(sel)} frames ({lit/len(sel):.0%})")
