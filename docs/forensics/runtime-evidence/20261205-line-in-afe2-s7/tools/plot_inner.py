#!/opt/homebrew/bin/python3.14
"""Before/after picture: how far toward the middle Waveform Tempo's lit picture reaches, per frame,
plus a strip image of the secondary edge (upper half) over time, from dual rtrace dumps.

    plot_inner.py out.png "label=leg_dir" ...
"""
import sys

import types
sys.modules.setdefault("plistlib", types.ModuleType("plistlib"))  # Homebrew 3.14 cannot load pyexpat; matplotlib only lists macOS fonts with it
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

sys.path.insert(0, ".")
from score_m18 import parse  # noqa: E402

out = sys.argv[1]
legs = [a.rsplit("=", 1) for a in sys.argv[2:]]
fig, axes = plt.subplots(len(legs), 2, figsize=(16, 2.9 * len(legs)), gridspec_kw={"width_ratios": [3, 2]})
for row, (label, leg) in enumerate(legs):
    head, frames, crc = parse(f"{leg}/serial.log")
    t0 = frames[0][1]
    half = head["px"] // 2
    ts, inner, img = [], [], []
    for _, ms, _, edges in frames:
        e = np.array(edges[1][half:], dtype=float)
        m = e.max()
        ts.append((ms - t0) / 1000)
        inner.append(np.nan if m <= 8 else np.argmax(e > 0.15 * m) / half)
        img.append(e)
    inner = np.array(inner)
    ts = np.array(ts)
    ax = axes[row][0]
    ax.axvspan(3, 26, color="#dfe7f3", lw=0)
    ax.axvspan(29, 44, color="#f6e3d6", lw=0)
    ax.axvline(27.5, color="#b00020", lw=1)
    ax.fill_between(ts, inner, 1.0, color="#1f4e8c", alpha=0.35, lw=0)
    ax.plot(ts, inner, color="#1f4e8c", lw=0.7)
    b = np.nanmedian(inner[(ts >= 3) & (ts < 26)])
    d = np.nanmedian(inner[(ts >= 29) & (ts < 44)])
    ax.set_title(f"{label}:  reaches in to {b:.2f} build-up, {d:.2f} drop",
                 fontsize=10, loc="left")
    ax.set_ylim(0, 1.02)
    ax.set_xlim(0, 45)
    ax.set_ylabel("inner edge\n0 = middle")
    ax2 = axes[row][1]
    a = np.array(img).T
    a = a / max(a.max(), 1)
    ax2.imshow(a, aspect="auto", origin="lower", cmap="magma", extent=[ts[0], ts[-1], 0, 1])
    ax2.axvline(27.5, color="#4dd0e1", lw=1)
    ax2.set_title("LED picture (bottom = middle, top = strip end)", fontsize=9, loc="left")
    ax2.set_yticks([0, 0.5, 1])
axes[-1][0].set_xlabel("seconds into clip   (blue band = build-up, orange = drop, red line = drop lands)")
axes[-1][1].set_xlabel("seconds")
fig.tight_layout()
fig.savefig(out, dpi=105)
print(out)
