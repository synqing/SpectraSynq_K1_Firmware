#!/usr/bin/env python3
"""Which physical edge is the firmware's primary / secondary on the S31-Zero bench unit?
One serial session (opening the port resets the chip once). Dims one channel at a time and
measures each edge band of the unit through the A7S III live view (gphoto2, no shutter)."""
import sys, time, re, io, subprocess, statistics, warnings, serial
warnings.simplefilter("ignore")
from PIL import Image, ImageStat
PORT = sys.argv[1]
ROI = {"upper_edge": (190,116,790,150), "lower_edge": (190,198,790,232)}   # movie framing, S31 unit
s = serial.Serial(PORT, 115200, timeout=0.1)
log = bytearray()
def pump(sec):
    t = time.time(); b = bytearray()
    while time.time() - t < sec: b += s.read(4096)
    log.extend(b); return b.decode("utf-8", "replace")
def cmd(c, sec=0.8):
    s.write((c + "\n").encode()); out = pump(sec)
    return "\n".join(l for l in out.splitlines() if l.strip() and not l.startswith("[AP]"))
def shoot(tag):
    g = subprocess.Popen(["gphoto2", "--capture-movie=2s", "--stdout"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    t = time.time(); data = bytearray()
    while g.poll() is None and time.time() - t < 8:
        pump(0.2)
    try: data = g.communicate(timeout=3)[0]
    except Exception: g.kill(); data = b""
    frames = []; i = 0
    while (a := data.find(b"\xff\xd8", i)) >= 0 and (e := data.find(b"\xff\xd9", a)) >= 0: frames.append(data[a:e+2]); i = e + 2
    if frames: open(f"cam/chan_{tag}.jpg", "wb").write(frames[len(frames)//2])
    res = {}
    for k, box in ROI.items():
        v = [ImageStat.Stat(Image.open(io.BytesIO(f)).convert("L").crop(box)).mean[0] for f in frames]
        res[k] = round(statistics.mean(v), 1) if v else None
    print(f"{tag:16} frames={len(frames):3} {res}", flush=True); return res
pump(7)                                    # boot after the open-reset
state = cmd(":show_state", 1.2); sec = cmd(":secondary_status", 1.2)
print("--- show_state\n" + state[:1500]); print("--- secondary_status\n" + sec[:900])
dump = cmd(":dump", 2.5)
m = re.search(r"(?m)^\s*CONFIG\.PHOTONS:\s*([0-9.]+)", dump); m2 = re.search(r"SECONDARY_PHOTONS:\s*([0-9.]+)", sec)
print("photons lines:", [l for l in dump.splitlines() if "PHOTONS" in l][:4])
if not (m and m2): print("ABORT: could not read the original brightness values; nothing changed"); s.close(); sys.exit(2)
p0, s0 = m.group(1), m2.group(1)
print("original photons primary", p0, "secondary", s0)
if "--probe" in sys.argv: s.close(); sys.exit(0)
def lit(tag):
    """Measure while a 1 kHz tone plays, so both channels have sound to show."""
    a = subprocess.Popen(["afplay", "tone1k.wav"]); pump(1.2); r = shoot(tag)
    while a.poll() is None: pump(0.2)
    return r
print(cmd(":secondary_status", 1.0).count("SECONDARY_PHOTONS: 1.0") and "secondary photons 1.0 confirmed")
base = lit("tone_all_on")
cmd(":secondary_photons=0.0"); pump(0.8); a = lit("tone_sec_off")
cmd(f":secondary_photons={s0}"); cmd(":photons=0.0"); pump(0.8); b = lit("tone_pri_low")
cmd(f":photons={p0}"); pump(0.8); r = lit("tone_restored")
print("final:", [l for l in cmd(":secondary_status", 1.0).splitlines() if "PHOTONS" in l], [l for l in cmd(":dump", 2.5).splitlines() if "CONFIG.PHOTONS" in l])
s.close(); open("chanid-serial.txt", "wb").write(log)
