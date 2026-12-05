#!/opt/homebrew/bin/python3.14
"""Host model of the FE line-in peak envelope (k1_audio_ingress.h) on the test clip.

Chain: clip -> 48 kHz mid (L+R)/2 -> 12.8 kHz -> 96-sample hops -> hop peak |x|max
-> current line envelope (follower 30 ms up / 2 s down, ratio clamped to 1, peak env
attack 0.65 / release 0.15 per 7.5 ms hop with the dt clock) -> peak_scaled per hop.
Candidate: drive = max(0, peak - k * L), L = loud-level anchor (rises 3 s toward the
follower when the follower is above it, falls 60 s), then the microphone tail's envelope
(no clamp). The envelope is level-free, so the clip's absolute level does not matter;
a noise floor at the measured line noise (2.8 counts rms canonical vs music 35.6) is added.
Prints dot-radius statistics in the trace scorer's windows (build 3-26 s, drop 29-44 s).
"""
import sys
import wave

import numpy as np

CLIP = "clip/drop_990_1035.wav"
HOP = 96
FS = 12800.0
DT = HOP / FS
DT_REF = 0.01  # K1_AGC_DT_REF_S (100 Hz reference)


def tau(alpha_ref):
    return DT_REF * (1 - alpha_ref) / alpha_ref


def alpha(t):
    return DT / (t + DT)


A_FOL_UP, A_FOL_DN = alpha(tau(0.25)), alpha(tau(0.005))
A_PK_UP, A_PK_DN = alpha(tau(0.65)), alpha(tau(0.15))


def hop_peaks(rms_music=35.6, rms_noise=2.8, seed=1):
    w = wave.open(CLIP)
    x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, 2).astype(np.float64)
    sr = w.getframerate()
    mid = x.mean(1)
    n_out = int(len(mid) * FS / sr)
    t_in = np.arange(len(mid)) / sr
    y = np.interp(np.arange(n_out) / FS, t_in, mid)  # linear SRC is enough for hop peaks
    y *= rms_music / np.sqrt(np.mean(y[int(29 * FS):int(44 * FS)] ** 2))
    y += np.random.default_rng(seed).normal(0, rms_noise, len(y))
    y = np.round(y)
    n = len(y) // HOP
    return np.abs(y[: n * HOP].reshape(n, HOP)).max(1)


def run_current(peaks):
    fol, env, out = None, 0.0, []
    for p in peaks:
        d = p
        if fol is None:
            fol = max(d, 1.0)
        fol += (d - fol) * (A_FOL_UP if d > fol else A_FOL_DN)
        fol = max(fol, 1.0)
        r = min(max(d / fol, 0.0), 1.0)
        env += (r - env) * (A_PK_UP if r > env else A_PK_DN)
        out.append(env)
    return np.array(out)


def run_floor(peaks, k, a_up_s=3.0, a_dn_s=60.0, clamp=False):
    a_lu, a_ld = alpha(a_up_s), alpha(a_dn_s)
    pf, L, fol, env, out = None, None, None, 0.0, []
    for p in peaks:
        if pf is None:
            pf = max(p, 1.0)
        pf += (p - pf) * (A_FOL_UP if p > pf else A_FOL_DN)  # follower of the raw peak
        if L is None:
            L = pf
        L += (pf - L) * (a_lu if pf > L else a_ld)
        d = max(p - k * L, 0.0)
        if fol is None:
            fol = max(d, 1.0)
        fol += (d - fol) * (A_FOL_UP if d > fol else A_FOL_DN)
        fol = max(fol, 1.0)
        r = d / fol
        if clamp:
            r = min(r, 1.0)
        env += (r - env) * (A_PK_UP if r > env else A_PK_DN)
        out.append(env)
    return np.array(out)


def stats(env, lo, hi):
    t = np.arange(len(env)) * DT
    e = np.clip(env[(t >= lo) & (t < hi)], 0, 1)
    return f"median {np.median(e):.2f} p10 {np.percentile(e, 10):.2f} full {np.mean(e >= 0.95):.0%}"


if __name__ == "__main__":
    pk = hop_peaks()
    print("device L18m (line, measured):  build median 0.86 p10 0.74 full 12% | drop median 0.90 p10 0.81 full 27%")
    print("device M18  (mic, measured):   build median 0.59 p10 0.26 full  5% | drop median 0.64 p10 0.43 full  9%")
    e = run_current(pk)
    print(f"model current line:            build {stats(e, 3, 26)} | drop {stats(e, 29, 44)}")
    for k in [float(a) for a in (sys.argv[1:] or ["0.3", "0.4", "0.5", "0.6"])]:
        e = run_floor(pk, k)
        print(f"model floor k={k:.2f}:            build {stats(e, 3, 26)} | drop {stats(e, 29, 44)}")
