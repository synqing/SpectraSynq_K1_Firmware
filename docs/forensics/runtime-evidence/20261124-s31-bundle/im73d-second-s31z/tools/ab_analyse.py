#!/usr/bin/env python3
"""Decode and score the IM73D vs IM69D A/B recordings.

    python3 ab_analyse.py selftest                 # must reproduce the 24 Nov IM69D baseline before use
    python3 ab_analyse.py decode <session dir>     # every [MICPCM] block in each unit's serial.log -> WAVs
    python3 ab_analyse.py score  <session dir>...  # metrics per unit per pass -> printed JSON

Decoding: each [MICPCM-BEGIN ...] ... [MICPCM-END] block in order is one recording, named by the plan's arm
marks (room, tone, music, loud). A block whose CRC32 or sample count fails is refused (no WAV written).
Writes <unit>/<name>-raw.wav (exact samples) and <name>-listen.wav (DC removed, peak-normalised to -1 dBFS;
gain only, no filtering).

Measures (fixed in PREDICTIONS.md before the first recording):
  band level   = Welch power spectrum of the DC-removed samples, summed over the band;
  16-bit floor = rounding noise 1/12 count^2 spread evenly over 0-6.4 kHz, times band width / 6400 Hz.
"""
import json
import re
import sys
import wave
import zlib
from pathlib import Path

import numpy as np
from scipy.signal import welch

SR = 12800
BANDS = [("20-100Hz", 20, 100), ("100-300Hz", 100, 300), ("300-1000Hz", 300, 1000),
         ("1000-3000Hz", 1000, 3000), ("3000-6400Hz", 3000, 6400)]
FS = 32768.0
CLIP = 32000
HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent / "nightdrive-validation"


def read_wav(p):
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float64)


def write_wav(p, x):
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(x.astype("<i2").tobytes())


def band_power(x):
    x = x - x.mean()
    f, p = welch(x, fs=SR, nperseg=4096, noverlap=2048, window="hann", detrend=False)
    df = f[1] - f[0]
    return {name: float(p[(f >= lo) & (f < hi)].sum() * df) for name, lo, hi in BANDS}


def quant_floor():
    return {name: (1.0 / 12.0) * (hi - lo) / (SR / 2) for name, lo, hi in BANDS}


def db(a, b):
    return round(10 * np.log10(a / b), 1)


def above_floor(x):
    bp, q = band_power(x), quant_floor()
    return {k: db(bp[k], q[k]) for k in bp}


def music_over_room(music, room):
    bm, br = band_power(music), band_power(room)
    return {k: db(bm[k], br[k]) for k in bm}


def level(x):
    x0 = x - x.mean()
    rms = float(np.sqrt((x0 ** 2).mean()))
    pk = float(np.abs(x).max())
    return {"rms_counts": round(rms, 2), "rms_dBFS": round(20 * np.log10(max(rms, 1e-9) / FS), 1),
            "peak_counts": int(pk), "peak_dBFS": round(20 * np.log10(max(pk, 1) / FS), 1),
            "bits_used": int(np.ceil(np.log2(2 * pk + 1))) if pk > 0 else 0,
            "clip_share": float((np.abs(x) >= CLIP).mean())}


def tone_level(x):
    """1 kHz level (dBFS) from the steady middle of the tone (1.5-4.5 s after arm; play starts at +1 s)."""
    s = x[int(1.6 * SR):int(4.6 * SR)]
    s = s - s.mean()
    f, p = welch(s, fs=SR, nperseg=4096, window="hann", detrend=False)
    df = f[1] - f[0]
    pt = p[(f > 950) & (f < 1050)].sum() * df
    return {"tone_dBFS": round(10 * np.log10(pt / FS ** 2), 1),
            "tone_share": round(float(pt / (p.sum() * df)), 3)}


def selftest():
    room = read_wav(BASE / "unit-mic-room" / "mic-raw.wav")
    music = read_wav(BASE / "unit-mic2" / "mic-raw.wav")
    got_room = above_floor(room)
    want_room = json.load(open(BASE / "unit-mic-room" / "noise-floor.json"))["above_quantisation_by_band_dB"]
    got_mr = music_over_room(music, room)
    want_mr = json.load(open(BASE / "unit-mic2" / "noise-floor.json"))["music_minus_room_dB_by_band"]
    out = {"room_above_floor": {k: (got_room[k], want_room[k]) for k in want_room},
           "music_over_room": {k: (got_mr[k], want_mr[k]) for k in want_mr},
           "room_level": level(room), "music_level": level(music)}
    out["room_ok"] = all(abs(a - b) <= 0.3 for a, b in out["room_above_floor"].values())
    out["music_over_room_ok"] = all(abs(a - b) <= 0.3 for a, b in out["music_over_room"].values())
    print(json.dumps(out, indent=1))
    return out


def decode(sess):
    sess = Path(sess)
    report = {}
    for unit_dir in sorted(p for p in sess.iterdir() if p.is_dir()):
        log = unit_dir / "serial.log"
        names = [m.group(1) for m in re.finditer(r"#MARK (\w+)-arm", open(log, errors="replace").read())]
        blocks, cur, chunks = [], None, {}
        for line in open(log, errors="replace"):
            _, _, txt = line.rstrip("\n").partition("\t")
            if txt.startswith("[MICPCM-BEGIN"):
                cur, chunks = dict(re.findall(r"(\w+)=(\w+)", txt)), {}
            elif txt.startswith("M,") and cur is not None:
                _, idx, hx = txt.split(",", 2)
                chunks[int(idx)] = bytes.fromhex(hx.strip())
            elif txt.startswith("[MICPCM-END") and cur is not None:
                blocks.append((cur, chunks)); cur = None
        res = {}
        for i, (hdr, ch) in enumerate(blocks):
            name = names[i] if i < len(names) else f"block{i}"
            raw = b"".join(ch[k] for k in sorted(ch))
            n = int(hdr["samples"])
            crc_ok = (zlib.crc32(raw) & 0xFFFFFFFF) == int(hdr["crc32"], 16)
            count_ok = len(raw) == 2 * n and sorted(ch) == list(range(len(ch)))
            res[name] = {"samples": n, "crc32": hdr["crc32"], "crc_ok": crc_ok, "count_ok": count_ok}
            if not (crc_ok and count_ok):
                continue
            x = np.frombuffer(raw, "<i2")
            write_wav(unit_dir / f"{name}-raw.wav", x)
            xf = x.astype(np.float64) - x.mean()
            g = 0.891 * 32767 / max(1.0, np.abs(xf).max())
            write_wav(unit_dir / f"{name}-listen.wav", np.rint(xf * g).clip(-32768, 32767))
            res[name]["listen_gain"] = round(float(g), 1)
        report[unit_dir.name] = res
    json.dump(report, open(sess / "decode.json", "w"), indent=1)
    print(json.dumps(report))


def score(sessions):
    out = {}
    for s in map(Path, sessions):
        for unit_dir in sorted(p for p in s.iterdir() if p.is_dir()):
            r = {}
            have = {p.stem[:-4]: read_wav(p) for p in unit_dir.glob("*-raw.wav")}
            for name, x in have.items():
                r[name] = level(x)
            if "room" in have:
                r["room"]["above_16bit_floor_dB"] = above_floor(have["room"])
            if "music" in have:
                r["music"]["above_16bit_floor_dB"] = above_floor(have["music"])
                if "room" in have:
                    r["music"]["music_over_room_dB"] = music_over_room(have["music"], have["room"])
            if "tone" in have:
                r["tone"].update(tone_level(have["tone"]))
            out[f"{s.name}/{unit_dir.name}"] = r
    print(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "selftest":
        selftest()
    elif cmd == "decode":
        decode(sys.argv[2])
    elif cmd == "score":
        score(sys.argv[2:])
