#!/usr/bin/env python3
"""Read a render-trace dump out of a sess.py serial log and measure whether the picture travels.

    python3 rtrace_view.py <session folder> [--edge 0|1] [--out <folder>]

The firmware's render trace (:rtrace_arm / :rtrace_dump) stores the bytes the unit was about
to send to the LED strip, frame by frame, with the unit's own millisecond clock. This tool:
  - checks the dump's own CRC32 against the frames it received (a damaged dump is refused);
  - draws the frames as a strip-over-time picture (left to right = LED 0..159, top to bottom
    = time) with the planned sounds and the [AP] silence flag and peak beside it;
  - measures TRAVEL: for frames 0.2 s apart it finds the shift, in LEDs, that best lines up
    the lit pattern of the outer half of the strip (centre to end). A scrolling picture gives
    a steady outward shift; a held picture gives 0.
  - lists stretches where the edge is lit but the pattern does not travel ("held").

Clock: frame times are the unit's millis(). They are placed on the host timeline by taking
the host time of the '[RTRACE] ARMED' reply as the unit time of the first stored frame; the
error is the serial reply delay, tens of milliseconds.
"""
import argparse
import json
import os
import re
import zlib

import numpy as np

PX = 160


def load(session, edge):
    frames, ms, mode = [], [], []
    damaged = 0
    begin = None
    arm_host = None
    ap, events = [], []
    for line in open(os.path.join(session, "serial.log"), errors="replace"):
        ts, _, txt = line.rstrip("\n").partition("\t")
        if txt.startswith("[RTRACE] ARMED") and arm_host is None:
            arm_host = float(ts)
        elif txt.startswith("[RTRACE-BEGIN"):
            begin = dict(re.findall(r"(\w+)=(\w+)", txt))
        elif txt.startswith("F,") and begin is not None:
            parts = txt.split(",")
            want = int(begin.get("edges", "1")) * [PX * (12 if begin.get("bpp") == "16" else 6)]
            if [len(h) for h in parts[4:]] != want or not all(x.isdigit() for x in parts[1:4]):
                damaged += 1          # a line that lost bytes on the way to the host: left out
                continue
            frames.append([bytes.fromhex(h) for h in parts[4:]])
            ms.append(int(parts[2]))
            mode.append(int(parts[3]))
        elif txt.startswith("[AP]"):
            g = lambda k: float(m.group(1)) if (m := re.search(k + r"=([-0-9.]+)", txt)) else float("nan")
            ap.append((float(ts), g("peak_scaled"), g("silence"), g("max_raw"), g("rms_raw"), g("conf")))
        elif txt.startswith("#PLAY") or txt.startswith("#MARK"):
            events.append((float(ts), txt[1:]))
    if begin is None:
        raise SystemExit("no [RTRACE-BEGIN] in the log")
    edges = int(begin.get("edges", "1"))
    bpp = int(begin.get("bpp", "8"))
    crc = 0
    for f in frames:
        for e in f:
            crc = zlib.crc32(dump_to_stored(e, bpp), crc)
    ok = (crc & 0xFFFFFFFF) == int(begin["crc32"], 16) and len(frames) == int(begin["frames"])
    lost = int(begin["frames"]) - len(frames)
    if bpp == 16:
        arr = np.array([np.frombuffer(f[edge], dtype=">u2").reshape(PX, 3) for f in frames], dtype=np.float32) / 257.0
    else:
        arr = np.array([np.frombuffer(f[edge], dtype=np.uint8).reshape(PX, 3) for f in frames], dtype=np.float32)
    ms = np.array(ms, dtype=np.float64)
    host = arm_host + (ms - ms[0]) / 1000.0
    return {"frames": arr, "host": host, "ms": ms, "mode": mode, "begin": begin, "edges": edges, "bpp": bpp,
            "crc_ok": bool(ok), "frames_announced": int(begin["frames"]), "frames_damaged_or_lost": lost,
            "ap": np.array(ap), "events": events}


def dump_to_stored(edge_bytes, bpp):
    """Rebuild the 960-byte padded slot the unit's CRC covers from one dumped edge."""
    if bpp == 16:   # dump is R16 G16 B16 big-endian; stored wire is G_hi G_lo R_hi R_lo B_hi B_lo
        a = np.frombuffer(edge_bytes, dtype=np.uint8).reshape(-1, 6)
        stored = a[:, [2, 3, 0, 1, 4, 5]].tobytes()
    else:
        stored = edge_bytes
    return stored + bytes(PX * 6 - len(stored))


def travel(a, b, max_shift=24):
    """Shift (LEDs, positive = outward) that best maps outer-half profile a onto b."""
    if a.max() < 1 or b.max() < 1:
        return np.nan
    best, best_s = -1.0, 0
    for s in range(-8, max_shift + 1):
        if s >= 0:
            x, y = a[:len(a) - s], b[s:]
        else:
            x, y = a[-s:], b[:len(b) + s]
        d = np.sqrt((x * x).sum() * (y * y).sum())
        c = (x * y).sum() / d if d > 0 else 0
        if c > best + 1e-9:
            best, best_s = c, s
    return best_s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("session")
    ap.add_argument("--edge", type=int, default=0)
    ap.add_argument("--out")
    ap.add_argument("--lag", type=float, default=0.2)
    ap.add_argument("--lit", type=float, default=3.0, help="8-bit level that counts as lit")
    a = ap.parse_args()
    out = a.out or a.session
    d = load(a.session, a.edge)
    fr, host = d["frames"], d["host"]
    n = len(fr)
    fps = (n - 1) / (host[-1] - host[0])
    lag = max(1, int(round(a.lag * fps)))
    lum = fr.max(axis=2)                                  # frames x 160
    outer = (lum[:, PX // 2:] + lum[:, PX // 2 - 1::-1]) / 2.0   # centre -> end, both halves averaged
    lit = lum.max(axis=1) >= a.lit
    lit_px = (lum >= a.lit).sum(axis=1)
    same_as_prev = np.zeros(n, dtype=bool)
    same_as_prev[1:] = (np.abs(fr[1:] - fr[:-1]).max(axis=(1, 2)) == 0)
    tr = np.full(n, np.nan)
    for i in range(lag, n):
        if lit[i] and lit[i - lag]:
            tr[i] = travel(outer[i - lag], outer[i])
    centroid = np.where(outer.sum(axis=1) > 0, (outer * np.arange(PX // 2)).sum(axis=1) / np.maximum(outer.sum(axis=1), 1e-9), np.nan)

    apx = d["ap"]

    def flag_at(t):
        if not len(apx):
            return np.nan
        i = np.searchsorted(apx[:, 0], t, side="right") - 1
        return apx[max(i, 0), 2]

    sil = np.array([flag_at(t) for t in host])
    rows = []
    for sec in range(int(host[0]), int(host[-1]) + 1):
        m = (host >= sec) & (host < sec + 1)
        if not m.any():
            continue
        w = apx[(apx[:, 0] >= sec) & (apx[:, 0] < sec + 1)] if len(apx) else np.zeros((0, 6))
        t_ok = tr[m][~np.isnan(tr[m])]
        rows.append({"t": sec, "frames": int(m.sum()), "lit_frames": int(lit[m].sum()),
                     "lit_px_mean": round(float(lit_px[m].mean()), 1),
                     "identical_to_previous": int(same_as_prev[m].sum()),
                     "travel_px_per_lag_median": None if not len(t_ok) else float(np.median(t_ok)),
                     "centroid_px_from_centre": None if np.isnan(centroid[m]).all() else round(float(np.nanmean(centroid[m])), 1),
                     "silence": None if not len(w) else int(w[0, 2]),
                     "peak_scaled": None if not len(w) else round(float(w[0, 1]), 3),
                     "max_raw": None if not len(w) else int(w[0, 3]),
                     "conf": None if not len(w) else round(float(w[0, 5]), 2)})

    held = (lit & ~np.isnan(tr) & (np.abs(tr) < 1))
    runs, i = [], 0
    while i < n:
        if held[i]:
            j = i
            while j + 1 < n and held[j + 1]:
                j += 1
            if host[j] - host[i] >= 1.0:
                runs.append({"start": round(float(host[i]), 2), "end": round(float(host[j]), 2),
                             "seconds": round(float(host[j] - host[i]), 2),
                             "silence_values": sorted(set(int(v) for v in sil[i:j + 1] if not np.isnan(v))),
                             "lit_px_mean": round(float(lit_px[i:j + 1].mean()), 1)})
            i = j + 1
        else:
            i += 1

    def stat(mask):
        v = tr[mask & ~np.isnan(tr)]
        return None if not len(v) else {"frames": int(len(v)), "median": float(np.median(v)), "mean": round(float(v.mean()), 2),
                                        "share_zero": round(float((v == 0).mean()), 3),
                                        "px_per_s_mean": round(float(v.mean() / a.lag), 1)}

    res = {"crc_ok": d["crc_ok"], "frames_announced": d["frames_announced"],
           "frames_damaged_or_lost_in_transit": d["frames_damaged_or_lost"], "frames": n, "fps_captured": round(float(fps), 2), "bpp": d["bpp"], "edges": d["edges"],
           "edge_analysed": a.edge, "modes_seen": sorted(set(d["mode"])), "lag_s": a.lag, "lit_level": a.lit,
           "host_span": [round(float(host[0]), 2), round(float(host[-1]), 2)],
           "lit_frames": int(lit.sum()),
           "travel_when_silence_1": stat(sil == 1), "travel_when_silence_0": stat(sil == 0),
           "held_runs_1s_or_more": runs, "per_second": rows}
    json.dump(res, open(os.path.join(out, f"rtrace-edge{a.edge}.json"), "w"), indent=1)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 4, figsize=(15, 11), gridspec_kw={"width_ratios": [4, 1.1, 1.1, 1.1]}, sharey=True)
    img = np.clip(fr / max(1.0, float(np.percentile(fr, 99.9))) * 255, 0, 255).astype(np.uint8)
    ax[0].imshow(img, aspect="auto", extent=[0, PX, host[-1], host[0]], interpolation="nearest")
    which = "primary edge, mode %s" % res["modes_seen"] if a.edge == 0 else "secondary edge"
    ax[0].set_title(f"Frames the unit sent to the strip ({which})")
    ax[0].set_xlabel("LED number (80 = centre)")
    ax[0].set_ylabel("seconds since the port was opened")
    ax[1].plot(tr / a.lag, host, ".", ms=2, color="tab:green")
    ax[1].axvline(0, color="grey", lw=0.6)
    ax[1].set_title("travel, LEDs per s\n(+ = outward)")
    ax[2].plot(lit_px, host, color="tab:blue")
    ax[2].set_title("lit LEDs")
    if len(apx):
        ax[3].step(apx[:, 2], apx[:, 0], where="post", color="black", label="silence flag")
        ax[3].plot(np.clip(apx[:, 1], 0, 1.2), apx[:, 0], color="tab:orange", label="peak_scaled")
        ax[3].legend(fontsize=7, loc="lower right")
        ax[3].set_title("[AP] lines")
    for t, txt in d["events"]:
        if host[0] - 2 <= t <= host[-1] + 2:
            for x in ax:
                x.axhline(t, color="white" if x is ax[0] else "red", lw=0.6, ls="--")
            ax[0].text(PX - 1, t, txt[:40], color="white", fontsize=7, ha="right", va="bottom")
    ax[0].set_ylim(host[-1], host[0])
    state = "CRC verified" if d["crc_ok"] else f"{d['frames_damaged_or_lost']} of {d['frames_announced']} frames damaged in transit and left out; CRC not checkable"
    fig.suptitle(f"{os.path.basename(os.path.abspath(a.session))}: render trace ({state})")
    fig.tight_layout()
    fig.savefig(os.path.join(out, f"rtrace-edge{a.edge}.png"), dpi=105)
    brief = {k: v for k, v in res.items() if k != "per_second"}
    print(json.dumps(brief, indent=1))


if __name__ == "__main__":
    main()
