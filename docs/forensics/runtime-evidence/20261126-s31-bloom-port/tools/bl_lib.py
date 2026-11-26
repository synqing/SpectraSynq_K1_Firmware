"""Shared measures for the S31 Bloom reference / Hybrid work (26 Nov 2026). Definitions are fixed in bl_run.py's header."""
import json, os, subprocess, wave
import numpy as np
import bl_parse as P

MA_PER_CHANNEL = 20.0      # WS2812 full-scale current per colour channel (estimate; not measured on this strip)
CAM_DELAY = 0.116          # Pocket 3 via camrec, median measured on 26 Nov (SB-MainRPL phase 3); 0.089-0.126
ROI = (280, 850, 105, 190)  # top (S31) plate in the cropped frame (crop rows 656..1264): x0, x1, y0, y1
NPOS = 160


def window(cell, lo=2.0, hi=58.0):
    """Hop RMS, silence flag and traced frames inside music seconds lo..hi (host clock)."""
    h = P.hoplog(cell); r = P.rtrace(cell); m = P.marks(cell)
    plays = m.get("PLAY", [])
    t_play = plays[0][0] if plays else [t for t, x in m["MARK"] if x == "no-playback"][0]
    th = h["t_arm"] + np.arange(len(h["rms"])) * h["hop_s"]
    sel = (th >= t_play + lo) & (th <= t_play + hi)
    # frame times: the unit's millis mapped through the hop log's start_ms -> host time of the first hop
    tf = h["t_arm"] + (r["ms"] - int(h["hdr"]["start_ms"])) / 1000.0
    fsel = (tf >= t_play + lo) & (tf <= t_play + hi)
    return {"rms": h["rms"][sel], "sil": h["sil"][sel], "frames": r["frames"][fsel], "tf": tf[fsel] - t_play,
            "ref": h["ref"], "t_play": t_play, "complete": h["complete"] and r["complete"], "modes": sorted(set(r["mode"].tolist())),
            "every": int(r["begin"]["every"]), "n_frames_all": len(r["frames"]), "damaged": r["damaged"]}


def est_ma(frames):
    """Per-frame LED current estimate (mA) from the bytes sent to both edges."""
    return frames.reshape(len(frames), -1).sum(axis=1) / 255.0 * MA_PER_CHANNEL


def pct(a, ps=(5, 25, 50, 75, 90, 95, 99, 100)):
    a = np.asarray(a, dtype=float)
    return {f"p{p}": (round(float(np.percentile(a, p)), 2) if len(a) else None) for p in ps}


def deposit(pulse, contrast):
    """Brightness of a new Bloom deposit, 0..255 (effects/k1_bloom_donor_colour.h compose_reactive_bloom_colour)."""
    c = min(int(contrast), 10)
    rel = 2.0 * pulse
    k = rel ** (c // 2) * (np.sqrt(rel) if c & 1 else 1.0)
    return np.minimum(255.0, 63.75 * pulse * k)


def kymo(mjpg, roi=ROI):
    x0, x1, y0, y1 = roi
    t = np.loadtxt(mjpg + ".times.csv", delimiter=",", skiprows=1)[:, 1]
    raw = subprocess.run(["/opt/homebrew/bin/ffmpeg", "-v", "error", "-f", "mjpeg", "-i", mjpg, "-vf",
                          f"crop={x1-x0}:{y1-y0}:{x0}:{y0},scale={NPOS}:1:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True).stdout
    k = np.frombuffer(raw, np.uint8).reshape(-1, NPOS, 3).astype(np.float32); n = min(len(k), len(t))
    return k[:n], t[:n]


def luma_of(k):
    return 0.299 * k[..., 0] + 0.587 * k[..., 1] + 0.114 * k[..., 2]


def room_env(cell, hop_s=0.02):
    w = wave.open(os.path.join(cell, "room.wav")); sr = w.getframerate(); ch = w.getnchannels(); sw = w.getsampwidth()
    x = np.frombuffer(w.readframes(w.getnframes()), {2: np.int16, 4: np.int32}[sw])[::ch].astype(float) / (2 ** (8 * sw - 1))
    a0 = float(json.loads(open(os.path.join(cell, "macrec.out")).read().strip().splitlines()[-1])["start_unix"])
    h = int(sr * hop_s); n = len(x) // h
    env = np.sqrt((x[:n * h].reshape(n, h) ** 2).mean(1)); te = a0 + (np.arange(n) + 0.5) * hop_s
    return te, env


def plate(cell, lo=2.0, hi=58.0):
    """Camera measures of the S31 plate for one cell (same definitions as SB-MainRPL p4_score.py)."""
    m = P.marks(cell)
    plays = m.get("PLAY", [])
    t_play_unix = json.load(open(os.path.join(cell, "session.json")))["start_epoch"] + plays[0][0]
    k, t = kymo(os.path.join(cell, "movie.mjpg")); tc = t - CAM_DELAY
    tm = tc - t_play_unix
    pre = np.nonzero(tm < -0.2)[0]
    lu = luma_of(k[pre]).mean(1); order = pre[np.argsort(lu)[:12]]      # darkest 12 frames before the music
    dark = np.median(k[order], 0)
    kd = np.clip(k - dark, 0, None); lum = luma_of(kd)
    w = (tm >= lo) & (tm <= hi); Lw = lum[w].mean(1); tw = tm[w]
    out = {"fps": round(float(len(tw) / (hi - lo)), 1), "dark_luma": round(float(luma_of(dark).mean()), 1)}
    p99 = float(np.percentile(Lw, 99)); p95 = float(np.percentile(Lw, 95)); p5 = float(np.percentile(Lw, 5))
    out.update(peak_p99=round(p99, 1), trough_p5=round(p5, 1), swing=round(p95 - p5, 1), median=round(float(np.median(Lw)), 1),
               dark_share=round(float(np.mean(Lw < 0.10 * p99)), 3), trough_over_peak=round(p5 / max(p99, 1e-6), 3))
    bs = []
    for s0 in np.arange(lo, hi, 0.5):
        q = Lw[(tw >= s0) & (tw < s0 + 0.5)]
        if len(q) >= 6: bs.append((q.max() - q.min()) / max(q.max(), 1e-6))
    out["beat_swing_rel"] = round(float(np.median(bs)), 3) if bs else None
    z = lambda a_, b_: lum[w][:, int(a_ * NPOS):int(b_ * NPOS)].mean(1)
    cen = z(0.40, 0.60); fl = 0.5 * (z(0.15, 0.35) + z(0.65, 0.85)); litf = Lw > 0.10 * p99
    out["flank_over_centre"] = round(float(np.median(fl[litf] / np.maximum(cen[litf], 1e-6))), 3) if litf.sum() else None
    if os.path.exists(os.path.join(cell, "room.wav")):
        te, env = room_env(cell)
        g = np.arange(lo, hi, 0.02); Lg = np.interp(g, tw, Lw); best = (-2.0, 0.0)
        for lag in np.arange(-0.1, 0.61, 0.02):
            e = np.interp(t_play_unix + g - lag, te, env)
            if e.std() > 0 and Lg.std() > 0:
                cc = float(np.corrcoef(Lg, e)[0, 1])
                if cc > best[0]: best = (cc, float(lag))
        out["light_sound_match"] = round(best[0], 3); out["match_lag_s"] = round(best[1], 2)
    np.savez_compressed(os.path.join(cell, "kymo.npz"), kd=kd.astype(np.float32), tm=tm.astype(np.float32), dark=dark)
    return out
