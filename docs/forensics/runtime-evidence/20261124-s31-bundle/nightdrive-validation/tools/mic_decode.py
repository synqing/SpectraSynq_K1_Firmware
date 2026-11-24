#!/usr/bin/env python3
"""Decode a K1 microphone recording ([MICPCM-BEGIN ...] M,<line>,<hex> ... [MICPCM-END]) from a session serial.log.

    python3 mic_decode.py <session folder>

Writes, next to serial.log:
  mic-raw.wav        the exact samples (12.8 kHz, signed 16-bit) the firmware analysed: raw IM69D, before any gain.
                     This is what the simulator should be fed.
  mic-listen.wav     the same audio, peak-normalised to -1 dBFS for listening (the raw level is very quiet).
                     Gain only: no filtering, no compression.
  mic.json           samples, seconds, CRC check, RMS and peak in counts.
Refuses to write anything if the CRC32 or the sample count does not match the header.
"""
import json
import re
import sys
import wave
import zlib
from pathlib import Path

import numpy as np


def main():
    d = Path(sys.argv[1])
    begin, chunks = None, {}
    for line in open(d / "serial.log", errors="replace"):
        _, _, txt = line.rstrip("\n").partition("\t")
        if txt.startswith("[MICPCM-BEGIN"):
            begin = dict(re.findall(r"(\w+)=(\w+)", txt))
            chunks = {}
        elif txt.startswith("M,") and begin is not None:
            _, idx, hx = txt.split(",", 2)
            chunks[int(idx)] = bytes.fromhex(hx.strip())
    if begin is None:
        sys.exit("no [MICPCM-BEGIN] in serial.log")
    raw = b"".join(chunks[i] for i in sorted(chunks))
    n, sr = int(begin["samples"]), int(begin["sr"])
    crc_ok = (zlib.crc32(raw) & 0xFFFFFFFF) == int(begin["crc32"], 16)
    count_ok = len(raw) == 2 * n and sorted(chunks) == list(range(len(chunks)))
    if not (crc_ok and count_ok):
        sys.exit(f"REFUSED: crc_ok={crc_ok} count_ok={count_ok} bytes={len(raw)} expected={2 * n}")
    x = np.frombuffer(raw, "<i2")
    with wave.open(str(d / "mic-raw.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(raw)
    xf = x.astype(np.float64) - x.mean()
    pk = max(1.0, float(np.abs(xf).max()))
    y = np.rint(xf * (0.891 * 32767 / pk)).clip(-32768, 32767).astype("<i2")
    with wave.open(str(d / "mic-listen.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(y.tobytes())
    info = dict(samples=n, sample_rate=sr, seconds=round(n / sr, 3), crc32=begin["crc32"], crc_ok=crc_ok,
                start_ms=int(begin.get("start_ms", 0)), rms_counts=round(float(np.sqrt((x.astype(float) ** 2).mean())), 2),
                peak_counts=int(np.abs(x).max()), dc_counts=round(float(x.mean()), 2),
                listen_gain=round(0.891 * 32767 / pk, 1))
    json.dump(info, open(d / "mic.json", "w"), indent=1)
    print(json.dumps(info))


if __name__ == "__main__":
    main()
