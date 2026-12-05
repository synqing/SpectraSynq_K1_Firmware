#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""Log the K1-FE-S31-Gx G02 board's USB serial for a set time, across restarts, with host time stamps.

    longrun.py --seconds 660 --out <folder> [--restart-at 2] [--cmd T=:fe_status ...] [--every 60=:fe_status]

- The port is found from the USB serial number (the MAC, 1c:29:04:d0:af:fa); the spare K1's
  controller (f0:f5:bd:75:a7:f8) is never opened. If the port vanishes (chip restart) the
  logger waits for it and reopens it, and writes '#PORT-LOST' / '#PORT-BACK' lines.
- --restart-at T: at T seconds, restart the chip the same way the flash did, without writing
  anything: esptool --before default-reset --after watchdog-reset read-mac (download mode,
  read the MAC, watchdog reset into the app). Its output goes to esptool-restart.log.
- Commands must be lower-case typed ':' commands (bare bytes are hotkeys on this firmware);
  calibration, erase, save, reset and factory commands are refused.
Writes serial.log (host seconds, tab, line), serial.raw, session.json.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time

import serial
import serial.tools.list_ports

MAC = "1C:29:04:D0:AF:FA"
REFUSED_MAC = "F0:F5:BD:75:A7:F8"
ESPTOOL = os.path.expanduser("~/.espressif/python_env/idf6.1_py3.13_env/bin/esptool")
REFUSED_CMDS = {"start_noise_cal", "clear_noise_cal", "factory_reset", "restore_defaults", "reset",
                "save_show", "save_config", "bootloop_inject", "pd_nvm_write", "tune_save", "slot_save",
                "look_clear", "look_load", "identify"}


def port_for_mac():
    hits = [p.device for p in serial.tools.list_ports.comports()
            if (p.serial_number or "").upper() == MAC and "/cu." in p.device]
    return hits[0] if len(hits) == 1 else None


def check_cmd(cmd):
    if not re.fullmatch(r":[a-z0-9_]+(=[a-z0-9_.,\-]+)?", cmd):
        sys.exit(f"ABORT: {cmd!r} is not a lower-case typed ':' command")
    if cmd[1:].split("=")[0] in REFUSED_CMDS:
        sys.exit(f"ABORT: {cmd!r} is refused by this logger")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--restart-at", type=float, default=None)
    ap.add_argument("--cmd", action="append", default=[], help="T=:command")
    ap.add_argument("--every", action="append", default=[], help="PERIOD=:command")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    plan = []
    for c in a.cmd:
        t, cmd = c.split("=", 1)
        check_cmd(cmd)
        plan.append((float(t), cmd))
    for c in a.every:
        p, cmd = c.split("=", 1)
        check_cmd(cmd)
        t = float(p)
        while t < a.seconds:
            plan.append((t, cmd))
            t += float(p)
    plan.sort()

    t0 = time.time()
    rel = lambda: time.time() - t0  # noqa: E731
    log = open(os.path.join(a.out, "serial.log"), "w")
    raw = open(os.path.join(a.out, "serial.raw"), "wb")
    lock = threading.Lock()
    state = {"s": None, "lost": 0, "back": 0, "paused": False}
    stop = threading.Event()

    def note(text):
        with lock:
            log.write(f"{rel():9.3f}\t{text}\n")
            log.flush()

    def reader():
        buf = b""
        while not stop.is_set():
            if state["paused"]:  # esptool owns the port during a restart
                time.sleep(0.02)
                continue
            s = state["s"]
            if s is None:
                port = port_for_mac()
                if port is None:
                    time.sleep(0.02)
                    continue
                try:
                    s = serial.Serial(port, 115200, timeout=0.05)
                except Exception as e:  # noqa: BLE001
                    time.sleep(0.05)
                    continue
                state["s"] = s
                state["back"] += 1
                note(f"#PORT-OPEN {port}")
            try:
                # Read what is waiting, or block for one byte: each line is stamped when its bytes
                # arrive, not up to 50 ms later in a batch (press timing needs ms stamps, 5 Dec 2026).
                d = s.read(s.in_waiting or 1)
            except Exception as e:  # noqa: BLE001
                note(f"#PORT-LOST {e}")
                state["lost"] += 1
                try:
                    s.close()
                except Exception:  # noqa: BLE001
                    pass
                state["s"] = None
                buf = b""
                continue
            if not d:
                continue
            raw.write(d)
            buf += d
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                note(line.decode("utf-8", "replace").rstrip())

    th = threading.Thread(target=reader, daemon=True)
    th.start()
    restart_done = False
    for t, cmd in plan + [(a.seconds, None)]:
        while rel() < t:
            if a.restart_at is not None and not restart_done and rel() >= a.restart_at:
                restart_done = True
                state["paused"] = True
                time.sleep(0.2)  # let the reader leave its read() before the port is closed
                s = state["s"]
                state["s"] = None
                if s is not None:
                    s.close()
                port = port_for_mac()
                note(f"#RESTART esptool read-mac + watchdog reset on {port}")
                r = subprocess.run([ESPTOOL, "--chip", "esp32s31", "--port", port, "--before", "default-reset",
                                    "--after", "watchdog-reset", "read-mac"], capture_output=True, text=True)
                open(os.path.join(a.out, "esptool-restart.log"), "w").write(r.stdout + r.stderr)
                note(f"#RESTART esptool exit {r.returncode}")
                state["paused"] = False
            time.sleep(0.01)
        if cmd is None:
            break
        s = state["s"]
        if s is None:
            note(f"#CMD-SKIPPED {cmd} (port not open)")
            continue
        try:
            s.write((cmd + "\n").encode())
            note(f"#CMD {cmd}")
        except Exception as e:  # noqa: BLE001
            note(f"#CMD-FAILED {cmd} {e}")
    stop.set()
    th.join(timeout=2)
    if state["s"] is not None:
        state["s"].close()
    json.dump({"seconds": a.seconds, "restart_at": a.restart_at, "plan": plan, "port_lost": state["lost"],
               "port_opened": state["back"], "started": time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime(t0))},
              open(os.path.join(a.out, "session.json"), "w"), indent=1)
    print(f"done: {a.out} lost={state['lost']} opened={state['back']}")


if __name__ == "__main__":
    main()
