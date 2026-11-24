#!/usr/bin/env python3
"""One picture for the IM73D122 vs IM69D130 A/B: Night Drive spectra and the per-band rule numbers.

    python3 ab_picture.py      # writes ../ab-spectra.png and ../ab-numbers.json
"""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.signal import welch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ab_analyse as A  # noqa: E402

EV = Path(__file__).resolve().parent.parent
S = EV / "sessions"
C73, C69 = "#c2410c", "#1d4ed8"
BN = [b[0] for b in A.BANDS]


def psd(x):
    x = x - x.mean()
    f, p = welch(x, fs=A.SR, nperseg=4096, window="hann", detrend=False)
    return f, 10 * np.log10(p / A.FS ** 2)


def main():
    nums = {}
    fig, ax = plt.subplots(1, 3, figsize=(17, 5.6), gridspec_kw={"width_ratios": [1.5, 1, 1]})
    fig.patch.set_facecolor("white")
    floor_dbfs_hz = 10 * np.log10((1 / 12) / (A.SR / 2) / A.FS ** 2)
    for p, ls in (("p1", "-"), ("p2", "--")):
        for u, c, lab in (("im73d", C73, "IM73D122"), ("im69d", C69, "IM69D130")):
            m = A.read_wav(S / f"{p}-main" / u / "music-raw.wav")
            r = A.read_wav(S / f"{p}-main" / u / "room-raw.wav")
            f, pm = psd(m)
            ax[0].semilogx(f[1:], pm[1:], ls, color=c, lw=1.4, label=f"{lab} Night Drive, position {p[1]}")
            nums.setdefault(u, {})[p] = {"music_over_room_dB": A.music_over_room(m, r),
                                         "room_above_16bit_floor_dB": A.above_floor(r),
                                         "music_level": A.level(m), "room_level": A.level(r)}
            t = S / f"{p}-main" / u / "tone-raw.wav"
            nums[u][p]["tone"] = A.tone_level(A.read_wav(t))
    r3 = {u: A.above_floor(A.read_wav(S / "p3-room" / u / "room-raw.wav")) for u in ("im73d", "im69d")}
    for u in r3:
        nums[u]["p3_room_above_16bit_floor_dB"] = r3[u]
    for u in ("im73d", "im69d"):
        x = A.read_wav(S / "p2-loud" / u / "loud-raw.wav")
        nums[u]["loud_p2"] = A.level(x)
    ax[0].axhline(floor_dbfs_hz, color="#444", lw=1, ls=":")
    ax[0].text(1500, floor_dbfs_hz + 1.5, "16-bit rounding floor", fontsize=9, color="#444")
    ax[0].set_xlim(20, 6400)
    ax[0].set_xlabel("Frequency (Hz)")
    ax[0].set_ylabel("Level (dBFS per Hz)")
    ax[0].set_title("What each mic recorded: Night Drive 1:10-1:51, volume 50")
    ax[0].legend(fontsize=8.5, loc="upper right")
    ax[0].grid(alpha=0.25, which="both")

    x = np.arange(len(BN))
    w = 0.2
    for k, (u, c) in enumerate((("im73d", C73), ("im69d", C69))):
        for j, p in enumerate(("p1", "p2")):
            vals = [nums[u][p]["music_over_room_dB"][b] for b in BN]
            ax[1].bar(x + (2 * k + j - 1.5) * w, vals, w, color=c, alpha=1.0 if j == 0 else 0.55,
                      label=f"{'IM73D' if u == 'im73d' else 'IM69D'} pos {p[1]}")
    ax[1].set_xticks(x, ["20-100", "100-300", "300-1k", "1k-3k", "3k-6.4k"], fontsize=9)
    ax[1].set_ylabel("Music above room (dB)  - higher is better")
    ax[1].set_title("Music above the room, by band (Hz)")
    ax[1].legend(fontsize=8)
    ax[1].grid(alpha=0.25, axis="y")

    for k, (u, c) in enumerate((("im73d", C73), ("im69d", C69))):
        for j, p in enumerate(("p1", "p2", "p3")):
            src = nums[u][p]["room_above_16bit_floor_dB"] if p != "p3" else nums[u]["p3_room_above_16bit_floor_dB"]
            vals = [src[b] for b in BN]
            ax[2].bar(x + (3 * k + j - 2.5) * 0.13, vals, 0.13, color=c, alpha=[1.0, 0.65, 0.35][j],
                      label=f"{'IM73D' if u == 'im73d' else 'IM69D'} room {j + 1}")
    ax[2].axhline(6, color="#444", lw=1, ls=":")
    ax[2].text(3.3, 7, "rule: 6 dB", fontsize=8.5, color="#444")
    ax[2].set_xticks(x, ["20-100", "100-300", "300-1k", "1k-3k", "3k-6.4k"], fontsize=9)
    ax[2].set_ylabel("Room above 16-bit floor (dB)")
    ax[2].set_title("Quiet-room level above the converter floor")
    ax[2].legend(fontsize=7.5, ncol=2)
    ax[2].grid(alpha=0.25, axis="y")
    fig.suptitle("IM73D122 (second S31-Zero) vs IM69D130 (bench unit): same decoder, same playback, recorded together",
                 fontsize=12)
    fig.tight_layout()
    fig.savefig(EV / "ab-spectra.png", dpi=110)
    json.dump(nums, open(EV / "ab-numbers.json", "w"), indent=1, default=float)
    print("wrote", EV / "ab-spectra.png")


if __name__ == "__main__":
    main()
