#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""Desk model (5 Dec 2026): how much of the music survives the GDFT's integer input on line-in.

The Goertzel input is ((sample * hann_q15) >> 15) >> 6 (k1_gdft_core.cpp, K1_SPECTRAL_WINDOW_V1).
Line-in samples are canonical counts = 16-bit equivalent x trim (trim_q15 2048 = /16 today).
Measured canonical RMS on the G02 board (P1 run logs, [PCMCAN]): Loreen 0 dB 82, -10 dB 16, -20 dB 6.3.
Line idle hiss (4 Dec): 0.7-3.3 canonical RMS (modelled as white noise; a model, not a recording).

For each level and trim, per hop (96 samples at 12.8 kHz) and per bin (every 4th of the 71 live bins),
compare the integer-input magnitude with the exact (no quantisation, no hiss) magnitude:
  r_log  = correlation over time of log magnitude (does the bin follow the music?)
  err_db = error energy relative to signal energy, dB (lower is better)
Usage: model_gdft_quant.py set/loreen_g0.wav [seconds]"""
import sys, wave
import numpy as np

FS = 12800
HOP = 96


def load(path, secs):
    w = wave.open(path)
    fr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
    x = np.frombuffer(w.readframes(n), dtype=np.int16).astype(float).reshape(-1, ch).mean(1) / 32768.0
    x = x[int(24 * fr): int((24 + secs) * fr)]  # the scored window starts at 24 s
    X = np.fft.rfft(x)
    m = int(len(x) * FS / fr)
    Y = np.zeros(m // 2 + 1, complex)
    k = min(len(Y), len(X))
    Y[:k] = X[:k]
    return np.fft.irfft(Y, m) * (m / len(x))


def bins():
    notes = 55.0 * 2 ** (np.arange(0, 100) / 12.0)
    out = []
    for i in range(0, 71, 4):
        f = notes[i + 12]
        d = max(abs(notes[i + 12 + 1] - f), abs(f - notes[i + 12 - 1]))
        b = min(int(FS / d), 2000)
        out.append((f, b))
    return out


def mags(sig, f, b, quant, trim):
    n = np.arange(b)
    win = np.floor(32767 * 0.5 * (1 - np.cos(2 * np.pi * n / (b - 1))))
    k = int(0.5 + b * f / FS)
    e = np.exp(-2j * np.pi * k * n / b)
    starts = np.arange(b, len(sig), HOP)
    fr = np.lib.stride_tricks.sliding_window_view(sig, b)[starts - b]
    if quant:
        s = np.round(fr * trim)            # canonical int16 at this trim
        s = np.floor(s * win / 32768.0)    # (sample * window) >> 15
        s = np.floor(s / 64.0)             # >> 6
    else:
        s = fr * trim * win / 32768.0 / 64.0
    return np.abs(s @ e)


def main():
    path = sys.argv[1]
    secs = float(sys.argv[2]) if len(sys.argv) > 2 else 30.0
    x = load(path, secs)
    x = x / np.sqrt((x ** 2).mean())  # unit RMS; scaled to measured canonical RMS below
    rng = np.random.default_rng(1)
    hiss = rng.standard_normal(len(x))
    print(f"{path}  {secs:.0f} s  bins every 4th of 71 (110 Hz..{bins()[-1][0]:.0f} Hz)")
    print("canon_rms hiss trim | median r_log  min r_log | median err_db | idle(hiss-only) bin level vs music, dB")
    for canon in (82.0, 16.0, 6.3):
        for hs in (1.5, 3.0):
            for tname, trim in (("1/16 (today)", 1.0), ("unity (x16)", 16.0)):
                rs, es, idle = [], [], []
                for f, b in bins():
                    ref = mags(x * canon, f, b, False, trim)
                    got = mags(x * canon + hiss * hs, f, b, True, trim)
                    quiet = mags(hiss * hs, f, b, True, trim)
                    lr, lg = np.log(ref + 1e-9), np.log(got + 1e-9)
                    rs.append(np.corrcoef(lr, lg)[0, 1])
                    es.append(10 * np.log10(((got - ref) ** 2).mean() / (ref ** 2).mean()))
                    idle.append(20 * np.log10(np.median(quiet) + 1e-9) - 20 * np.log10(np.median(ref) + 1e-9))
                print(f"{canon:6.1f} {hs:4.1f} {tname:13s} | {np.median(rs):6.3f} {np.min(rs):6.3f} | "
                      f"{np.median(es):7.1f} | {np.median(idle):6.1f}")


if __name__ == "__main__":
    main()
