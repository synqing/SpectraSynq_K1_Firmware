#!/opt/homebrew/bin/python3.14
"""C1 driver: Bloom (mode 3) then Bloom Hybrid (mode 40) back to back on dense, mid, sparse at reference 22.5.
Inside a pair only the mode differs. A VOID cell is re-run up to 3 times (new folder suffix -r2, -r3); if a cell of
a pair is re-run, its partner is NOT re-run unless it was void too. Stops at once if RUNDIR/STOP exists.
    bl2_c1.py RUNDIR [--want-volume 38]
"""
import json, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
TR = "/Users/spectrasynq/SB-MainRPL/_scratch/20261126-phase4/tracks"
SND = [("dense", f"{TR}/dense60.wav"), ("mid", f"{TR}/sustained60.wav"), ("sparse", f"{TR}/sparse60.wav")]
run = sys.argv[1]
want = int(sys.argv[sys.argv.index("--want-volume") + 1]) if "--want-volume" in sys.argv else 38
summary = {}
for tag, wav in SND:
    for mode, nm in ((3, "bloom"), (40, "hybrid")):
        for attempt in (1, 2, 3):
            if os.path.exists(os.path.join(run, "STOP")):
                sys.exit("STOP file present")
            name = f"c1-{tag}-{nm}" + ("" if attempt == 1 else f"-r{attempt}")
            rc = subprocess.run(["/opt/homebrew/bin/python3.14", os.path.join(HERE, "bl2_cell.py"), "--run", run, "--name", name,
                                 "--mode", str(mode), "--seconds", "60", "--play", wav, "--ref", "22.5", "--fix", "3",
                                 "--camera", "--room-mic", "--want-volume", str(want)]).returncode
            if rc == 0:
                summary[f"{tag}-{nm}"] = name
                break
        else:
            summary[f"{tag}-{nm}"] = None
        json.dump(summary, open(os.path.join(run, "c1-summary.json"), "w"), indent=1)
print("C1DONE", json.dumps(summary))
