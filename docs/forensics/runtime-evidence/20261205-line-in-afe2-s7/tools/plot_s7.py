#!/opt/homebrew/bin/python3.14
"""AFE2-S7 picture: for each run, the LED strip over time (what the plate shows, from the render trace) above
the light-vs-music trace (3 s mean light of that edge, and the music's 3 s loudness above 110 Hz).

    plot_s7.py out.png --edge secondary|primary "label=run_dir" ...

Rows = runs (e.g. the same track at 0 / -10 / -20 dB, before and after). Strip: x = time 24-84 s of the
passage, y = the edge's 160 pixels, colour = the firmware's output (render trace, before FastLED's power
limit), brightened x4 for visibility (same factor on every row)."""
import argparse, sys, types
sys.modules.setdefault("plistlib", types.ModuleType("plistlib"))  # Homebrew 3.14 cannot load pyexpat
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from score_set import parse, loudness, score_run  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--edge", default="secondary")
    ap.add_argument("--title", default="")
    a = ap.parse_args()
    ei = 1 if a.edge == "secondary" else 0
    n = len(a.runs)
    fig, axes = plt.subplots(n * 2, 1, figsize=(16, 3.1 * n), gridspec_kw={"height_ratios": [2.2, 1] * n})
    fig.patch.set_facecolor("white")
    for i, spec in enumerate(a.runs):
        label, d = spec.split("=", 1)
        head, fr, ok = parse(f"{d}/serial.log")
        pb = dict(l.split("=", 1) for l in open(f"{d}/playback.txt").read().split())
        tl, Ld = loudness(pb["wav"])
        ms0 = fr[0][0]
        t = np.array([24.0 + (f[0] - ms0) / 1000.0 for f in fr])
        img = np.stack([f[2][ei] for f in fr], 1)  # px x frames x 3
        img = np.clip(img * 4.0 / 255.0, 0, 1)
        ax = axes[2 * i]
        ax.imshow(img, aspect="auto", extent=[t[0], t[-1], 0, img.shape[0]], origin="lower", interpolation="nearest")
        ax.set_facecolor("black")
        sc = score_run(d)
        m = sc[a.edge]
        ax.set_title(f"{label}   r={m['r']:+.2f}  contrast={m['contrast']:.2f}  movement={m['movement']:.1f}  "
                     f"mean light={m['mean_light']:.1f}", fontsize=12, loc="left")
        ax.set_yticks([0, 80, 160]); ax.set_ylabel("pixel", fontsize=10)
        ax.set_xticks([])
        ax2 = axes[2 * i + 1]
        light = np.array([f[2][ei].mean() for f in fr])
        k = max(1, int(round(3.0 / np.median(np.diff(t)))))
        l3 = np.convolve(light, np.ones(k) / k, mode="same")
        ax2.plot(t, l3, color="#d9480f", lw=2, label="light (3 s mean)")
        ax2.set_ylabel("light", color="#d9480f", fontsize=10)
        ax3 = ax2.twinx()
        L = np.interp(t, tl, Ld)
        ax3.plot(t, L, color="#1c7ed6", lw=1.5, label="music loudness")
        ax3.set_ylabel("music dB", color="#1c7ed6", fontsize=10)
        ax2.set_xlim(t[0], t[-1])
        if i == n - 1:
            ax2.set_xlabel("seconds into the passage", fontsize=11)
    if a.title:
        fig.suptitle(a.title, fontsize=15, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(a.out, dpi=110)
    print(a.out)


if __name__ == "__main__":
    main()
