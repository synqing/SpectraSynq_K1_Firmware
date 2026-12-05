#!/opt/homebrew/bin/python3.14
"""Model 3: line hop peak measured on a one-pole high-passed copy (fc = 110 Hz, the existing
K1_AP_SUBSONIC_HPF_V1 filter), with or without the absolute floor / follower-relative floor."""
import wave, numpy as np
import model_line_env as m
import model2 as m2

def peaks(path, fc=None, rms_music=35.6):
    w = wave.open(path); x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, 2).astype(np.float64)
    sr = w.getframerate(); mid = x.mean(1)
    n_out = int(len(mid) * m.FS / sr); y = np.interp(np.arange(n_out) / m.FS, np.arange(len(mid)) / sr, mid)
    y *= rms_music / np.sqrt(np.mean(y[int(29 * m.FS):int(44 * m.FS)] ** 2))
    y += np.random.default_rng(1).normal(0, 2.8, len(y)); y = np.round(y)
    if fc:
        a = m.FS / (m.FS + 2 * np.pi * fc); hp = np.empty_like(y); yp = 0.0; xp = 0.0
        for i, v in enumerate(y):
            yp = a * (yp + v - xp); xp = v; hp[i] = yp
        y = hp
    n = len(y) // m.HOP
    return np.abs(y[: n * m.HOP].reshape(n, m.HOP)).max(1)

def rep(name, e):
    print(f"  {name:28s} build {m.stats(e,3,26)} | drop {m.stats(e,29,44)} | dead {m2.dead_seconds(e)}")

for clip in ("clip/hold_1416.wav", "clip/drop_990_1035.wav"):
    print(clip, "(device: line old dot 0.887/0.725 | 0.912/0.825 ; MIC louder on hold_1416: 0.825/0.65 | 0.775/0.525)")
    p0 = peaks(clip); rep("current (no HPF, no floor)", m.run_current(p0))
    for fc in (110.0, 150.0):
        p = peaks(clip, fc)
        rep(f"HPF {fc:.0f} Hz, no floor", m.run_current(p))
        m2.FLOOR = 13.0
        rep(f"HPF {fc:.0f} + abs floor 13", m2.run_f(p, 0.0))
        rep(f"HPF {fc:.0f} + floor k=0.5", m2.run_f(p, 0.5))
