#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""Mode 27 (Tempo Comet Anticipate) from a dual rtrace dump, secondary edge, upper half.
lit = any pixel > 8/255; outer reach = outermost pixel above 15 % of the frame maximum (0 centre,
1 strip end). Windows: build-up 3-26 s, drop 29-44 s."""
import sys, statistics
sys.path.insert(0, '.')
from score_m18 import parse
leg = sys.argv[1]
head, frames, crc = parse(f"{leg}/serial.log")
t0 = frames[0][1]; half = head["px"] // 2
rows = []
for idx, ms, mode, edges in frames:
    e = edges[1][half:]; m = max(e); t = (ms - t0) / 1000
    if m <= 8: rows.append((t, None)); continue
    thr = 0.15 * m
    rows.append((t, max(i for i in range(half) if e[i] > thr) / half))
out = [f"{leg} crc_ok={crc == head['crc32']} frames={len(frames)}"]
for name, lo, hi in (("build", 3, 26), ("drop", 29, 44)):
    sel = [r for t, r in rows if lo <= t < hi]; lit = [r for r in sel if r is not None]
    out.append(f"{name}: lit {len(lit)/len(sel):.0%}  outer reach median {statistics.median(lit) if lit else 0:.2f}  p90 {sorted(lit)[int(len(lit)*0.9)] if lit else 0:.2f}  >=0.85 {sum(1 for r in lit if r>=0.85)/len(sel):.0%}")
print("  |  ".join(out))
