#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""P1/P3 matrix runner (4 Dec 2026): one 84 s passage to External Headphones (Mac volume untouched), render trace of the
60 s from 24 s to 84 s (every 6th frame), both edges. RAM-only commands; MAC-pinned logger (G02 longrun.py).

    run_set.py <out_root> <variant>=<cmd;cmd...> [<variant>=...] --tracks loreen,stay,... --gains 0,10,20 [--mode 18]

Each run folder holds serial.log/raw, session.json, playback.txt. A run is valid only with ARMED and RTRACE-END."""
import argparse, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
LOGGER = os.path.abspath(os.path.join(HERE, "../../docs/forensics/runtime-evidence/20261204-fe-g02-ws2812/tools/longrun.py"))
PY = "/opt/homebrew/opt/python@3.13/bin/python3.13"
SECONDS = int(os.environ.get("RUN_SECONDS", "175"))  # 5 Dec: 160 is enough (dump ends ~153 s)


def one(out, wav, cmds):
    plan = ["--cmd", "1=:fe_ctrl=status", "--cmd", "1.6=:fe_status"]
    t = 2.2
    for c in cmds:
        plan += ["--cmd", f"{t:.1f}={c}"]
        t += 0.4
    plan += ["--cmd", "28=:rtrace_arm=60,6", "--cmd", "89.6=:line_cfg=tel,0", "--cmd", "90=:fe_status", "--cmd", "91=:ap_stream=off", "--cmd", "92=:rtrace_dump=1"]
    os.makedirs(out, exist_ok=True)
    log = subprocess.Popen([PY, LOGGER, "--seconds", str(SECONDS), "--out", out] + plan, stdout=subprocess.DEVNULL)
    t0 = time.time()
    while time.time() - t0 < 4.0:
        time.sleep(0.01)
    p = subprocess.Popen(["ffmpeg", "-hide_banner", "-v", "error", "-i", wav, "-f", "audiotoolbox", "-audio_device_index", "2", "-"])
    open(os.path.join(out, "playback.txt"), "w").write(f"wav={wav}\nplay_at_logger_s={time.time() - t0:.3f}\narm_at_logger_s=28.0\n")
    p.wait(); log.wait()
    s = open(os.path.join(out, "serial.log"), errors="replace").read()
    ok = ("ARMED" in s) and ("RTRACE-END" in s)
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out_root")
    ap.add_argument("variants", nargs="+")
    ap.add_argument("--tracks", default="loreen,stay,rideit,secret,mammoth")
    ap.add_argument("--gains", default="0,10,20")
    ap.add_argument("--mode", default="18")
    a = ap.parse_args()
    if subprocess.run(["pgrep", "-x", "afplay"], capture_output=True).returncode == 0:
        sys.exit("ABORT: another playback is running")
    for tr in a.tracks.split(","):
        for g in a.gains.split(","):
            for v in a.variants:
                name, cmds = v.split("=", 1)
                cmds = [f":secondary_mode={a.mode}"] + [c for c in cmds.split(";") if c]
                out = os.path.join(a.out_root, f"{tr}_g{g}_{name}")
                ok = one(out, os.path.join(HERE, f"set/{tr}_g{g}.wav"), cmds)
                if not ok:  # one retry for a lost arm/dump
                    ok = one(out + "_retry", os.path.join(HERE, f"set/{tr}_g{g}.wav"), cmds)
                print(f"{out} valid={ok}", flush=True)


if __name__ == "__main__":
    main()
