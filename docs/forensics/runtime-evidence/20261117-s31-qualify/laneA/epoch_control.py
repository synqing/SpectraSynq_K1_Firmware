#!/usr/bin/env python3
"""Clock control for the one S3/S31 difference on the bench profile (Lane A, 17 Nov 2026).

    python3 epoch_control.py --case e-music-gap --epoch-us 2000000 --output <fresh dir>

Method of docs/forensics/runtime-evidence/20261115-s31-port/tools/startup_epoch_control.py. The
earlier port's only cross-chip difference came from a clock that followed each chip's boot time.
Every Lane A case already declares its clock (first hop at 1.0 s on both chips), so the pair here
is: the same case on both chips at the declared 1.0 s (the matrix run) against the same case on
both chips with the clock declared at another value. If the cross-chip difference is still there,
with the same producer-side pattern, the clock is not its cause.

Builds nothing: runs run.run_case on the bench emulator images that already exist, with the
unchanged acceptance, then compares the two chips with emu_capture.deterministic_view and
stress_repeat.localise, and counts the hops whose producer checksum differs. Simulated, not hardware.
"""
import argparse
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
sys.path.insert(0, str(REPO / "tools/esp_emulator"))
import emu_capture as ec  # noqa: E402
import run  # noqa: E402
import stress_repeat as sr  # noqa: E402


def one(scenario: Path, case_id: str, epoch_us: int, out: Path, emu: Path) -> tuple[dict, Path]:
    sc = run.load_scenario(scenario)
    case = copy.deepcopy(sc["cases"][case_id])
    case["epoch"] = {"policy": "declared", "us": epoch_us}
    case["trace_novelty"] = True
    name = f"{case_id}-epoch{epoch_us}"
    sc["cases"][name] = case
    out.mkdir(parents=True, exist_ok=True)
    cache: dict = {}
    run.load_asset(sc, case["pcm"], cache, out)
    rec = run.run_case(sc, name, out, emu, run.build_dir_for(sc, sc["profile"]["env"]), cache, {})
    return rec, out / name / "uart.txt"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--case", default="e-music-gap")
    ap.add_argument("--epoch-us", type=int, default=2000000)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    out = Path(args.output).resolve()
    if out.exists():
        raise SystemExit(f"output already exists: {out}")
    emu, _ = run.resolve_esp_emu(json.loads((REPO / "tools/esp_emulator/tool-lock.json").read_text()))
    r3, u3 = one(HERE / "scenario-bench-esp32s3.json", args.case, args.epoch_us, out / "s3", emu)
    r31, u31 = one(HERE / "scenario-bench-esp32s31.json", args.case, args.epoch_us, out / "s31", emu)
    a = ec.decode(u3.read_text(errors="replace"))
    b = ec.decode(u31.read_text(errors="replace"))
    gens = sorted(set(a.novelty) & set(b.novelty))
    crc = [g for g in gens if a.novelty[g][3] != b.novelty[g][3]]
    frames = sum(1 for f, g in zip(a.frames, b.frames) if f.B != g.B), sum(1 for f, g in zip(a.frames, b.frames) if f.A != g.A)
    res = {"label": "simulated, not hardware", "case": args.case, "declared_epoch_us": args.epoch_us,
           "s3_status": r3["status"], "s31_status": r31["status"], "s3_reasons": r3.get("reasons"),
           "s31_reasons": r31.get("reasons"),
           "s3_app_sha256": r3.get("executed", {}).get("app_sha256"), "s31_app_sha256": r31.get("executed", {}).get("app_sha256"),
           "frames": [len(a.frames), len(b.frames)],
           "equal": ec.deterministic_view(a) == ec.deterministic_view(b),
           "frames_differing_edge_B": frames[0], "frames_differing_edge_A": frames[1],
           "producer_checksum_hops_compared": len(gens), "producer_checksum_hops_differing": len(crc),
           "first_producer_hop_differing": crc[0] if crc else None,
           "localise": sr.localise(a, b)}
    (out / "control.json").write_text(json.dumps(res, indent=1, default=str) + "\n")
    print(json.dumps(res, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
