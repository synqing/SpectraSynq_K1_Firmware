#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""Innermost lit reach of the mode-18 picture (upper half), from a dual rtrace dump.
inner = index of the innermost pixel above 15 % of that frame's brightest pixel, as a fraction
of the half (0 = centre, 1 = strip end). Also the newest-dot radius (brightest pixel).
Prints 1 s bins over the whole clip plus window medians."""
import sys, statistics
sys.path.insert(0, '.')
from score_m18 import parse
leg = sys.argv[1]
head, frames, crc = parse(f"{leg}/serial.log")
t0 = frames[0][1]; half = head["px"] // 2
rows = []
for idx, ms, mode, edges in frames:
    e = edges[1][half:]; m = max(e)
    if m <= 8: rows.append(((ms - t0) / 1000, None, None)); continue
    thr = 0.15 * m
    inner = next(i for i in range(half) if e[i] > thr) / half
    dot = max(range(half), key=lambda i: (e[i], -i)) / half
    rows.append(((ms - t0) / 1000, inner, dot))
def med(lo, hi, k):
    v = [r[k] for r in rows if lo <= r[0] < hi and r[k] is not None]
    return (statistics.median(v), sorted(v)[len(v)//10]) if v else (None, None)
print(f"{leg} crc_ok={crc == head['crc32']}")
print("sec  inner_med inner_p10  dot_med")
for s in range(0, 45):
    im, ip = med(s, s + 1, 1); dm, _ = med(s, s + 1, 2)
    if im is None: print(f"{s:3d}  dark"); continue
    print(f"{s:3d}  {im:8.2f} {ip:8.2f}  {dm:7.2f}")
for name, lo, hi in [("build 3-26", 3, 26), ("drop 29-44", 29, 44)]:
    im, ip = med(lo, hi, 1); print(f"{name}: inner median {im:.2f} p10 {ip:.2f}")
