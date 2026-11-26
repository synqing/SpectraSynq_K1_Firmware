#!/opt/homebrew/bin/python3.14
"""One measurement cell on the bench S31-Zero (MAC 1c:29:04:d0:af:fa), image k1_s31_zero_bench_bloomlab.

One cell = one sess.py session (opening the port restarts the unit, so the RAM-only switches bloom_ref and
bloom_fix are sent inside the session and are gone again after it). Records: every hop's raw-count RMS and
silence gate (:hoplog), the bytes sent to both LED edges (:rtrace, every Nth frame), optionally the camera and
the planned sound. The Mac volume is read and written into the record; it is never changed.

    bl_cell.py --out DIR --seconds 60 [--play FILE.wav] [--set-mode N] [--ref COUNTS] [--fix N]
               [--camera] [--every 6] [--dump] [--settle 0]
"""
import argparse
import json
import os
import subprocess
import sys
import time

REPO = "/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench"
SESS = f"{REPO}/docs/forensics/runtime-evidence/20261117-s31-qualify/tools/sess.py"
CAMREC = "/Users/spectrasynq/SB-MainRPL/tools/camera/camrec"
MACREC = "/Users/spectrasynq/SB-MainRPL/_scratch/20261116-lag-resolution/takeover/macrec"
PY = "/opt/homebrew/bin/python3.14"


def volume():
    return int(subprocess.run(["osascript", "-e", "output volume of (get volume settings)"],
                              capture_output=True, text=True).stdout.strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--seconds", type=int, required=True, help="length of the recorded window (music or room)")
    ap.add_argument("--play", help="sound file (absolute path); absent = no playback")
    ap.add_argument("--set-mode", type=int, help="send :set_mode=N (this is saved by the unit)")
    ap.add_argument("--ref", type=float, default=128.0, help=":bloom_ref (RAM only); always sent")
    ap.add_argument("--fix", type=int, default=3, help=":bloom_fix (RAM only); always sent")
    ap.add_argument("--camera", action="store_true")
    ap.add_argument("--room-mic", action="store_true", help="record the MacBook microphone beside the cell")
    ap.add_argument("--every", type=int, default=6, help="render trace keeps every Nth frame")
    ap.add_argument("--dump", action="store_true", help="also record :dump and :secondary_status")
    ap.add_argument("--settle", type=float, default=0.0, help="extra wait after the settings commands")
    ap.add_argument("--crop", type=int, nargs=2, default=None)
    ap.add_argument("--sec-mode", type=int, help="send :secondary_mode=N (not saved by the unit)")
    ap.add_argument("--fe-look", action="store_true",
                    help="palette colour + automatic colour shift on both edges (primary ones are saved by the unit)")
    ap.add_argument("--prism", type=float, help="send :prism_count=X (this is saved by the unit)")
    a = ap.parse_args()
    if os.path.exists(a.out):
        sys.exit(f"ABORT: {a.out} exists")
    os.makedirs(a.out)

    acts = [{"t": 6.0, "cmd": ":build"}]
    t = 6.4
    if a.dump:
        acts += [{"t": t, "cmd": ":dump"}, {"t": t + 1.0, "cmd": ":secondary_status"}]
        t += 2.0
    if a.set_mode is not None:
        acts.append({"t": t, "cmd": f":set_mode={a.set_mode}"}); t += 0.4
    if a.sec_mode is not None:
        acts.append({"t": t, "cmd": f":secondary_mode={a.sec_mode}"}); t += 0.4
    if a.prism is not None:
        acts.append({"t": t, "cmd": f":prism_count={a.prism:g}"}); t += 0.4
        acts.append({"t": t, "cmd": f":secondary_prism_count={a.prism:g}"}); t += 0.4
    if a.fe_look:
        for c in (":palette_mode=1", ":auto_color_shift=1", ":mirror_enabled=1", ":secondary_palette_mode=1",
                  ":secondary_auto_color_shift=1"):
            acts.append({"t": t, "cmd": c}); t += 0.35
    # The unit does not always restart when the port opens, so the RAM switches are ALWAYS sent.
    acts.append({"t": t, "cmd": f":bloom_ref={a.ref:g}"}); t += 0.4
    acts.append({"t": t, "cmd": f":bloom_fix={a.fix}"}); t += 0.4
    t += 0.6 + a.settle
    win = a.seconds + 2
    cam_start = t
    acts += [{"t": t, "mark": "arm"}, {"t": t, "cmd": f":hoplog_arm={win}"},
             {"t": t + 0.15, "cmd": f":rtrace_arm={win},{a.every}"}]
    t_play = t + 1.0
    if a.play:
        folder, name = os.path.split(os.path.abspath(a.play))
        acts.append({"t": t_play, "play": name})
    else:
        folder = None
        acts.append({"t": t_play, "mark": "no-playback"})
    end = t + win + 0.8
    acts += [{"t": end, "cmd": ":hoplog_status"}, {"t": end + 0.2, "cmd": ":rtrace_status=1"},
             {"t": end + 0.35, "cmd": ":ap_stream=off"},     # no stream lines inside the dumps
             {"t": end + 0.5, "cmd": ":hoplog_dump=1"},
             {"t": end + 1.5, "wait_for": "[HOPLOG-END]", "timeout": 60},
             {"t": end + 2.0, "cmd": ":rtrace_dump=1"},
             {"t": end + 3.0, "wait_for": "[RTRACE-END]", "timeout": 300},
             {"t": end + 3.3, "cmd": ":ap_stream=on"},
             {"t": end + 3.6, "cmd": ":build"}]
    plan = {"seconds": end + 5.5, "actions": acts,
            "purpose": "S31 Bloom reference / Hybrid cell", "args": vars(a)}
    if a.camera:
        plan["camera"] = {"start": cam_start - 1.5, "seconds": win + 4, "recorder": CAMREC, "device": "Pocket",
                          "quality": 0.7}
        if a.crop:
            plan["camera"]["crop"] = a.crop
    pf = os.path.join(a.out, "plan.json")
    json.dump(plan, open(pf, "w"), indent=1)
    v0 = volume()
    mic = None
    if a.room_mic:
        mic = subprocess.Popen([MACREC, os.path.join(a.out, "room.wav"), str(int(end + 8))],
                               stdout=open(os.path.join(a.out, "macrec.out"), "w"), stderr=subprocess.STDOUT)
    t0 = time.time()
    argv = [PY, SESS, "--plan", pf, "--out", a.out]
    if folder:
        argv += ["--sounds", folder]
    if a.set_mode is not None:
        argv += ["--allow", "set_mode"]
    rc = subprocess.run(argv).returncode
    if mic:
        mic.wait(timeout=60)
    rec = {"rc": rc, "volume_before": v0, "volume_after": volume(), "started_epoch": t0,
           "started_local": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0)), "t_play": t_play}
    json.dump(rec, open(os.path.join(a.out, "cell.json"), "w"), indent=1)
    print(json.dumps(rec))
    sys.exit(rc)


if __name__ == "__main__":
    main()
