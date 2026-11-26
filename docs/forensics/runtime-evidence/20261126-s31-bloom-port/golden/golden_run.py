#!/usr/bin/env python3
"""S31 Bloom Hybrid golden replay: run every case of the golden scenario once on the already-built
emulator image and write each case's captured LED bytes to a capture file (26 Nov 2026).

    python3 golden_run.py --output <fresh dir, e.g. run1> [--expect-image <firmware.bin sha256>]

Uses the maintained runner's own pieces unchanged (run.load_scenario, run.run_case, emu_capture.accept),
so every case is accepted or rejected by the same rules as tools/esp_emulator/run.py. Builds nothing and
runs no host test suite. Two differences from run.py, both stated here:
  1. bloom_fix and square_iter (production typed commands, serial_typed_cmd_table.def) are added to the
     runner's scheduling vocabulary for this process only. run.py's SUPPORTED_COMMANDS is not edited.
  2. Each accepted case also writes captures/<case>.frames.bin (per captured frame: edge A's 160 pixels,
     then edge B's, 6 bytes a pixel, G16BE R16BE B16BE, exactly emu_capture's wire bytes) and
     captures/<case>.meta.csv (per frame: capture index, mode, generation, admitted, processed, app_us,
     limit_scale, power_mw). Run ids and wall-clock fields are left out, as in deterministic_view.
Simulated, not hardware. Never flashes, resets or opens a board.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

REPO = Path("/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench")
sys.path.insert(0, str(REPO / "tools/esp_emulator"))
import run  # noqa: E402
import emu_capture as ec  # noqa: E402

SCENARIO = REPO / "tools/esp_emulator/s31_bloom_hybrid_golden.json"
EXPECTED_MODE = {"bloom": 3, "hyb3": 40, "hyb0": 40, "hyb2": 40}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--output", required=True)
    ap.add_argument("--scenario", default=str(SCENARIO))
    ap.add_argument("--expect-image", default=None, help="sha256 the staged firmware.bin must have")
    ap.add_argument("--case", action="append", default=None, help="run only these cases (default: the suite)")
    args = ap.parse_args()
    run.SUPPORTED_COMMANDS.update({"bloom_fix", "square_iter"})
    scenario_path = Path(args.scenario).resolve()
    sc = run.load_scenario(scenario_path)
    out = Path(args.output).resolve()
    if out.exists():
        raise SystemExit(f"output already exists: {out}")
    build_dir = run.build_dir_for(sc, sc["profile"]["env"])
    staged = run.sha256_file(build_dir / "firmware.bin")
    if args.expect_image and staged != args.expect_image:
        raise SystemExit(f"staged image {staged} != expected {args.expect_image}; not running")
    lock = json.loads((REPO / "tools/esp_emulator/tool-lock.json").read_text())
    emu, _ = run.resolve_esp_emu(lock)
    out.mkdir(parents=True)
    (out / "captures").mkdir()
    (out / "scenario.json").write_bytes(scenario_path.read_bytes())
    git = lambda *a: subprocess.run(["/usr/bin/git", *a], cwd=REPO, capture_output=True, text=True).stdout.strip()  # noqa: E731
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    results: dict[str, dict] = {}
    assets: dict = {}
    summary = {}
    for cid in args.case or sc["suites"]["default"]:
        print(f"case {cid} ...", flush=True)
        r = run.run_case(sc, cid, out, emu, build_dir, assets, results)
        results[cid] = r
        cap = r.get("_capture")
        reasons = list(r.get("reasons", []))
        want_mode = EXPECTED_MODE[cid.split("-")[0]]
        if cap is not None:
            modes = sorted({f.mode for f in cap.frames})
            if modes != [want_mode]:
                reasons.append(f"captured frame modes {modes} != [{want_mode}]")
            rejected = [c for c in cap.command_results if c.get("rejected") != "0"]
            if rejected or cap.rejects:
                reasons.append(f"rejected commands: {rejected} {cap.rejects}")
        ok = r.get("status") == "PASS" and not reasons[len(r.get("reasons", [])):]
        rec = {"status": "PASS" if ok else "FAIL", "reasons": reasons, "run_status": r.get("status"),
               "wall_seconds": r.get("wall_seconds"), "frames": len(cap.frames) if cap else 0}
        if ok:
            fb = out / "captures" / f"{cid}.frames.bin"
            with fb.open("wb") as fh:
                for f in cap.frames:
                    fh.write(f.A)
                    fh.write(f.B)
            rows = ["idx,mode,generation,admitted,processed,app_us,limit_scale,power_mw"]
            for f in cap.frames:
                s = cap.sidecars[f.index]
                rows.append(f"{f.index},{f.mode},{s.generation},{s.admitted},{s.processed},{s.app_us},"
                            f"{s.limit_scale},{s.power_mw}")
            (out / "captures" / f"{cid}.meta.csv").write_text("\n".join(rows) + "\n")
            rec.update(frames_sha256=run.sha256_file(fb), payload_sha256=ec.payload_sha256(cap),
                       commands=[c.get("text") for c in cap.commands],
                       nonzero_frames=r["observed"]["nonzero_frames"], epoch=r["observed"]["epoch"])
        summary[cid] = rec
        print(f"  {rec['status']} {'; '.join(reasons[:3])} ({rec['wall_seconds']} s)", flush=True)
    result = {
        "schema": "s31-bloom-hybrid-golden-run/1", "label": "simulated, not hardware", "built_here": False,
        "started_utc": started, "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "scenario": {"path": str(scenario_path), "sha256": run.sha256_file(scenario_path)},
        "image": {"env": sc["profile"]["env"], "firmware.bin_sha256": staged,
                  "firmware.elf_sha256": run.sha256_file(build_dir / "firmware.elf")},
        "tool": {"executable": str(emu), "executable_sha256": lock["executable_sha256"], "version": lock["version"]},
        "tree_at_run": {"head": git("rev-parse", "HEAD"), "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
                        "dirty_identity_paths": git("status", "--porcelain", "--", *run.IDENTITY_PATHS).splitlines()},
        "added_vocabulary": ["bloom_fix", "square_iter"],
        "cases": summary,
        "run_case_records": {k: {kk: vv for kk, vv in v.items() if not kk.startswith("_")} for k, v in results.items()},
    }
    (out / "golden_run.json").write_text(json.dumps(result, indent=2, default=str) + "\n")
    ok = all(c["status"] == "PASS" for c in summary.values())
    print("ALL ACCEPTED" if ok else "NOT ALL ACCEPTED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
