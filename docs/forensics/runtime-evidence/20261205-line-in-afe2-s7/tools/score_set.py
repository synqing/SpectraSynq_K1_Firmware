#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""Score a run folder set with the AFE2 plan's measures (section 1), per edge, against the played file.

    score_set.py <root> [--json out.json]

Definitions (as _scratch/k1-fe-show-m2_20261110/audio-forensics/emu/analyse_tracks.py):
  section loudness  3 s mean of hop energy above 110 Hz (2nd-order high-pass) of the played file, in dB
  r                 Pearson r of 3 s mean light against section loudness, over the 60 s capture
  slope             dB of light per dB of sound (least squares of 10 log10(3 s light) on loudness)
  contrast          mean light in the loudest third of the capture / the quietest third
  movement          mean frame-to-frame change (all channels, all pixels) in the loudest third
Light = mean 8-bit channel level over the edge's 160 pixels (render trace = firmware output before FastLED's
power limit). Capture covers playback 24-84 s; each passage returns to full at 60 s.
Waveform Tempo inner edge (secondary edge): innermost upper-half pixel above 15 % of the frame maximum, 0 = middle.
"""
import argparse, glob, json, math, os, re, sys, wave, zlib
import numpy as np

FS = 12800.0
HOP = 96


def parse(log):
    head, frames = None, []
    for line in open(log, encoding="utf-8", errors="replace"):
        body = line.split("\t", 1)[-1].rstrip("\n")
        if head is None:
            m = re.search(r"\[RTRACE-BEGIN frames=(\d+) every=(\d+) px=(\d+) fmt=(\S+) bpp=(\d+) edges=(\d+) crc32=([0-9a-f]+)\]", body)
            if m:
                head = dict(px=int(m[3]), crc32=m[7])
            continue
        if body.startswith("[RTRACE-END]"):
            break
        if body.startswith("F,"):
            cut = body.find("[", 2)
            if cut != -1:
                body = body[:cut]
            frames.append(body.split(","))
        elif body.startswith(",") and frames and len(frames[-1]) < 6:
            frames[-1] = (",".join(frames[-1]) + body).split(",")
    if head is None:
        return None, [], False
    px, crc, out = head["px"], 0, []
    for parts in frames:
        if len(parts) != 6 or any(len(p) != px * 12 for p in parts[4:6]):
            continue
        eds = []
        for hx in parts[4:6]:
            b = bytes.fromhex(hx)
            crc = zlib.crc32(b"".join(b[i + 2:i + 4] + b[i:i + 2] + b[i + 4:i + 6] for i in range(0, len(b), 6)), crc)
            a = np.frombuffer(b, dtype=">u2").reshape(-1, 3) >> 8  # R,G,B 8-bit
            eds.append(a.astype(np.float32))
        out.append((int(parts[2]), int(parts[3]), eds))
    return head, out, f"{crc & 0xffffffff:08x}" == head["crc32"]


def loudness(wav):
    w = wave.open(wav)
    x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, 2).astype(np.float64).mean(1)
    sr = w.getframerate()
    n = int(len(x) * FS / sr)
    y = np.interp(np.arange(n) / FS, np.arange(len(x)) / sr, x)
    # RBJ 2nd-order high-pass, 110 Hz, Q 0.7071
    w0 = 2 * math.pi * 110 / FS; al = math.sin(w0) / (2 * 0.7071); c = math.cos(w0)
    b0, b1, b2 = (1 + c) / 2, -(1 + c), (1 + c) / 2
    a0, a1, a2 = 1 + al, -2 * c, 1 - al
    b0, b1, b2, a1, a2 = b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0
    z1 = z2 = 0.0
    out = np.empty_like(y)
    for i, v in enumerate(y.tolist()):
        o = b0 * v + z1
        z1 = b1 * v - a1 * o + z2
        z2 = b2 * v - a2 * o
        out[i] = o
    hops = len(out) // HOP
    e = (out[: hops * HOP].reshape(hops, HOP) ** 2).mean(1)
    k = int(3.0 * FS / HOP)
    e3 = np.convolve(e, np.ones(k) / k, mode="same")
    t = (np.arange(hops) + 0.5) * HOP / FS
    return t, 10 * np.log10(e3 + 1e-9)


def edge_metrics(t, light, frames_e, L):
    dt = np.median(np.diff(t))
    k = max(1, int(round(3.0 / dt)))
    l3 = np.convolve(light, np.ones(k) / k, mode="same")
    sel = (t >= t[0] + 1.5) & (t <= t[-1] - 1.5)
    r = float(np.corrcoef(l3[sel], L[sel])[0, 1]) if l3[sel].std() > 0 else float("nan")
    ll = 10 * np.log10(np.maximum(l3[sel], 1e-3))
    slope = float(np.polyfit(L[sel], ll, 1)[0])
    q = np.quantile(L[sel], [1 / 3, 2 / 3])
    loud = sel & (L >= q[1]); quiet = sel & (L <= q[0])
    contrast = float(light[loud].mean() / max(light[quiet].mean(), 1e-6))
    diffs = np.array([0.0] + [float(np.abs(frames_e[i] - frames_e[i - 1]).mean()) for i in range(1, len(frames_e))])
    movement = float(diffs[loud].mean())
    return dict(r=r, slope=slope, contrast=contrast, movement=movement, mean_light=float(light.mean()))


def inner_edge(e):
    up = e[80:].max(1)
    m = up.max()
    if m <= 8:
        return None
    return int(np.argmax(up > 0.15 * m)) / 80.0


def score_run(d):
    log = os.path.join(d, "serial.log")
    head, fr, crc_ok = parse(log)
    if not fr:
        return None
    pb = dict(l.split("=", 1) for l in open(os.path.join(d, "playback.txt")).read().split())
    wav = pb["wav"]
    tl, Ld = loudness(wav)
    ms0 = fr[0][0]
    t = np.array([24.0 + (f[0] - ms0) / 1000.0 for f in fr])
    L = np.interp(t, tl, Ld)
    res = {"frames": len(fr), "crc_ok": crc_ok, "primary_mode": fr[0][1], "fps_rendered": len(fr) * 6 / max(t[-1] - t[0], 1e-3)}
    for ei, name in ((0, "primary"), (1, "secondary")):
        E = [f[2][ei] for f in fr]
        light = np.array([e.mean() for e in E])
        res[name] = edge_metrics(t, light, E, L)
    ie = [(tt, inner_edge(f[2][1])) for tt, f in zip(t, fr)]
    def med(lo, hi):
        v = [x for tt, x in ie if lo <= tt < hi and x is not None]
        return float(np.median(v)) if v else None
    res["m18_inner_breakdown_45_58"] = med(45, 58)
    res["m18_inner_return_61_75"] = med(61, 75)
    res["m18_inner_landing_59_63"] = med(59, 63)
    res["loud_minus_quiet_db"] = float(np.quantile(L, 0.83) - np.quantile(L, 0.17))
    return res


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("root"); ap.add_argument("--json")
    a = ap.parse_args()
    out = {}
    for d in sorted(glob.glob(os.path.join(a.root, "*"))):
        if not os.path.isdir(d) or d.endswith("_retry") and not os.path.exists(os.path.join(d, "serial.log")):
            continue
        r = score_run(d)
        if r:
            out[os.path.basename(d)] = r
            s, p = r["secondary"], r["primary"]
            print(f"{os.path.basename(d):24s} crc={r['crc_ok']} fps={r['fps_rendered']:.0f} | m18 r={s['r']:+.2f} con={s['contrast']:.2f} mov={s['movement']:.2f} light={s['mean_light']:.1f} inner brk/ret {r['m18_inner_breakdown_45_58']}/{r['m18_inner_return_61_75']} | prim(mode {r['primary_mode']}) r={p['r']:+.2f} con={p['contrast']:.2f} light={p['mean_light']:.1f}", flush=True)
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
