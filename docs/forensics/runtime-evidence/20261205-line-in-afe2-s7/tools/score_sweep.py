#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""Per-mode windows of a sweep.sh session (bottom edge): mean light, lit-pixel fraction, frame-to-frame movement.
    score_sweep.py <run_dir> [...]"""
import re, sys
import numpy as np
from score_set import parse
for d in sys.argv[1:]:
    h, fr, ok = parse(d + "/serial.log")
    ms0 = fr[0][0]; t = np.array([28.0 + (f[0] - ms0) / 1000 for f in fr])
    W = []
    for l in open(d + "/serial.log", errors="replace"):
        m = re.match(r"\s*([\d.]+)\tSECONDARY_MODE: (\d+) \(([^)]+)\)", l)
        if m and float(m[1]) > 27: W.append((float(m[1]), int(m[2]), m[3]))
    cfg = [l.split("\t", 1)[1].strip()[:120] for l in open(d + "/serial.log", errors="replace") if "[FELINECFG]" in l][:1]
    print(d, "crc", ok, cfg)
    for i, (t0, mo, name) in enumerate(W):
        t1 = W[i + 1][0] if i + 1 < len(W) else 88.0
        E = [fr[k][2][1] for k in np.where((t >= t0 + 1) & (t < t1))[0]]
        light = np.mean([e.mean() for e in E]); lit = np.mean([(e.max(1) > 8).mean() for e in E])
        mov = np.mean([np.abs(E[k] - E[k - 1]).mean() for k in range(1, len(E))])
        print(f"  mode {mo:2d} {name:16s} light {light:6.2f} lit {lit:.2f} movement {mov:5.2f}")
