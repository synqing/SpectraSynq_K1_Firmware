#!/opt/homebrew/bin/python3.14
"""Continuous serial logger for the bench S31-Zero (MAC 1c:29:04:d0:af:fa). One owner of the port for a whole run.

    bl_logd.py --full FULL.log --watch WATCH.log --cmds CMDS.txt [--stop STOPFILE]

- Finds the port from the unit's USB serial number (its MAC); exactly one match or it waits and retries.
- Opens it ONCE and keeps it. Every line is written to FULL.log as "<unix seconds>\t<line>".
- WATCH.log gets every line except the bulk dump lines (F, / H, / M, hex): boot text, replies, [AP] lines
  (cut to 220 characters), port errors and re-opens. It is the restart watch: a boot shows as
  BOOT_LOOP_GUARD / reset-reason text with its host time.
- New lines appended to CMDS.txt are sent to the unit at once. A line starting with '#' is not sent; it is
  written into both logs as a mark. Only lower-case typed ':' commands are sent; calibration, reset, erase and
  save commands are refused.
- If the port disappears it logs #PORT-ERROR and re-opens it when the unit is back (#PORT-REOPEN).
- Stops when STOPFILE exists.
"""
import argparse
import os
import re
import sys
import time

import serial
import serial.tools.list_ports

MAC = "1C:29:04:D0:AF:FA"
REFUSED = {"start_noise_cal", "clear_noise_cal", "factory_reset", "restore_defaults", "reset", "save_show",
           "bootloop_inject", "pd_nvm_write", "tune_save", "slot_save", "look_clear", "look_load", "identify"}
BULK = re.compile(r"^(F,\d|H,\d|M,\d)")


def port_for_mac():
    hits = [p.device for p in serial.tools.list_ports.comports()
            if (p.serial_number or "").upper() == MAC and "/cu." in p.device]
    return hits[0] if len(hits) == 1 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", required=True)
    ap.add_argument("--watch", required=True)
    ap.add_argument("--cmds", required=True)
    ap.add_argument("--stop", default=None)
    a = ap.parse_args()
    stop = a.stop or (a.cmds + ".STOP")
    open(a.cmds, "a").close()
    full = open(a.full, "a", buffering=1)
    watch = open(a.watch, "a", buffering=1)

    def note(txt, t=None):
        t = time.time() if t is None else t
        full.write(f"{t:.3f}\t{txt}\n")
        if not BULK.match(txt):
            watch.write(f"{t:.3f}\t{time.strftime('%H:%M:%S', time.localtime(t))}\t{txt[:220]}\n")

    cmd_pos = os.path.getsize(a.cmds)      # only commands appended after start are sent
    s = None
    buf = b""
    pending = ""
    note(f"#LOGD-START pid={os.getpid()}")
    while not os.path.exists(stop):
        if s is None:
            port = port_for_mac()
            if port is None:
                time.sleep(0.5)
                continue
            try:
                s = serial.Serial(port, 115200, timeout=0.02)
                note(f"#PORT-OPEN {port}")
            except Exception as e:
                note(f"#PORT-OPEN-FAIL {e}")
                s = None
                time.sleep(1.0)
                continue
        try:
            d = s.read(8192)
        except Exception as e:
            note(f"#PORT-ERROR {e}")
            try:
                s.close()
            except Exception:
                pass
            s = None
            buf = b""
            continue
        if d:
            buf += d
            t = time.time()
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                note(line.decode("utf-8", "replace").rstrip(), t)
        size = os.path.getsize(a.cmds)
        if size > cmd_pos:
            with open(a.cmds) as f:
                f.seek(cmd_pos)
                pending += f.read()
                cmd_pos = f.tell()
            while "\n" in pending:
                c, pending = pending.split("\n", 1)
                c = c.strip()
                if not c:
                    continue
                if c.startswith("#"):
                    note(c)
                    continue
                name = c[1:].split("=")[0]
                if not re.fullmatch(r":[a-z0-9_]+(=[A-Za-z0-9_.,\-]+)?", c) or name in REFUSED:
                    note(f"#REFUSED {c}")
                    continue
                try:
                    s.write((c + "\n").encode())
                    note(f"#CMD {c}")
                except Exception as e:
                    note(f"#CMD-FAIL {c} {e}")
    note("#LOGD-STOP")
    if s is not None:
        s.close()


if __name__ == "__main__":
    main()
