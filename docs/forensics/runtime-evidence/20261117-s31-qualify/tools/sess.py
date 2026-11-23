#!/usr/bin/env python3
"""One-session bench runner for the bare ESP32-S31-Zero (K1 bench unit).

Opening the USB serial port resets the chip, so each measurement is ONE run of this
script: it opens the port once, logs every line with a host time stamp, sends typed
':' commands at planned times, plays planned sounds through the Mac speakers at the
set volume, and (optionally) records one gphoto2 live-view session with a host time
stamp per frame. No shutter, nothing written to the camera card.

    python3 sess.py --plan plan.json --out <folder>
    python3 sess.py --resolve-only            # print the port for the unit's MAC

Plan (JSON):
  {"seconds": 150,
   "camera": {"start": 20, "seconds": 120},            # optional
   "actions": [{"t": 8,  "cmd": ":build"},
               {"t": 30, "play": "tone1k_1s.wav"},      # path relative to the plan file
               {"t": 40, "mark": "quiet-start"}]}

Safety rules built in:
  - the port is found from the unit's USB serial number (its MAC); any other count than
    exactly one match aborts before anything is opened;
  - every command must start with ':' and be lower-case printable ASCII (bare bytes are
    hotkeys on this firmware; upper-case N and Y belong to the calibration arm);
  - calibration, erase, reset and save commands are refused unless named in --allow;
  - the camera is used only when the other bench session's lock file is absent and no
    gphoto2 process is running; this script's own lock file is removed on exit;
  - playback is refused while another afplay is running, and any sound this script
    started is stopped on exit.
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
PEER_CAMERA_LOCK = "/Users/spectrasynq/SB-MainRPL/camera/LOCK"
REFUSED = {"start_noise_cal", "clear_noise_cal", "factory_reset", "restore_defaults", "reset",
           "save_show", "bootloop_inject", "pd_nvm_write", "tune_save", "slot_save", "look_clear",
           "look_load", "identify"}


def port_for_mac(mac):
    hits = [p.device for p in serial.tools.list_ports.comports()
            if (p.serial_number or "").upper() == mac.upper() and "/cu." in p.device]
    if len(hits) != 1:
        sys.exit(f"ABORT: expected exactly one serial port with USB serial {mac}, found {hits}")
    return hits[0]


def check_cmd(cmd, allow):
    if not re.fullmatch(r":[a-z0-9_]+(=[a-z0-9_.,\-]+)?", cmd):
        sys.exit(f"ABORT: command {cmd!r} is not a lower-case typed ':' command")
    name = cmd[1:].split("=")[0]
    if name in REFUSED and name not in allow:
        sys.exit(f"ABORT: command {name} is refused without --allow {name}")


def running(name):
    return subprocess.run(["pgrep", "-x", name], capture_output=True).returncode == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan")
    ap.add_argument("--out")
    ap.add_argument("--mac", default=MAC)
    ap.add_argument("--allow", action="append", default=[])
    ap.add_argument("--resolve-only", action="store_true")
    ap.add_argument("--sounds", help="folder holding the plan's sound files (made by mktones.py)")
    ap.add_argument("--captain-said-room-is-quiet", action="store_true",
                    help="allow the two noise-calibration hotkeys (N then Y). Pass ONLY after the Captain has said, "
                         "in this session, that the room is quiet")
    ap.add_argument("--no-serial", action="store_true",
                    help="do not open the serial port at all (camera and sound only); the plan may hold no commands")
    ap.add_argument("--camera-lock", default=None, help="this session's camera lock file")
    a = ap.parse_args()

    port = None if a.no_serial else port_for_mac(a.mac)
    if a.resolve_only:
        print(port)
        return
    plan_dir = os.path.abspath(a.sounds) if a.sounds else os.path.dirname(os.path.abspath(a.plan))
    plan = json.load(open(a.plan))
    actions = sorted(plan.get("actions", []), key=lambda x: x["t"])
    for act in actions:
        if "cmd" in act:
            if a.no_serial:
                sys.exit("ABORT: a --no-serial plan cannot send commands")
            check_cmd(act["cmd"], a.allow)
        if "hotkey" in act:
            if act["hotkey"] in ("p", "P") and not a.no_serial:
                continue    # mood up / down (23 Nov 2026, VP fix lane: proves 'P' is no longer swallowed)
            if act["hotkey"] not in ("N", "Y") or not a.captain_said_room_is_quiet or a.no_serial:
                sys.exit("ABORT: calibration hotkeys need --captain-said-room-is-quiet (the Captain's own go)")
        if "play" in act and not os.path.exists(os.path.join(plan_dir, act["play"])):
            sys.exit(f"ABORT: sound file missing: {act['play']}")
    cam = plan.get("camera")
    os.makedirs(a.out, exist_ok=True)

    if any("play" in x for x in actions) and running("afplay"):
        sys.exit("ABORT: another afplay is running; one owner of room sound at a time")
    lock = None
    if cam:
        if os.path.exists(PEER_CAMERA_LOCK) or running("gphoto2"):
            sys.exit("ABORT: the camera is in use by another session")
        lock = a.camera_lock or os.path.join(a.out, "CAMERA.LOCK")
        open(lock, "w").write(f"{time.strftime('%H:%M:%S')} for {cam['seconds']} s by s31-qualify\n")

    stop = threading.Event()
    t0 = time.time()
    rel = lambda: time.time() - t0
    events = []
    sounds = []
    s = None if a.no_serial else serial.Serial(port, 115200, timeout=0.05)
    raw = open(os.path.join(a.out, "serial.raw"), "wb")
    log = open(os.path.join(a.out, "serial.log"), "w")

    tail = [b""]                      # recent serial text, for wait_for

    def seen_text():
        return tail[0].decode("utf-8", "replace")

    def reader():
        buf = b""
        while s is not None and not stop.is_set():
            try:
                d = s.read(4096)
            except Exception as e:      # port vanished (chip restart or cable)
                log.write(f"{rel():9.3f}\t#PORT-ERROR {e}\n")
                break
            if not d:
                continue
            raw.write(d)
            tail[0] = (tail[0] + d)[-4096:]
            buf += d
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                log.write(f"{rel():9.3f}\t{line.decode('utf-8', 'replace').rstrip()}\n")
        log.flush()

    frames = []

    def camera_uvc():
        # 23 Nov 2026: DJI Osmo Pocket 3 (USB webcam) replaces the Sony on the bench. ffmpeg avfoundation opens it
        # but receives no frames, so a native AVCaptureSession recorder (camrec) writes concatenated JPEG frames and
        # a host-arrival time per frame; they are re-indexed here in this session's clock.
        time.sleep(max(0.0, cam["start"] - rel()))
        movie = os.path.join(a.out, "movie.mjpg")
        argv = [cam["recorder"], cam["device"], str(cam["seconds"]), movie]
        if cam.get("crop"):
            argv += ["--crop", str(cam["crop"][0]), str(cam["crop"][1])]
        if cam.get("quality"):
            argv += ["--quality", str(cam["quality"])]
        events.append({"t": round(rel(), 3), "camera": "start", "device": cam["device"]})
        r = subprocess.run(argv, capture_output=True, text=True, timeout=cam["seconds"] + 30)
        open(os.path.join(a.out, "camrec.log"), "w").write(r.stdout + r.stderr)
        off = 0
        with open(movie + ".times.csv") as f:
            next(f)
            for line in f:
                _, arrival, nbytes = line.strip().split(",")
                frames.append({"t": round(float(arrival) - t0, 3), "off": off, "len": int(nbytes)})
                off += int(nbytes)
        events.append({"t": round(rel(), 3), "camera": "end", "frames": len(frames), "recorder_rc": r.returncode})

    def camera():
        if cam.get("device"):
            return camera_uvc()
        time.sleep(max(0.0, cam["start"] - rel()))
        err = open(os.path.join(a.out, "gphoto2.err"), "wb")
        # 22 Nov 2026: macOS restarts ptpcamerad after every gphoto2 session and it re-claims the Sony,
        # so this capture got 0 frames ("Could not claim the USB device"). End only that Apple daemon,
        # by process number after checking its program path (same rule as SB-MainRPL/camera/cam.sh).
        for pid in subprocess.run(["pgrep", "-x", "ptpcamerad"], capture_output=True, text=True).stdout.split():
            if subprocess.run(["ps", "-o", "comm=", "-p", pid], capture_output=True, text=True).stdout.strip() \
                    == "/usr/libexec/ptpcamerad":
                subprocess.run(["kill", "-9", pid])
        g = subprocess.Popen(["gphoto2", f"--capture-movie={int(cam['seconds'])}s", "--stdout"],
                             stdout=subprocess.PIPE, stderr=err)
        events.append({"t": round(rel(), 3), "camera": "start"})
        out = open(os.path.join(a.out, "movie.mjpg"), "wb")
        buf = b""
        off = 0
        deadline = time.time() + cam["seconds"] + 12
        while time.time() < deadline:
            d = os.read(g.stdout.fileno(), 65536)
            if not d:
                break
            buf += d
            while True:
                i = buf.find(b"\xff\xd8")
                j = buf.find(b"\xff\xd9", i + 2) if i >= 0 else -1
                if i < 0 or j < 0:
                    break
                fr = buf[i:j + 2]
                out.write(fr)
                frames.append({"t": round(rel(), 3), "off": off, "len": len(fr)})
                off += len(fr)
                buf = buf[j + 2:]
        if g.poll() is None:
            g.kill()
            events.append({"t": round(rel(), 3), "camera": "killed after deadline"})
        out.close()
        events.append({"t": round(rel(), 3), "camera": "end", "frames": len(frames)})

    threads = [threading.Thread(target=reader, daemon=True)]
    if cam:
        threads.append(threading.Thread(target=camera, daemon=True))
    for th in threads:
        th.start()
    try:
        for act in actions:
            time.sleep(max(0.0, act["t"] - rel()))
            if "cmd" in act:
                s.write((act["cmd"] + "\n").encode())
                events.append({"t": round(rel(), 3), "cmd": act["cmd"]})
                log.write(f"{rel():9.3f}\t#CMD {act['cmd']}\n")
            elif "hotkey" in act:
                s.write(act["hotkey"].encode())
                events.append({"t": round(rel(), 3), "hotkey": act["hotkey"]})
                log.write(f"{rel():9.3f}\t#HOTKEY {act['hotkey']}\n")
            elif "require_quiet" in act:
                # Stop the plan unless every [AP] line of the last few seconds shows a quiet room.
                import re as _re
                limit = act["require_quiet"]
                vals = [int(v) for v in _re.findall(r"max_raw=(\d+)", seen_text())]
                recent = vals[-int(act.get("lines", 5)):]
                ok = len(recent) >= 3 and max(recent) < limit and not running("afplay")
                events.append({"t": round(rel(), 3), "require_quiet": limit, "recent_max_raw": recent, "ok": ok})
                log.write(f"{rel():9.3f}\t#REQUIRE-QUIET limit={limit} recent={recent} ok={int(ok)}\n")
                if not ok:
                    log.write(f"{rel():9.3f}\t#ABORTED the room is not quiet enough; nothing further sent\n")
                    break
            elif "play" in act:
                sounds.append(subprocess.Popen(["afplay", os.path.join(plan_dir, act["play"])]))
                events.append({"t": round(rel(), 3), "play": act["play"]})
                log.write(f"{rel():9.3f}\t#PLAY {act['play']}\n")
            elif "mark" in act:
                events.append({"t": round(rel(), 3), "mark": act["mark"]})
                log.write(f"{rel():9.3f}\t#MARK {act['mark']}\n")
            elif "wait_for" in act:
                # Hold the plan until the unit prints a line containing this text (a long
                # dump must finish before the next command is sent), or the time limit passes.
                limit = time.time() + act.get("timeout", 120)
                while act["wait_for"] not in seen_text() and time.time() < limit:
                    time.sleep(0.2)
                got = act["wait_for"] in seen_text()
                events.append({"t": round(rel(), 3), "wait_for": act["wait_for"], "seen": got})
                log.write(f"{rel():9.3f}\t#WAIT {act['wait_for']} seen={int(got)}\n")
                shift = rel() - act["t"]            # later actions keep their spacing
                for later in actions:
                    if later["t"] > act["t"]:
                        later["t"] += shift
                plan["seconds"] += shift
        time.sleep(max(0.0, plan["seconds"] - rel()))
        if cam:
            threads[1].join(timeout=20)
    finally:
        for p in sounds:
            if p.poll() is None:
                p.terminate()
        stop.set()
        threads[0].join(timeout=2)
        if s is not None:
            s.close()
        raw.close()
        log.close()
        if lock and os.path.exists(lock):
            os.remove(lock)
        json.dump({"port": port, "mac": a.mac, "start_epoch": t0,
                   "start_local": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0)),
                   "events": events, "frames": frames},
                  open(os.path.join(a.out, "session.json"), "w"))
    print(f"done: {a.out} serial_lines={sum(1 for _ in open(os.path.join(a.out, 'serial.log')))} "
          f"camera_frames={len(frames)}")


if __name__ == "__main__":
    main()
