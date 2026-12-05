#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""One capture leg on the G02 board: logger + render trace + clip playback, same timing every leg.

    run_leg.py <out_dir> [--pre :cmd ...] [--post :cmd ...]

t=1  :fe_status (resets the per-window line level)     t=2 pre commands
t=4  :rtrace_arm=45,5 and the clip starts (afplay, Multi-Output, no volume change)
t=52 :fe_status (line level over the clip)   t=53 :ap_stream=off   t=54 :rtrace_dump=1
post commands at t=150+. Logger: the G02 lane's longrun.py (MAC-pinned, refuses saves).
"""
import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
LOGGER = os.path.join(REPO, "docs/forensics/runtime-evidence/20261204-fe-g02-ws2812/tools/longrun.py")
CLIP_DEFAULT = os.path.join(HERE, "clip", "drop_990_1035.wav")
PY = "/opt/homebrew/opt/python@3.13/bin/python3.13"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--pre", action="append", default=[])
    ap.add_argument("--post", action="append", default=[])
    ap.add_argument("--device", type=int, default=None, help="ffmpeg audiotoolbox output index (else afplay default)")
    ap.add_argument("--trace", default="45,5")
    ap.add_argument("--clip", default=CLIP_DEFAULT)
    ap.add_argument("--no-play", action="store_true")
    ap.add_argument("--end", type=float, default=150.0)
    a = ap.parse_args()
    if subprocess.run(["pgrep", "-x", "afplay"], capture_output=True).returncode == 0:
        sys.exit("ABORT: afplay already running (one playback owner)")
    cmds = ["--cmd", "1=:fe_status"]
    t = 2.0
    for c in a.pre:
        cmds += ["--cmd", f"{t}={c}"]
        t += 0.4
    cmds += ["--cmd", f"4=:rtrace_arm={a.trace}","--cmd", "52=:fe_status", "--cmd", "53=:ap_stream=off",
             "--cmd", "54=:rtrace_dump=1"]
    t = a.end
    for c in a.post:
        cmds += ["--cmd", f"{t}={c}"]
        t += 0.5
    os.makedirs(a.out, exist_ok=True)
    log = subprocess.Popen([PY, LOGGER, "--seconds", str(t + 3), "--out", a.out] + cmds)
    t0 = time.time()
    while time.time() - t0 < 4.05:
        time.sleep(0.01)
    play_start = time.time() - t0
    CLIP = a.clip
    if a.no_play:
        p = subprocess.Popen(["true"])
    elif a.device is None:
        p = subprocess.Popen(["afplay", CLIP])
    else:
        p = subprocess.Popen(["ffmpeg", "-hide_banner", "-v", "error", "-i", CLIP, "-f", "audiotoolbox",
                              "-audio_device_index", str(a.device), "-"])
    open(os.path.join(a.out, "playback.txt"), "w").write(
        f"clip={CLIP}\nplay_start_s_after_logger={play_start:.3f}\narm_cmd_at_s=4.0\n")
    p.wait()
    log.wait()
    print("leg done:", a.out, "afplay exit", p.returncode, "logger exit", log.returncode)


if __name__ == "__main__":
    main()
