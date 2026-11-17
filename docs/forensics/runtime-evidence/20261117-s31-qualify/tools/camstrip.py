#!/usr/bin/env python3
"""Turn one sess.py camera capture into a strip-over-time picture and a freeze table.

    python3 camstrip.py <session folder> [--out <folder>] [--upper x0,y0,x1,y1] [--lower x0,y0,x1,y1]

For each live-view frame it takes the band of pixels along the upper LED edge and the band
along the lower LED edge of the S31 unit, averages each band top to bottom, and stacks the
resulting lines down the page: left to right is position along the edge, top to bottom is
time. A held (frozen) picture shows as vertical stripes that do not change; a dark edge is
black; a travelling picture shows as slanted stripes.

Lower-edge states, per frame (thresholds are printed with the result):
  dark        no camera column in the lower band is brighter than the lit level. The upper
              edge always spills some light into this band, so "lit" is judged on the
              brightest column, where the lower strip's own light far exceeds the spill.
  lit, still  lit now and 0.2 s ago, and the bright columns changed by less than the still
              ratio (sum of absolute change over sum of brightness, bright columns only).
  lit, moving lit, and changed by more than that.
A "held" run is a stretch of lit-and-still frames of --min-hold seconds or more.

Camera limits: 8-bit JPEG live view, about 25 frames a second, 3.75 camera pixels per LED.
It cannot see changes smaller than its own noise (reported as the still ratio measured on
the steadiest lit stretch) and it cannot see anything faster than its frame rate.
"""
import argparse
import io
import json
import os
import re

import numpy as np
from PIL import Image

UPPER = (190, 116, 790, 150)
LOWER = (190, 196, 790, 230)


def box(txt, default):
    return tuple(int(v) for v in txt.split(",")) if txt else default


def runs_of(mask, t, min_len):
    out, i = [], 0
    while i < len(t):
        if mask[i]:
            j = i
            while j + 1 < len(t) and mask[j + 1]:
                j += 1
            if t[j] - t[i] >= min_len:
                out.append((i, j))
            i = j + 1
        else:
            i += 1
    return out


def ap_series(path):
    rows = []
    for line in open(path, errors="replace"):
        ts, _, txt = line.partition("\t")
        if not txt.startswith("[AP]"):
            continue
        g = lambda k: float(m.group(1)) if (m := re.search(k + r"=([-0-9.]+)", txt)) else float("nan")
        rows.append((float(ts), g("peak_scaled"), g("silence"), g("max_raw"), g("rms_raw"), g("conf")))
    return np.array(rows) if rows else np.zeros((0, 6))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("session")
    ap.add_argument("--out")
    ap.add_argument("--upper")
    ap.add_argument("--lower")
    ap.add_argument("--lag", type=float, default=0.2, help="seconds between compared frames")
    ap.add_argument("--min-hold", type=float, default=1.0)
    ap.add_argument("--lit-level", type=float, default=140.0, help="brightest lower-band column that counts as lit (0-255)")
    ap.add_argument("--still-ratio", type=float, default=0.10)
    a = ap.parse_args()
    out = a.out or a.session
    os.makedirs(out, exist_ok=True)
    up, lo = box(a.upper, UPPER), box(a.lower, LOWER)
    sess = json.load(open(os.path.join(a.session, "session.json")))
    frames = sess["frames"]
    data = open(os.path.join(a.session, "movie.mjpg"), "rb").read()

    t, prof_u, prof_l = [], [], []
    for f in frames:
        im = np.asarray(Image.open(io.BytesIO(data[f["off"]:f["off"] + f["len"]])).convert("RGB"), dtype=np.float32)
        prof_u.append(im[up[1]:up[3], up[0]:up[2]].mean(axis=0))
        prof_l.append(im[lo[1]:lo[3], lo[0]:lo[2]].mean(axis=0))
        t.append(f["t"])
    t = np.array(t)
    prof_u, prof_l = np.array(prof_u), np.array(prof_l)          # frames x columns x 3
    fps = (len(t) - 1) / (t[-1] - t[0])
    lag = max(1, int(round(a.lag * fps)))

    col_l = prof_l.max(axis=2)                                    # frames x columns
    peak_l = col_l.max(axis=1)
    mean_u, mean_l = prof_u.mean(axis=(1, 2)), prof_l.mean(axis=(1, 2))
    lit = peak_l > a.lit_level
    bright = col_l > (a.lit_level * 0.6)
    width = bright.sum(axis=1)
    ratio = np.full(len(t), np.nan, dtype=np.float32)
    for i in range(lag, len(t)):
        m = bright[i] | bright[i - lag]
        if m.any():
            ratio[i] = np.abs(col_l[i, m] - col_l[i - lag, m]).sum() / np.maximum(col_l[i, m], col_l[i - lag, m]).sum()
    lit_pair = lit.copy()
    lit_pair[lag:] &= lit[:-lag]
    lit_pair[:lag] = False
    still = lit_pair & (ratio < a.still_ratio)
    moving = lit_pair & ~still
    ch_u = np.zeros(len(t), dtype=np.float32)
    ch_u[lag:] = np.abs(prof_u[lag:] - prof_u[:-lag]).mean(axis=(1, 2))

    aps = ap_series(os.path.join(a.session, "serial.log"))

    def ap_at(t0, t1):
        if not len(aps):
            return {}
        w = aps[(aps[:, 0] >= t0 - 1.0) & (aps[:, 0] <= t1 + 0.2)]
        if not len(w):
            return {}
        return {"ap_lines": int(len(w)), "silence_values": sorted(set(int(v) for v in w[:, 2])),
                "peak_scaled_min": round(float(w[:, 1].min()), 3), "peak_scaled_max": round(float(w[:, 1].max()), 3),
                "max_raw_max": int(w[:, 3].max()), "conf_max": round(float(w[:, 5].max()), 2)}

    held = []
    for i, j in runs_of(still, t, a.min_hold):
        r = {"start": round(float(t[i]), 2), "end": round(float(t[j]), 2), "seconds": round(float(t[j] - t[i]), 2),
             "bright_columns_mean": round(float(width[i:j + 1].mean()), 1),
             "change_ratio_mean": round(float(np.nanmean(ratio[i:j + 1])), 3),
             "upper_edge_change_mean": round(float(ch_u[i:j + 1].mean()), 2)}
        r.update(ap_at(t[i], t[j]))
        held.append(r)

    np.savetxt(os.path.join(out, "camstrip.csv"),
               np.column_stack([t, mean_u, mean_l, peak_l, width, np.nan_to_num(ratio, nan=-1), lit, still, moving]),
               delimiter=",", fmt="%.3f",
               header="t,mean_upper,mean_lower,peak_lower,bright_columns,change_ratio,lower_lit,lower_still,lower_moving", comments="")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ev = [e for e in sess["events"] if "play" in e or "mark" in e]
    gain = 255.0 / max(1.0, float(np.percentile(np.concatenate([prof_u, prof_l]), 99.8)))
    fig, ax = plt.subplots(1, 5, figsize=(17, 11), gridspec_kw={"width_ratios": [3, 3, 1.1, 1.1, 1.1]}, sharey=True)
    ext = [0, prof_u.shape[1], t[-1], t[0]]
    for k, (p, name) in enumerate([(prof_u, "Upper edge (primary)"), (prof_l, "Lower edge (secondary, mode 18)")]):
        ax[k].imshow(np.clip(p * gain, 0, 255).astype(np.uint8), aspect="auto", extent=ext, interpolation="nearest")
        ax[k].set_title(name)
        ax[k].set_xlabel("position along the edge (camera pixels)")
    ax[0].set_ylabel("seconds since the port was opened")
    ax[2].plot(peak_l, t, color="tab:blue")
    ax[2].axvline(a.lit_level, color="grey", ls=":")
    ax[2].set_title("lower edge:\nbrightest column")
    st = np.where(still, 1.0, np.where(moving, 2.0, 0.0))
    ax[3].fill_betweenx(t, 0, (st == 1).astype(float), color="red", step="mid", label="lit, still")
    ax[3].fill_betweenx(t, 0, (st == 2).astype(float), color="tab:green", step="mid", label="lit, moving")
    ax[3].set_xlim(0, 1.05)
    ax[3].set_xticks([])
    ax[3].set_title("lower edge state")
    ax[3].legend(loc="lower right", fontsize=7)
    if len(aps):
        ax[4].step(aps[:, 2], aps[:, 0], color="black", where="post", label="silence flag")
        ax[4].plot(np.clip(aps[:, 1], 0, 1.2), aps[:, 0], color="tab:orange", label="peak_scaled")
        ax[4].axvline(0.02, color="tab:orange", ls=":", lw=0.8)
        ax[4].set_title("serial [AP] lines")
        ax[4].legend(loc="lower right", fontsize=7)
    for e in ev:
        for x in ax:
            x.axhline(e["t"], color="white" if x in (ax[0], ax[1]) else "red", lw=0.6, ls="--" if "play" in e else ":")
        ax[1].text(prof_u.shape[1] * 0.99, e["t"], e.get("play", e.get("mark", ""))[:34], color="white", fontsize=7, ha="right", va="bottom")
    fig.suptitle(f"{os.path.basename(os.path.abspath(a.session))}: camera view of both LED edges over time "
                 f"(red = lower edge lit and not changing, green = lit and changing)")
    fig.tight_layout()
    fig.savefig(os.path.join(out, "camstrip.png"), dpi=105)

    res = {"frames": len(t), "fps": round(float(fps), 2), "upper_box": up, "lower_box": lo,
           "lit_level": a.lit_level, "still_ratio": a.still_ratio, "lag_s": a.lag, "min_hold_s": a.min_hold,
           "lower_lit_seconds": round(float(lit.sum() / fps), 1), "lower_still_seconds": round(float(still.sum() / fps), 1),
           "lower_moving_seconds": round(float(moving.sum() / fps), 1),
           "steadiest_lit_ratio_p10": round(float(np.nanpercentile(ratio[lit_pair], 10)), 3) if lit_pair.any() else None,
           "held_runs": held}
    json.dump(res, open(os.path.join(out, "camstrip.json"), "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
