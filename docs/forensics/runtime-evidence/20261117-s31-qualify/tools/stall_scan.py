#!/usr/bin/env python3
"""Find stretches where the lights stop changing while a continuously changing sound plays.

    python3 stall_scan.py <session folder> [<session folder> ...]

For each sess.py camera capture: takes the part where the plan's sound is playing (2 s after it
starts to 2 s before it ends), and for each LED edge of the S31 unit measures frame-to-frame
change. A "still" stretch is consecutive frames whose change is below the threshold. Prints, per
capture and edge: the longest still stretch, how many last 0.3 s or more, the share of time spent
still, and the strongest rhythm in the lower edge's lit width. Thresholds are fixed and the same
for every capture, so captures are comparable.
"""
import io, json, sys
import numpy as np
from PIL import Image

UP, LO = (190, 116, 790, 150), (190, 196, 790, 230)

def scan(folder, tone_s=24.0):
    ses = json.load(open(folder + "/session.json")); data = open(folder + "/movie.mjpg", "rb").read()
    play = [e["t"] for e in ses["events"] if "play" in e][0]
    t, up, width = [], [], []
    for f in ses["frames"]:
        im = np.asarray(Image.open(io.BytesIO(data[f["off"]:f["off"] + f["len"]])).convert("RGB"), dtype=np.float32)
        up.append(im[UP[1]:UP[3], UP[0]:UP[2]].mean(axis=0))
        width.append(int((im[LO[1]:LO[3], LO[0]:LO[2]].max(axis=2).mean(axis=0) > 140).sum()))
        t.append(f["t"])
    t = np.array(t); up = np.array(up); width = np.array(width, dtype=float)
    m = (t > play + 2) & (t < play + tone_s - 2)
    t, up, width = t[m], up[m], width[m]
    fps = (len(t) - 1) / (t[-1] - t[0])
    def runs(delta, thr):
        out, i = [], 0
        while i < len(delta):
            if delta[i] < thr:
                j = i
                while j + 1 < len(delta) and delta[j + 1] < thr: j += 1
                out.append((j - i + 1) / fps); i = j + 1
            else: i += 1
        return out
    up_runs = runs(np.abs(np.diff(up, axis=0)).mean(axis=(1, 2)), 0.6)
    lo_runs = runs(np.abs(np.diff(width)), 2.0)
    x = width - width.mean(); sp = np.abs(np.fft.rfft(x * np.hanning(len(x)))); fr = np.fft.rfftfreq(len(x), 1 / fps)
    def stat(r):
        long_ = [v for v in r if v >= 0.3]
        return {"longest_s": round(max(r), 2) if r else 0.0, "count_0.3s_or_more": len(long_),
                "share_of_time_still_0.3s_or_more": round(sum(long_) / (t[-1] - t[0]), 3)}
    return {"capture": folder.rstrip("/").split("/")[-1], "seconds_analysed": round(float(t[-1] - t[0]), 1), "camera_fps": round(float(fps), 1),
            "upper_edge": stat(up_runs), "lower_edge": stat(lo_runs),
            "lower_lit_width_mean_px": round(float(width.mean()), 1),
            "lower_strongest_rhythm_hz": round(float(fr[1:][np.argmax(sp[1:])]), 2)}

if __name__ == "__main__":
    res = [scan(f) for f in sys.argv[1:]]
    print(json.dumps(res, indent=1))
