#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""AFE2-S7 comparison (5 Dec 2026): OLD and PROV (P1 baseline, p1.json) against FINAL (s7/fin), same three tracks,
same files, same board, secondary edge Waveform Tempo (18), primary edge as the Captain set it (Waveform, 8).
Medians over tracks per source level; M4 = spread of the median across the three levels (smaller = more level-invariant).

    compare_s7.py [--json out.json]"""
import json, sys
import numpy as np
from score_set import score_run

TRACKS = ["loreen", "stay", "rideit"]
GAINS = ["0", "10", "20"]
p1 = json.load(open("p1.json"))
fin = {}
for t in TRACKS:
    for g in GAINS:
        r = score_run(f"s7/fin/{t}_g{g}_FINAL")
        if r:
            fin[f"{t}_g{g}_FINAL"] = r
data = {**p1, **fin}
out = {}
print("variant level | bottom (Waveform Tempo): r contrast movement light inner-edge brk/ret | top (Waveform): r contrast light")
for v in ["OLD", "PROV", "FINAL"]:
    rows = {}
    for g in GAINS:
        ks = [f"{t}_g{g}_{v}" for t in TRACKS if f"{t}_g{g}_{v}" in data]
        if not ks:
            continue
        med = lambda e, m: float(np.median([data[k][e][m] for k in ks]))
        inn = lambda m: float(np.median([data[k][m] for k in ks if data[k][m] is not None]))
        row = dict(n=len(ks), r=med("secondary", "r"), con=med("secondary", "contrast"), mov=med("secondary", "movement"),
                   light=med("secondary", "mean_light"), brk=inn("m18_inner_breakdown_45_58"), ret=inn("m18_inner_return_61_75"),
                   pr=med("primary", "r"), pcon=med("primary", "contrast"), plight=med("primary", "mean_light"),
                   r_tracks=[round(data[k]["secondary"]["r"], 2) for k in ks])
        rows[g] = row
        print(f"{v:5s} -{g:2s} dB | r {row['r']:+.2f} {row['r_tracks']} con {row['con']:.2f} mov {row['mov']:.1f} light {row['light']:.1f} "
              f"in {row['brk']:.2f}/{row['ret']:.2f} | r {row['pr']:+.2f} con {row['pcon']:.2f} light {row['plight']:.1f}")
    if rows:
        sp = lambda m: max(r[m] for r in rows.values()) - min(r[m] for r in rows.values())
        print(f"{v:5s} M4 spread across levels: r {sp('r'):.2f}  contrast {sp('con'):.2f}  light {sp('light'):.1f}")
    out[v] = rows
if len(sys.argv) > 2 and sys.argv[1] == "--json":
    json.dump(out, open(sys.argv[2], "w"), indent=1)
