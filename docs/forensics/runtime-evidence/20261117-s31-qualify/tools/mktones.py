#!/usr/bin/env python3
"""Write the fixed test sounds used by the bench plans (16-bit mono, 44.1 kHz).
    python3 mktones.py <folder>
Fixed seed, so every run writes identical files. Played with afplay at the Mac's set volume."""
import math
import random
import struct
import sys
import wave

RATE = 44100


def write(path, samples):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767)) for v in samples))


def faded(samples, ms=10):
    n = int(RATE * ms / 1000)
    out = list(samples)
    for i in range(min(n, len(out) // 2)):
        out[i] *= i / n
        out[-1 - i] *= i / n
    return out


def tone(freq, secs, amp=0.8):
    return faded([amp * math.sin(2 * math.pi * freq * i / RATE) for i in range(int(RATE * secs))])


def slow(freq, secs, amp, rise=4.0, fall=2.0):
    n = int(RATE * secs)
    out = []
    for i in range(n):
        t = i / RATE
        g = min(1.0, t / rise, (secs - t) / fall)
        out.append(amp * g * math.sin(2 * math.pi * freq * t))
    return out


def noise(secs, amp=0.5, seed=31):
    r = random.Random(seed)
    return faded([amp * (2 * r.random() - 1) for _ in range(int(RATE * secs))])


def main():
    d = sys.argv[1]
    write(f"{d}/tone1k_1s.wav", tone(1000, 1.0))
    write(f"{d}/tone1k_300ms.wav", tone(1000, 0.3))
    write(f"{d}/tone1k_4s.wav", tone(1000, 4.0))
    write(f"{d}/tone220_2s.wav", tone(220, 2.0))
    write(f"{d}/noise_2s.wav", noise(2.0))
    # 120 beats per minute click track, 8 s: a 30 ms 1 kHz burst every 0.5 s
    click = []
    for b in range(16):
        click += tone(1000, 0.03) + [0.0] * int(RATE * 0.47)
    write(f"{d}/clicks120_8s.wav", click)
    # Steady quiet tones with a slow fade-in, so the level rises without a sharp start.
    write(f"{d}/tone1k_quiet_40s.wav", slow(1000, 40.0, 0.25))
    write(f"{d}/tone1k_quiet_25s.wav", slow(1000, 25.0, 0.25))
    # Click ramp: 2 clicks a second, 4 s at each of four rising levels (0.2, 0.3, 0.4, 0.5).
    ramp = []
    for amp in (0.2, 0.3, 0.4, 0.5):
        for b in range(8):
            ramp += tone(1000, 0.03, amp) + [0.0] * int(RATE * 0.47)
    write(f"{d}/clickramp_16s.wav", ramp)
    # One steady tone at two quiet levels: 8 s at 0.15 then 8 s at 0.25, 3 s fade-in.
    two = [(0.15 if i < RATE * 8 else 0.25) * min(1.0, i / (RATE * 3.0), (RATE * 16 - i) / (RATE * 1.0))
           * math.sin(2 * math.pi * 1000 * i / RATE) for i in range(RATE * 16)]
    write(f"{d}/tone1k_two_level_16s.wav", two)
    write(f"{d}/tone1k_quiet_34s.wav", slow(1000, 34.0, 0.25, rise=3.0, fall=1.0))
    # 1 kHz tone whose loudness swings fully up and down 5 times a second, 24 s: gives the lights
    # something that changes continuously, so any pause in the audio loop shows as a flat stretch.
    trem = [0.8 * (0.5 - 0.5 * math.cos(2 * math.pi * 5.0 * i / RATE)) * math.sin(2 * math.pi * 1000 * i / RATE)
            for i in range(RATE * 24)]
    write(f"{d}/tremolo5hz_24s.wav", faded(trem, 50))
    print("wrote 12 files to", d)


if __name__ == "__main__":
    main()
