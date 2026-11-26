#!/opt/homebrew/bin/python3.14
"""Law check and Bloom/Hybrid pairs, second attempt (26 Nov 2026 ~22:30 AWST).
AGENT ERROR, recorded: the first music cells (a-*-128 and the cells now named x-mode18-*) ran with the unit in mode 18,
not Bloom: the unit had restarted since Bloom was set at 20:52 and the runner did not send the mode again. Their hop
logs (microphone levels, R = 36 counts) are valid; their payloads say nothing about Bloom. Every cell below sends the
mode and palette settings itself and is REJECTED unless the render trace reports the wanted mode in every frame.
Measures and rules are those pre-registered in bl_run.py. Changes: (1) cells c-* replace the a2 cells; the 128-count
law point is a new Bloom cell (c-sparse-128); (2) the volume is recorded per cell, not enforced (the Captain moved it
between 44 and 38 during the evening; the law check uses each cell's own hop log, so it does not depend on the level);
(3) both edges are put in the mode under test with palette colour and automatic colour shift on, because the
pulse-driven Bloom (and so the reference and the Hybrid motion) only runs under those settings (light_mode_bloom.cpp:30).
"""
import json, os, subprocess, sys, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import bl_lib as L, bl_parse as P, bl_run as B

def cell(name, sound, mode, ref, seconds=None, fix=3, prism=None, camera=False):
    out = os.path.join(HERE, name)
    if os.path.exists(os.path.join(out, "cell.json")):
        print("== kept", name); return out
    if os.path.exists(os.path.join(HERE, "STOP")): sys.exit("STOP file present")
    a = [B.PY, os.path.join(HERE, "bl_cell.py"), "--out", out, "--seconds", str(seconds or B.LEN.get(sound, 30)),
         "--ref", str(ref), "--fix", str(fix), "--set-mode", str(mode), "--sec-mode", str(mode), "--fe-look", "--settle", "2"]
    if sound: a += ["--play", B.SND[sound]]
    if prism is not None: a += ["--prism", str(prism)]
    if camera: a += ["--camera", "--room-mic", "--crop", "656", "1264"]
    print(f"== {time.strftime('%H:%M:%S')} {name} volume {B.volume()}", flush=True)
    if subprocess.run(a).returncode: sys.exit(f"ABORT: {name}")
    modes = sorted(set(P.rtrace(out)["mode"].tolist()))
    if modes != [mode]:
        os.rename(out, out + "-WRONGMODE"); sys.exit(f"ABORT: {name} traced modes {modes}, wanted {mode}")
    return out

def est99(c, hi):
    return L.pct(L.est_ma(L.window(c, 2.0, hi)["frames"]), (99,))["p99"]

def stage_c():
    R = B.state()["R"]; half = 18.0
    cell("c-sparse-R", "sparse", 3, R)
    cell("c-sparse-128", "sparse", 3, 128)
    p = cell("c-sparse-halfR-probe", "sparse", 3, half, seconds=12)
    if est99(p, 12.0) < B.GUARD_MA: cell("c-sparse-halfR", "sparse", 3, half)
    p = cell("c-dense-R-probe", "dense", 3, R, seconds=12)
    if est99(p, 12.0) < B.GUARD_MA: cell("c-dense-R", "dense", 3, R)
    cell("c-room-R", None, 3, R, seconds=30)

def stage_d():
    R = B.state()["R"]
    def pair(tag, sound, prism=0, guard=False):
        for mode, nm in ((3, "bloom"), (40, "hybrid")):
            if guard:
                p = cell(f"d-{tag}-{nm}-probe", sound, mode, R, seconds=12, prism=prism)
                if est99(p, 12.0) >= B.GUARD_MA:
                    print(f"== {tag} {nm}: probe over the guard, full cell skipped"); continue
            cell(f"d-{tag}-{nm}", sound, mode, R, prism=prism, camera=True)
    pair("kick", "kick"); pair("sparse", "sparse"); pair("mid", "mid"); pair("dense", "dense", guard=True)
    pair("kick-prism3", "kick", prism=3, guard=True)

if __name__ == "__main__":
    {"c": stage_c, "d": stage_d}[sys.argv[1]]()
