#!/usr/bin/env python3
"""Reset the chip over USB Serial/JTAG (RTS pulse) and capture the boot log."""
import sys, time, serial
port, secs, out = sys.argv[1], float(sys.argv[2]), sys.argv[3]
s = serial.Serial(port, 115200, timeout=0.1)
s.dtr = False; s.rts = True; time.sleep(0.1); s.rts = False
t0 = time.time(); buf = bytearray()
while time.time() - t0 < secs:
    buf += s.read(4096)
s.close(); open(out, "wb").write(buf)
sys.stdout.write(buf.decode("utf-8", "replace"))
