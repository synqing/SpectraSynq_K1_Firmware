#!/opt/homebrew/bin/python3.14
"""Model 2: floor tied to the 2 s raw-peak follower, absolute noise floor, follower floor.
drive = max(0, p - max(k * F_raw, FLOOR)); drive follower floored at FLOOR; no ratio clamp
(the microphone tail's semantics with SSL replaced). Clips: tuning drop + four holdout drops
from the same mix + a -6 dB volume step. Reports dot median/p10 in build/drop windows and
'dead seconds' (whole second with envelope max < 0.05 while music is present)."""
import subprocess, sys, wave
import numpy as np
import model_line_env as m
FLOOR = 13.0
MIX = "/Users/spectrasynq/Downloads/Tomorrowland 2027 🔥 Tiësto, Armin Van Buuren, Alok, Miss Monique, David Guetta _ Summer Vibes 2027 - (320 Kbps).mp3"

def peaks_from(path, step_db=None, step_t=None, rms_music=35.6):
    m.CLIP = path
    if step_db is None:
        return m.hop_peaks(rms_music=rms_music)
    w = wave.open(path); x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, 2).astype(np.float64)
    sr = w.getframerate(); mid = x.mean(1)
    n_out = int(len(mid) * m.FS / sr); y = np.interp(np.arange(n_out) / m.FS, np.arange(len(mid)) / sr, mid)
    y *= rms_music / np.sqrt(np.mean(y[int(29 * m.FS):int(44 * m.FS)] ** 2))
    y[int(step_t * m.FS):] *= 10 ** (step_db / 20)
    y += np.random.default_rng(1).normal(0, 2.8, len(y)); y = np.round(y)
    n = len(y) // m.HOP
    return np.abs(y[: n * m.HOP].reshape(n, m.HOP)).max(1)

def run_f(peaks, k):
    pf = fol = None; env = 0.0; out = []
    for p in peaks:
        if pf is None: pf = max(p, 1.0)
        pf += (p - pf) * (m.A_FOL_UP if p > pf else m.A_FOL_DN)
        d = max(p - max(k * pf, FLOOR), 0.0)
        if fol is None: fol = max(d, FLOOR)
        fol += (d - fol) * (m.A_FOL_UP if d > fol else m.A_FOL_DN)
        fol = max(fol, FLOOR)
        r = d / fol
        env += (r - env) * (m.A_PK_UP if r > env else m.A_PK_DN)
        out.append(env)
    return np.array(out)

def dead_seconds(env):
    n = len(env) // int(1 / m.DT)
    s = env[: n * int(1 / m.DT)].reshape(n, -1).max(1)
    return int((s < 0.05).sum())

def cut(start, name):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(start), "-t", "45", "-i", MIX, "-ar", "44100", "-ac", "2", name], check=True)
    return name

clips = {"tune 990": "clip/drop_990_1035.wav"}
for t in (1416.5, 832.0, 141.5, 729.5):
    clips[f"hold {t:.0f}"] = cut(t - 27.5, f"clip/hold_{int(t)}.wav")
ks = [float(a) for a in sys.argv[1:]] or [0.5, 0.6, 0.7]
for name, path in clips.items():
    pk = peaks_from(path)
    e0 = m.run_current(pk)
    line = f"{name:10s} current: b {m.stats(e0,3,26)} | d {m.stats(e0,29,44)} dead {dead_seconds(e0)}"
    print(line)
    for k in ks:
        e = run_f(pk, k)
        print(f"{'':10s} k={k:.2f}:  b {m.stats(e,3,26)} | d {m.stats(e,29,44)} dead {dead_seconds(e)}")
pk = peaks_from("clip/drop_990_1035.wav", step_db=-6, step_t=10)
for k in ks:
    e = run_f(pk, k); print(f"-6 dB step at 10 s, k={k:.2f}: dead seconds {dead_seconds(e)}; 10-15 s {m.stats(e,10,15)}")
pk = peaks_from("clip/drop_990_1035.wav", step_db=-10, step_t=10)
for k in ks:
    e = run_f(pk, k); print(f"-10 dB step at 10 s, k={k:.2f}: dead seconds {dead_seconds(e)}; 10-15 s {m.stats(e,10,15)}")
