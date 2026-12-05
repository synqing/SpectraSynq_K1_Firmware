#!/opt/homebrew/bin/python3.14
"""Plot mode-18 dot radius over the clip for several scored legs (score_m18.py --json files).

    plot_legs.py out.png label=leg.json [label=leg.json ...]
"""
import json
import sys

import types
sys.modules.setdefault("plistlib", types.ModuleType("plistlib"))  # Homebrew 3.14 cannot load pyexpat; matplotlib only lists macOS fonts with it
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

out = sys.argv[1]
legs = [a.rsplit("=", 1) for a in sys.argv[2:]]
fig, axes = plt.subplots(len(legs), 1, figsize=(13, 2.6 * len(legs)), sharex=True)
if len(legs) == 1:
    axes = [axes]
for ax, (label, path) in zip(axes, legs):
    d = json.load(open(path))
    t = [p[0] for p in d["series"]]
    r = [p[1] if p[1] is not None else float("nan") for p in d["series"]]
    dark = [p[0] for p in d["series"] if p[1] is None]
    ax.axvspan(3, 26, color="#dfe7f3", lw=0)
    ax.axvspan(29, 44, color="#f6e3d6", lw=0)
    ax.plot(t, r, lw=0.8, color="#1f4e8c")
    if dark:
        ax.plot(dark, [-0.05] * len(dark), "|", color="#b00020", ms=6)
    ax.axhline(0.95, color="#444", lw=0.6, ls="--")
    b, dr = d["build"], d["drop"]
    ax.set_title(f"{label}   build-up: median {b['radius_median']}  full-extension {b['full_share']:.0%}  dark {b['dark_share']:.0%}"
                 f"   |   drop: median {dr['radius_median']}  full-extension {dr['full_share']:.0%}  dark {dr['dark_share']:.0%}",
                 fontsize=10, loc="left")
    ax.set_ylim(-0.1, 1.05)
    ax.set_ylabel("dot reach\n(0 centre, 1 end)")
axes[-1].set_xlabel("seconds into clip  (blue = build-up, orange = drop, red ticks = no dot painted, dashed = full extension)")
fig.tight_layout()
fig.savefig(out, dpi=110)
print(out)
