#!/usr/bin/env python3
"""Side by side on one time axis: the frames the unit says it sent (render trace) and what the
camera saw on that LED edge. If the two pictures agree in shape and timing, the strip is showing
what the firmware rendered; a strip that held an old picture while the trace kept changing would
show here as a mismatch.

    python3 cam_vs_trace.py <session folder> --edge 0 --band upper [--out <folder>]
"""
import argparse, io, json, os, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rtrace_view as rv

BANDS = {"upper": (190, 116, 790, 150), "lower": (190, 196, 790, 230)}

ap = argparse.ArgumentParser()
ap.add_argument("session"); ap.add_argument("--edge", type=int, default=0)
ap.add_argument("--band", default="upper"); ap.add_argument("--out")
a = ap.parse_args()
out = a.out or a.session
d = rv.load(a.session, a.edge)
sess = json.load(open(os.path.join(a.session, "session.json")))
data = open(os.path.join(a.session, "movie.mjpg"), "rb").read()
x0, y0, x1, y1 = BANDS[a.band]
t0, t1 = d["host"][0], d["host"][-1]
ct, prof = [], []
for f in sess["frames"]:
    if t0 <= f["t"] <= t1:
        im = np.asarray(Image.open(io.BytesIO(data[f["off"]:f["off"] + f["len"]])).convert("RGB"), dtype=np.float32)
        prof.append(im[y0:y1, x0:x1].mean(axis=0)); ct.append(f["t"])
prof = np.array(prof); ct = np.array(ct)
# One number per moment for each source: how many LEDs (trace) / camera columns (camera) are lit.
tr_lit = (d["frames"].max(axis=2) >= 3).sum(axis=1)
cam_col = prof.max(axis=2)
cam_base = np.percentile(cam_col, 5, axis=0)           # per-column dark level (spill, reflections)
cam_lit = ((cam_col - cam_base) > 40).sum(axis=1) / ((x1 - x0) / 160.0)   # in LED units
# Agreement over time: resample both to 10 Hz and correlate.
grid = np.arange(t0, t1, 0.1)
a_tr = np.interp(grid, d["host"], tr_lit); a_cam = np.interp(grid, ct, cam_lit)
best = max(((np.corrcoef(a_tr[max(0, s):len(grid) + min(0, s)], a_cam[max(0, -s):len(grid) - max(0, s)])[0, 1], s) for s in range(-10, 11)))
res = {"edge": a.edge, "band": a.band, "trace_frames": int(len(d["host"])), "camera_frames": int(len(ct)),
       "lit_width_correlation": round(float(best[0]), 3), "best_offset_s (trace minus camera)": round(best[1] * 0.1, 1),
       "trace_lit_seconds": round(float((a_tr > 0).sum() * 0.1), 1), "camera_lit_seconds": round(float((a_cam > 1).sum() * 0.1), 1)}
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
fig, ax = plt.subplots(1, 3, figsize=(15, 10), gridspec_kw={"width_ratios": [3, 3, 1.4]}, sharey=True)
img = np.clip(d["frames"] / max(1.0, float(np.percentile(d["frames"], 99.9))) * 255, 0, 255).astype(np.uint8)
ax[0].imshow(img, aspect="auto", extent=[0, 160, t1, t0], interpolation="nearest"); ax[0].set_title("What the unit sent (render trace)")
ax[0].set_xlabel("LED number"); ax[0].set_ylabel("seconds since the port was opened")
cimg = np.clip((prof - cam_base[None, :, None] * 0) * (255 / max(1.0, float(np.percentile(prof, 99.8)))), 0, 255).astype(np.uint8)
ax[1].imshow(cimg, aspect="auto", extent=[0, x1 - x0, t1, t0], interpolation="nearest"); ax[1].set_title(f"What the camera saw ({a.band} edge)")
ax[1].set_xlabel("camera pixels along the edge")
ax[2].plot(tr_lit, d["host"], label="trace: lit LEDs", color="tab:green"); ax[2].plot(cam_lit, ct, label="camera: lit width (LEDs)", color="tab:blue", alpha=0.7)
ax[2].legend(fontsize=7, loc="lower right"); ax[2].set_title("lit width")
for e in sess["events"]:
    if "play" in e and t0 <= e["t"] <= t1:
        for x in ax: x.axhline(e["t"], color="white" if x is not ax[2] else "red", lw=0.6, ls="--")
fig.suptitle(f"{os.path.basename(os.path.abspath(a.session))}: sent frames against the camera, same clock"); fig.tight_layout()
fig.savefig(os.path.join(out, f"cam-vs-trace-edge{a.edge}.png"), dpi=100)
json.dump(res, open(os.path.join(out, f"cam-vs-trace-edge{a.edge}.json"), "w"), indent=1); print(json.dumps(res, indent=1))
