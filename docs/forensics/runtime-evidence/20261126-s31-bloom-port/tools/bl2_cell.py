#!/opt/homebrew/bin/python3.14
"""One measurement cell through the continuous logger (bl_logd.py owns the port; this never opens it).

    bl2_cell.py --run RUNDIR --name NAME --mode N --seconds S [--play FILE] [--ref 22.5] [--fix 3]
                [--camera] [--room-mic] [--every 7] [--want-volume 38]

Per cell it sends, every time: set_mode, secondary_mode, palette colour + colour shift + mirror on both edges,
bloom_ref and bloom_fix (both are RAM only, so they are sent AND read back from the unit's reply), then records
every hop (:hoplog) and the bytes sent to both LED edges (:rtrace). Sound is one afplay started here and stopped
here; the cell refuses to start while any afplay is running. The Mac volume is read, never changed.

The cell's slice of the continuous log is copied to RUNDIR/NAME/serial.log with times relative to the cell start,
in the layout bl_parse.py reads. cell.json holds the validity verdict:
  VOID if: a traced frame is in another mode; the reference the unit reports is not the one asked for; the volume
  is not --want-volume before or after (music cells); the unit restarted (boot text in the slice, the port
  dropped, or the unit clock ran backwards); a dump is incomplete.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
CAMREC = "/Users/spectrasynq/SB-MainRPL/tools/camera/camrec"
MACREC = "/Users/spectrasynq/SB-MainRPL/_scratch/20261116-lag-resolution/takeover/macrec"
BOOT = re.compile(r"BOOT_LOOP_GUARD|ESP-ROM|rst:|Guru Meditation|abort\(\)|Rebooting|#PORT-ERROR|#PORT-REOPEN|#PORT-OPEN ")


def volume():
    return int(subprocess.run(["osascript", "-e", "output volume of (get volume settings)"],
                              capture_output=True, text=True).stdout.strip())


def route():
    return subprocess.run(["/opt/homebrew/bin/SwitchAudioSource", "-c", "-t", "output"],
                          capture_output=True, text=True).stdout.strip()


def afplay_running():
    return subprocess.run(["pgrep", "-x", "afplay"], capture_output=True).returncode == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--mode", type=int, required=True)
    ap.add_argument("--seconds", type=int, required=True)
    ap.add_argument("--play")
    ap.add_argument("--ref", type=float, default=22.5)
    ap.add_argument("--fix", type=int, default=3)
    ap.add_argument("--camera", action="store_true")
    ap.add_argument("--room-mic", action="store_true")
    ap.add_argument("--every", type=int, default=7)
    ap.add_argument("--want-volume", type=int, default=None)
    ap.add_argument("--crop", type=int, nargs=2, default=[656, 1264])
    a = ap.parse_args()
    out = os.path.join(a.run, a.name)
    if os.path.exists(out):
        sys.exit(f"ABORT: {out} exists")
    cmds = os.path.join(a.run, "cmds.txt")
    full = os.path.join(a.run, "serial-full.log")
    if subprocess.run(["pgrep", "-f", "bl_logd.py"], capture_output=True).returncode != 0:
        sys.exit("ABORT: the logger (bl_logd.py) is not running")
    if a.play and afplay_running():
        sys.exit("ABORT: an afplay is already running; one playback at a time")
    os.makedirs(out)
    log_pos = os.path.getsize(full)
    t0 = time.time()

    def send(line):
        with open(cmds, "a") as f:
            f.write(line + "\n")

    def seen(text, since_pos):
        with open(full, errors="replace") as f:
            f.seek(since_pos)
            return text in f.read()

    def wait_for(text, timeout, since_pos):
        end = time.time() + timeout
        while time.time() < end:
            if seen(text, since_pos):
                return True
            time.sleep(0.25)
        return False

    v0, r0 = volume(), route()
    send(f"#MARK cell {a.name} start volume={v0}")
    for c in (":ap_stream=on", f":set_mode={a.mode}", f":secondary_mode={a.mode}", ":palette_mode=1", ":auto_color_shift=1",
              ":mirror_enabled=1", ":secondary_palette_mode=1", ":secondary_auto_color_shift=1",
              f":bloom_ref={a.ref:g}", f":bloom_fix={a.fix}", ":hoplog_status"):
        send(c)
        time.sleep(0.3)
    time.sleep(1.5)
    win = a.seconds + 2
    cam = mic = play = None
    if a.camera:
        cam = subprocess.Popen([CAMREC, "Pocket", str(win + 5), os.path.join(out, "movie.mjpg"), "--crop",
                                str(a.crop[0]), str(a.crop[1]), "--quality", "0.7"],
                               stdout=open(os.path.join(out, "camrec.log"), "w"), stderr=subprocess.STDOUT)
    if a.room_mic:
        mic = subprocess.Popen([MACREC, os.path.join(out, "room.wav"), str(win + 5)],
                               stdout=open(os.path.join(out, "macrec.out"), "w"), stderr=subprocess.STDOUT)
    if cam or mic:
        time.sleep(1.5)
    send("#MARK arm")
    send(f":hoplog_arm={win}")
    time.sleep(0.15)
    send(f":rtrace_arm={win},{a.every}")
    time.sleep(0.85)
    t_play = time.time()
    if a.play:
        play = subprocess.Popen(["afplay", "-t", str(a.seconds), a.play])
        send(f"#PLAY {os.path.basename(a.play)}")
    else:
        send("#MARK no-playback")
    try:
        while time.time() < t_play + win + 0.6:
            time.sleep(0.25)
    finally:
        if play and play.poll() is None:
            play.terminate()
    v1 = volume()
    send(":hoplog_status"); time.sleep(0.2)
    send(":rtrace_status=1"); time.sleep(0.2)
    send(":ap_stream=off"); time.sleep(0.3)
    p = os.path.getsize(full)
    send(":hoplog_dump=1")
    hop_ok = wait_for("[HOPLOG-END]", 60, p)
    p = os.path.getsize(full)
    send(":rtrace_dump=1")
    tr_ok = wait_for("[RTRACE-END]", 300, p)
    send(":ap_stream=on"); time.sleep(0.3)
    send(f"#MARK cell {a.name} end")
    time.sleep(0.6)
    for pr in (cam, mic):
        if pr:
            try:
                pr.wait(timeout=30)
            except subprocess.TimeoutExpired:
                pr.kill()
    # copy this cell's slice of the continuous log, times relative to the cell start
    boot = []
    with open(full, errors="replace") as f, open(os.path.join(out, "serial.log"), "w") as o:
        f.seek(log_pos)
        for line in f:
            ts, _, txt = line.rstrip("\n").partition("\t")
            try:
                rel = float(ts) - t0
            except ValueError:
                continue
            o.write(f"{rel:9.3f}\t{txt}\n")
            if BOOT.search(txt):
                boot.append(txt[:120])
    json.dump({"start_epoch": t0, "start_local": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0))},
              open(os.path.join(out, "session.json"), "w"))
    import bl_parse as P
    why = []
    rec = {"name": a.name, "mode": a.mode, "ref_asked": a.ref, "fix": a.fix, "play": a.play, "seconds": a.seconds,
           "volume_before": v0, "volume_after": v1, "route": r0, "started_epoch": t0,
           "started_local": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0)), "t_play": t_play - t0}
    try:
        h = P.hoplog(out); r = P.rtrace(out)
        modes = sorted(set(r["mode"].tolist()))
        refline = [l for l in P.lines(out, "[BLOOMREF]")]
        rec.update(traced_modes=modes, hop_ref=h["ref"], hops=int(len(h["rms"])), hops_complete=bool(h["complete"]),
                   frames=int(len(r["frames"])), frames_complete=bool(r["complete"]), bloomref_reply=refline[-1:] ,
                   unit_ms=[int(h["hdr"]["start_ms"]), int(h["hdr"]["end_ms"])],
                   bloomfix_reply=P.lines(out, "[BLOOMFIX]")[-1:])
        if modes != [a.mode]: why.append(f"traced modes {modes}, wanted {a.mode}")
        if abs(h["ref"] - a.ref) > 0.005: why.append(f"reference read back {h['ref']}, wanted {a.ref}")
        if not (h["complete"] and r["complete"] and hop_ok and tr_ok): why.append("a dump is incomplete")
        if int(h["hdr"]["end_ms"]) < int(h["hdr"]["start_ms"]): why.append("unit clock ran backwards")
    except SystemExit as e:
        why.append(f"dump missing: {e}")
    if boot: why.append(f"boot or port event during the cell: {boot[:3]}")
    if a.want_volume is not None and (v0 != a.want_volume or v1 != a.want_volume):
        why.append(f"volume {v0}->{v1}, wanted {a.want_volume}")
    rec["valid"] = not why
    rec["void_reasons"] = why
    json.dump(rec, open(os.path.join(out, "cell.json"), "w"), indent=1)
    print(json.dumps({k: rec.get(k) for k in ("name", "valid", "void_reasons", "traced_modes", "hop_ref", "volume_before",
                                              "volume_after", "hops", "frames", "unit_ms")}))
    sys.exit(0 if rec["valid"] else 4)


if __name__ == "__main__":
    main()
