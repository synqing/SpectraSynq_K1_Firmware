#!/usr/bin/env python3
"""IM73D122 vs IM69D130 A/B: one pass = both units record the SAME playback at the same time.

    python3 ab_run.py --pass-name p1 --kind main      # room 30 s, 1 kHz tone, Night Drive 1:10-1:51 at volume 50
    python3 ab_run.py --pass-name p1 --kind loud      # loudest 10 s of Night Drive at volume 80

Two sess.py processes start together, one per unit, each pinned by MAC. Only the IM73D session plays sound, so
both microphones hear one playback. Every command sent to the bench unit (IM69D130, MAC 1c:29:04:d0:af:fa) is a
recorder or stream command (mic_arm, mic_status, mic_dump, ap_stream): nothing that persists is written to it.
The Mac output volume is set, read back before and after, and returned to 50 at the end.
Output: sessions/<pass>-<kind>/{im73d,im69d}/ and volume.json.
"""
import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EVID = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(EVID, "../../../../.."))
SESS = os.path.join(REPO, "docs/forensics/runtime-evidence/20261117-s31-qualify/tools/sess.py")
SOUNDS = os.path.join(REPO, "_scratch/20261124-im73d-s31z/sounds")
PY = "/opt/homebrew/bin/python3.14"
UNITS = {"im73d": "1C:29:04:D0:B8:92", "im69d": "1C:29:04:D0:AF:FA"}
SAFE = {"ap_stream", "build", "mic_arm", "mic_status", "mic_dump"}


def segment(t, name, seconds, play=None):
    """Arm at t, optionally play at t+1, dump after the recording, wait for the end marker."""
    end = t + seconds + 1.5
    acts = [{"t": t, "mark": f"{name}-arm"}, {"t": t, "cmd": f":mic_arm={seconds}"}]
    if play:
        acts.append({"t": t + 1.0, "play": play})
    acts += [{"t": end, "cmd": ":mic_status"}, {"t": end + 0.4, "cmd": ":ap_stream=off"},
             {"t": end + 0.8, "cmd": ":mic_dump=1"},
             {"t": end + 9.0, "wait_for": "[MICPCM-END]", "timeout": 60},
             {"t": end + 9.4, "cmd": ":ap_stream=on"}]
    return acts, end + 12.0


def build(kind):
    acts = [{"t": 1.0, "cmd": ":ap_stream=on"}, {"t": 1.5, "cmd": ":build"}]
    t = 3.0
    if kind == "main":
        segs = [("room", 30, None), ("tone", 6, "tone1k_4s.wav"), ("music", 44, "NightDrive_070-111s.wav")]
        volume = 50
    elif kind == "room":     # silent: nothing is played, the volume is left at 50
        segs = [("room", 30, None)]
        volume = 50
    else:
        segs = [("loud", 13, "NightDrive_loud_084-094s.wav")]
        volume = 80
    for name, sec, play in segs:
        a, t = segment(t, name, sec, play)
        acts += a
    return {"seconds": t + 2.0, "actions": acts}, volume


def volume():
    return int(subprocess.run(["osascript", "-e", "output volume of (get volume settings)"],
                              capture_output=True, text=True).stdout.strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pass-name", required=True)
    ap.add_argument("--kind", choices=["main", "room"], required=True)
    a = ap.parse_args()
    out = os.path.join(EVID, "sessions", f"{a.pass_name}-{a.kind}")
    if os.path.exists(out):
        sys.exit(f"ABORT: {out} exists")
    os.makedirs(out)
    plan, vol = build(a.kind)
    for act in plan["actions"]:
        if "cmd" in act and act["cmd"][1:].split("=")[0] not in SAFE:
            sys.exit(f"ABORT: {act['cmd']} is not a recorder command")
    procs = []
    for unit, mac in UNITS.items():
        p = dict(plan, purpose=f"IM73D vs IM69D A/B, pass {a.pass_name}, {a.kind}, unit {unit} ({mac})")
        if unit != "im73d":      # one playback, owned by the IM73D session
            p["actions"] = [x for x in plan["actions"] if "play" not in x]
        pf = os.path.join(out, f"plan-{unit}.json")
        json.dump(p, open(pf, "w"), indent=1)
        procs.append((unit, pf))
    subprocess.run(["osascript", "-e", f"set volume output volume {vol}"])
    v_before = volume()
    if v_before != vol:
        sys.exit(f"ABORT: volume reads {v_before}, wanted {vol}")
    running = [subprocess.Popen([PY, SESS, "--mac", UNITS[u], "--plan", pf, "--sounds", SOUNDS,
                                 "--out", os.path.join(out, u)]) for u, pf in procs]
    rcs = [p.wait() for p in running]
    v_after = volume()
    subprocess.run(["osascript", "-e", "set volume output volume 50"])
    rec = {"pass": a.pass_name, "kind": a.kind, "volume_set": vol, "volume_before": v_before,
           "volume_after": v_after, "volume_restored": volume(), "exit_codes": dict(zip(UNITS, rcs)),
           "finished_local": time.strftime("%Y-%m-%d %H:%M:%S")}
    json.dump(rec, open(os.path.join(out, "volume.json"), "w"), indent=1)
    print(json.dumps(rec))


if __name__ == "__main__":
    main()
