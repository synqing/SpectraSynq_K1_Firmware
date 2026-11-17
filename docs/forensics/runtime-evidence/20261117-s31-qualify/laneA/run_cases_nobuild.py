#!/usr/bin/env python3
"""Run a scenario's cases on an emulator image that ALREADY EXISTS. Builds nothing (Lane A, 17 Nov 2026).

    python3 run_cases_nobuild.py --scenario <scenario.json> --image-run <run folder that built the image> \
        --output <fresh dir>

For use while another lane owns the builders. tools/esp_emulator/run.py always rebuilds its envs first;
this runs the same cases through the same run.run_case and the unchanged emu_capture.accept on the
image already staged for the scenario's emulator env, after checking that the staged firmware.bin is
byte-for-byte the image the named earlier run built and executed (its result.json emu_build record).
It writes a result.json with the fields cross_chip_compare.py and freeze_analysis.py read. The source
identity recorded is that of the build that made the image, copied from the earlier run, not the
state of the tree now. Simulated, not hardware.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
sys.path.insert(0, str(REPO / "tools/esp_emulator"))
import run  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--image-run", required=True, help="earlier run folder whose result.json names the image")
    ap.add_argument("--output", required=True)
    ap.add_argument("--suite", default="default")
    args = ap.parse_args()
    scenario_path = Path(args.scenario).resolve()
    sc = run.load_scenario(scenario_path)
    out = Path(args.output).resolve()
    if out.exists():
        raise SystemExit(f"output already exists: {out}")
    earlier = json.loads((Path(args.image_run) / "result.json").read_text())
    if earlier["profile"]["env"] != sc["profile"]["env"] or earlier["profile"]["emulator"]["chip"] != run.chip_of(sc):
        raise SystemExit("the earlier run is for another env or chip")
    build_dir = run.build_dir_for(sc, sc["profile"]["env"])
    staged = run.sha256_file(build_dir / "firmware.bin")
    want = earlier["emu_build"]["firmware.bin_sha256"]
    if staged != want:
        raise SystemExit(f"staged image {staged[:16]} is not the image the earlier run built ({want[:16]}); not running")
    lock = json.loads((REPO / "tools/esp_emulator/tool-lock.json").read_text())
    emu, _ = run.resolve_esp_emu(lock)
    out.mkdir(parents=True)
    (out / "scenario.json").write_bytes(scenario_path.read_bytes())
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    results: dict[str, dict] = {}
    assets: dict = {}
    for cid in sc["suites"][args.suite]:
        print(f"case {cid} ...", flush=True)
        results[cid] = run.run_case(sc, cid, out, emu, build_dir, assets, results)
        print(f"  {results[cid]['status']} {'; '.join(results[cid].get('reasons', [])[:3])}", flush=True)
    git = lambda *a: subprocess.run(["/usr/bin/git", *a], cwd=REPO, capture_output=True, text=True).stdout.strip()  # noqa: E731
    result = {
        "schema": "lane-a-nobuild-result/1", "label": "simulated, not hardware", "built_here": False,
        "started_utc": started, "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "scenario": {"path": str(scenario_path), "sha256": run.sha256_file(out / "scenario.json"),
                     "source_sha256": run.sha256_file(scenario_path), "name": sc["name"]},
        "profile": sc["profile"],
        "image": {"firmware.bin_sha256": staged, "from_run": str(Path(args.image_run).resolve()),
                  "equals_earlier_build": True},
        # identity of the build that made the image (copied), not of the tree at the time of this run
        "source": earlier["source"],
        "emu_build": earlier["emu_build"],
        "tree_at_run": {"head": git("rev-parse", "HEAD"), "status_porcelain": git("status", "--porcelain").splitlines()[:40]},
        "cases": {k: {kk: vv for kk, vv in v.items() if not kk.startswith("_")} for k, v in results.items()},
    }
    (out / "result.json").write_text(json.dumps(result, indent=2, default=str) + "\n")
    ok = all(r.get("status") == "PASS" for r in results.values())
    print("ALL ACCEPTED" if ok else "NOT ALL ACCEPTED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
