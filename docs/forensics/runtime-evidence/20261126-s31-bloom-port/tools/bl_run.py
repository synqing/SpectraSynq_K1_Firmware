#!/opt/homebrew/bin/python3.14
"""S31 Bloom reference (A) and Bloom Hybrid pairs (B) on the bench S31-Zero, image k1_s31_zero_bench_bloomlab.
PRE-REGISTERED 26 Nov 2026 ~21:00 AWST, before any music cell ran. Stages: a1, a2, b, restore (argv[1]).

STIMULUS  the Main RPL Phase 4 cuts, unchanged (SB-MainRPL/_scratch/20261126-phase4/tracks, sha256 in tracks.sha256):
          dense = Avicii - Levels, mid = Aethera - I Still Love You (called "sustained" there), sparse = Bossa nova
          drums loop; kick = phase3/resp/kick30.wav. afplay at player gain 1.0. The Mac volume is read, never changed;
          a changed volume or route stops the run.
UNIT      primary edge = the mode under test (set_mode, restored to 18 at the end); in stage b the secondary edge is
          set to the same mode (not saved). Everything else is the unit's stored look: Contrast (SQUARE_ITER) 2,
          Prism 0, Sensitivity 2.4, mirror on. NOTE: with Prism 0 the C2 change is a no-op, so one extra kick pair
          runs at Prism 3 (restored to 0).
A  STATISTIC  per-hop RMS of the raw microphone samples in S31 counts, EVERY hop (:hoplog), music seconds 2..58.
   NOISE      N^2 = mean square of the hop RMS over the 30 s no-playback cell a-room-128 (the S31 has no saved
              raw-count noise figure: globals comment at audio/k1_audio_snapshot.cpp:39; deviation from the S3 method).
   REFERENCE  R = the largest per-track 95th percentile of sqrt(max(0, rms^2 - N^2)).
   LAW        S31 source: pulse = 0 if the silence gate is closed, else min(1, rms / R) (no noise subtraction, no
              broadband gate); deposit = min(255, 63.75 x pulse x (2 pulse)^(Contrast/2)) -> 127.5 x pulse^2 at Contrast 2.
   LAW CHECK  sparse track at R' = 128 (a1), R and R/2 (a2): predicted share of hops with pulse = 1 against the
              share of traced primary-edge frames whose brightest pixel is >= 98 % of the ceiling, where the ceiling
              is the largest primary-edge pixel value seen in the R/2 cell. Also: predicted share of hops with
              pulse = 0 against the share of fully black primary-edge frames.
   SILENT     30 s with no playback at R: the primary edge must be black in every traced frame.
   GUARD      there is no live current reading on this unit. Before a 60 s cell at a brighter setting than any
              already run, a 12 s probe of the same cell runs first; the 60 s cell runs only if the probe's current
              estimate (bytes sent x 20 mA per channel, both edges) stays under 2,500 mA at its 99th percentile.
B  CELLS      Bloom (mode 3) then Bloom Hybrid (mode 40, bloom_fix 3) back to back per sound, at reference R.
   MEASURES   camera, S31 (top) plate ROI, luma above the clip's own dark level, music seconds 2..58 (kick: 2..28):
              dark share = share of frames below 10 % of the cell's own 99th percentile; beat swing = median over
              0.5 s windows of (max - min) / max; follows-the-sound = largest correlation of plate luma with the
              room-sound envelope over lags -0.1..+0.6 s (not a latency: the room clock is not calibrated).
   PASS       per sound, Hybrid passes when: dark share >= Bloom's, beat swing >= Bloom's, follows-the-sound >=
              Bloom's - 0.02, and Hybrid's share of payload frames at the ceiling <= Bloom's + 0.01.
"""
import json, os, subprocess, sys, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import bl_lib as L

PY = "/opt/homebrew/bin/python3.14"
TR = "/Users/spectrasynq/SB-MainRPL/_scratch/20261126-phase4/tracks"
SND = {"dense": f"{TR}/dense60.wav", "mid": f"{TR}/sustained60.wav", "sparse": f"{TR}/sparse60.wav",
       "kick": "/Users/spectrasynq/SB-MainRPL/_scratch/20261126-phase3/resp/kick30.wav"}
LEN = {"dense": 60, "mid": 60, "sparse": 60, "kick": 30}
CONTRAST = 2
GUARD_MA = 2500.0
STATE = os.path.join(HERE, "run-state.json")


def volume():
    return int(subprocess.run(["osascript", "-e", "output volume of (get volume settings)"], capture_output=True, text=True).stdout.strip())


def route():
    return subprocess.run(["/opt/homebrew/bin/SwitchAudioSource", "-c", "-t", "output"], capture_output=True, text=True).stdout.strip()


def state():
    return json.load(open(STATE)) if os.path.exists(STATE) else {}


def save(**kw):
    s = state(); s.update(kw); json.dump(s, open(STATE, "w"), indent=1)


def cell(name, sound=None, seconds=None, **kw):
    out = os.path.join(HERE, name)
    if os.path.exists(os.path.join(out, "cell.json")):
        print(f"== {name}: already recorded, kept"); return out
    if os.path.exists(STATE + ".STOP") or os.path.exists(os.path.join(HERE, "STOP")):
        sys.exit("STOP file present")
    s = state()
    if s.get("volume") is not None and (volume() != s["volume"] or route() != s["route"]):
        sys.exit(f"ABORT: volume/route changed ({volume()}, {route()}); nothing more played")
    argv = [PY, os.path.join(HERE, "bl_cell.py"), "--out", out, "--seconds", str(seconds or LEN.get(sound, 30))]
    if sound:
        argv += ["--play", SND[sound]]
    for k, v in kw.items():
        if v is True: argv.append("--" + k.replace("_", "-"))
        elif v is not None and v is not False: argv += ["--" + k.replace("_", "-"), str(v)]
    print(f"== {time.strftime('%H:%M:%S')} {name}: {' '.join(argv[3:])}", flush=True)
    rc = subprocess.run(argv).returncode
    if rc: sys.exit(f"ABORT: {name} exit {rc}")
    return out


def hop_summary(c, n2):
    w = L.window(c)
    clean = np.sqrt(np.maximum(0.0, w["rms"] ** 2 - n2))
    return w, clean


def payload_stats(w, ceiling=None):
    f0 = w["frames"][:, 0]; mx = f0.reshape(len(f0), -1).max(axis=1) if len(f0) else np.zeros(0)
    out = {"frames": int(len(f0)), "black_share": round(float(np.mean(mx == 0)), 4) if len(mx) else None,
           "max": L.pct(mx, (50, 95, 99, 100)), "est_ma": L.pct(L.est_ma(w["frames"]), (50, 95, 99, 100))}
    if ceiling:
        out["ceiling_share"] = round(float(np.mean(mx >= 0.98 * ceiling)), 4)
    return out


def predict(w, R):
    p = np.where(w["sil"], 0.0, np.minimum(1.0, w["rms"] / R))
    d = L.deposit(p, CONTRAST)
    return {"full_share": round(float(np.mean(p >= 1.0)), 4), "zero_share": round(float(np.mean(p <= 0.0)), 4),
            "silence_share": round(float(np.mean(w["sil"])), 4), "deposit": L.pct(d, (25, 50, 75, 90, 95)),
            "dim_share_below_12": round(float(np.mean(d < 12)), 4)}


def stage_a1():
    save(volume=volume(), route=route(), started=time.strftime("%Y-%m-%d %H:%M:%S"))
    for tr in ("dense", "mid", "sparse"):                      # sound first: no silent preamble
        cell(f"a-{tr}-128", tr, ref=128)
    room = L.window(os.path.join(HERE, "a-room-128"), 0.0, 30.0)
    n2 = float(np.mean(room["rms"] ** 2))
    res = {"noise_counts": round(n2 ** 0.5, 3), "tracks": {}}
    for tr in ("dense", "mid", "sparse"):
        w, clean = hop_summary(os.path.join(HERE, f"a-{tr}-128"), n2)
        res["tracks"][tr] = {"hops": int(len(clean)), "raw": L.pct(w["rms"]), "clean": L.pct(clean),
                             "silence_share": round(float(np.mean(w["sil"])), 4), "payload": payload_stats(w),
                             "complete": w["complete"]}
    R = max(v["clean"]["p95"] for v in res["tracks"].values())
    res["R"] = round(R, 2)
    save(a1=res, R=res["R"], n2=n2)
    print(json.dumps(res, indent=1))


def stage_a2():
    s = state(); R = s["R"]; n2 = s["n2"]
    half = max(8.0, round(R / 2, 2))
    cell(f"a-sparse-R", "sparse", ref=R)
    cell(f"a-sparse-halfR", "sparse", ref=half)
    pr = cell("a-dense-R-probe", "dense", seconds=12, ref=R)
    wp = L.window(pr, 2.0, 12.0); probe = L.pct(L.est_ma(wp["frames"]), (50, 95, 99, 100))
    dense_ok = probe["p99"] < GUARD_MA
    if dense_ok:
        cell("a-dense-R", "dense", ref=R)
    cell("a-room-R", None, seconds=30, ref=R)
    ceiling = float(L.window(os.path.join(HERE, "a-sparse-halfR"))["frames"][:, 0].max())
    law = {}
    for name, ref in (("a-sparse-128", 128.0), ("a-sparse-R", R), ("a-sparse-halfR", half)) + ((("a-dense-R", R),) if dense_ok else ()):
        w = L.window(os.path.join(HERE, name))
        law[name] = {"ref": ref, "predicted": predict(w, ref), "payload": payload_stats(w, ceiling), "complete": w["complete"]}
    room = L.window(os.path.join(HERE, "a-room-R"), 0.0, 30.0)
    tradeoff = {}
    for tr in ("dense", "mid", "sparse"):
        w = L.window(os.path.join(HERE, f"a-{tr}-128"))
        tradeoff[tr] = {str(r): predict(w, r) for r in sorted({round(R / 2, 1), round(R * 0.75, 1), R, round(R * 1.5, 1), 128.0})}
    res = {"R": R, "half": half, "ceiling": ceiling, "dense_probe_est_ma": probe, "dense_full_cell_ran": dense_ok, "law": law,
           "silent_room_at_R": {"primary_black_share": payload_stats(room)["black_share"], "primary_max": payload_stats(room)["max"],
                                "rms": L.pct(room["rms"]), "silence_share": round(float(np.mean(room["sil"])), 4)},
           "tradeoff": tradeoff}
    save(a2=res)
    print(json.dumps(res, indent=1))


def stage_b():
    s = state(); R = s["R"]
    crop = "656 1264"
    def pair(tag, sound, prism=None, guard=False):
        for mode, nm in ((3, "bloom"), (40, "hybrid")):
            kw = dict(ref=R, fix=3, set_mode=mode, sec_mode=mode, settle=3, camera=True, room_mic=True)
            if guard:
                pr = cell(f"b-{tag}-{nm}-probe", sound, seconds=12, ref=R, fix=3, set_mode=mode, sec_mode=mode, settle=3)
                e = L.pct(L.est_ma(L.window(pr, 2.0, 12.0)["frames"]), (99,))["p99"]
                save(**{f"probe_{tag}_{nm}": e})
                if e >= GUARD_MA:
                    print(f"== {tag} {nm}: probe estimate {e} mA >= guard, 60 s cell skipped"); continue
            argv_extra = {}
            c = os.path.join(HERE, f"b-{tag}-{nm}")
            if not os.path.exists(os.path.join(c, "cell.json")):
                a = [PY, os.path.join(HERE, "bl_cell.py"), "--out", c, "--seconds", str(LEN[sound]), "--play", SND[sound],
                     "--ref", str(R), "--fix", "3", "--set-mode", str(mode), "--sec-mode", str(mode), "--settle", "3",
                     "--camera", "--room-mic", "--crop", "656", "1264"]
                if prism is not None: a += ["--prism", str(prism)]
                if volume() != s["volume"] or route() != s["route"]: sys.exit("ABORT: volume/route changed")
                print(f"== {time.strftime('%H:%M:%S')} b-{tag}-{nm}", flush=True)
                if subprocess.run(a).returncode: sys.exit(f"ABORT: b-{tag}-{nm}")
    pair("kick", "kick")
    pair("sparse", "sparse")
    pair("mid", "mid")
    pair("dense", "dense", guard=True)
    pair("kick-prism3", "kick", prism=3)


def stage_restore():
    out = os.path.join(HERE, f"restore-{time.strftime('%H%M%S')}")
    os.makedirs(out)
    plan = {"seconds": 34, "actions": [{"t": 6, "cmd": ":build"}, {"t": 7, "cmd": ":prism_count=0"}, {"t": 8, "cmd": ":set_mode=18"},
                                       {"t": 9, "cmd": ":secondary_mode=37"}, {"t": 10, "cmd": ":bloom_ref=128"},
                                       {"t": 11, "cmd": ":bloom_fix=3"}, {"t": 26, "cmd": ":dump"}, {"t": 28, "cmd": ":secondary_status"}]}
    json.dump(plan, open(os.path.join(out, "plan.json"), "w"))
    subprocess.run([PY, f"/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench/docs/forensics/runtime-evidence/20261117-s31-qualify/tools/sess.py",
                    "--plan", os.path.join(out, "plan.json"), "--out", out])
    print(out)


if __name__ == "__main__":
    {"a1": stage_a1, "a2": stage_a2, "b": stage_b, "restore": stage_restore}[sys.argv[1]]()
