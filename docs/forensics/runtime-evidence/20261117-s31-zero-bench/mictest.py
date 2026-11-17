#!/usr/bin/env python3
"""Mic check: 4 s quiet, then a 1 kHz tone from the Mac (afplay, system volume untouched) for 4 s.
Prints [AP] max_raw per second for each phase."""
import sys, time, serial, subprocess, wave, struct, math, re, statistics
port = sys.argv[1]
w = wave.open("tone1k.wav", "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100)
w.writeframes(b"".join(struct.pack("<h", int(12000*math.sin(2*math.pi*1000*i/44100))) for i in range(44100*4))); w.close()
s = serial.Serial(port, 115200, timeout=0.1); s.dtr = False; s.rts = False
t0 = time.time(); buf = bytearray(); p = None; marks = []
while time.time() - t0 < 9.5:
    chunk = s.read(4096); now = time.time() - t0
    if chunk: marks.append((now, len(buf))); buf += chunk
    if p is None and now > 4.5: p = subprocess.Popen(["afplay", "tone1k.wav"])
s.close(); p and p.wait()
open("mictest.txt", "wb").write(buf)
text = buf.decode("utf-8", "replace")
def phase(lo, hi):
    a = next((off for t, off in marks if t >= lo), len(buf)); b = next((off for t, off in marks if t >= hi), len(buf))
    seg = buf[a:b].decode("utf-8", "replace")
    return [float(x) for x in re.findall(r"max_raw=(\d+)", seg)]
q, t = phase(0.5, 4.5), phase(5.2, 8.6)
print("quiet max_raw:", q, "median", statistics.median(q) if q else None)
print("tone  max_raw:", t, "median", statistics.median(t) if t else None)
