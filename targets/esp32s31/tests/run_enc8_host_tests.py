#!/usr/bin/env python3
"""Host checks for the G02 Tab5 receiver (image k1_fe_s31_ws2812_enc8): Home v1 + Effects v1.

Uses the production Tab5 codecs from the pinned Tab5 Controller release zips (no copies in this
repo), and the receiver's own protocol headers (SPECTRASYNQ_K1_FIRMWARE/network/k1_fe_dashboard_v1.h,
k1_fe_effects_v1.h). Each executable runs twice: with address/undefined sanitizers and with the
device's math flags (-O3 -ffast-math -fno-finite-math-only).

  1. Tab5's own codec fixtures (controller/tests/test_dashboard_midi.cpp, test_effects_midi.cpp)
     against the released codec, so the peer being exercised is the one its authors tested.
  2. tests/dashboard_host.cpp: receiver Home session <-> Tab5 Home codec, releases 0.1.10 and 0.1.11.
  3. tests/effects_host.cpp: receiver Home + Effects sessions <-> Tab5 0.1.11 Home + Effects codecs.
  4. The Tab5 in use (live controller source, TAB5_LIVE_CONTROLLER; 0.1.17 on 6 Dec 2026): receiver Home,
     Home + Effects, and Performance v1 (tests/performance_host.cpp vs performance_midi.cpp).
  5. Bloom streak overlay (tests/streak_host.cpp) and paired preset storage with filesystem faults
     (tests/pair_storage_host.py), both from the Tab5 project's c8, folded in as c10.

    python3 targets/esp32s31/tests/run_enc8_host_tests.py [--receipt PATH]

TAB5_RELEASE_DIR overrides the folder holding the release zips.
"""
import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

RELEASES = {
    "0.1.10": {"zip": "Tab5_Controller_v0.1.10.zip",
               "zip_sha256": "db388b62f9e6be88295ccf19ab5971246670b934153880f53b8e62eb9b7780f0",
               "papp_sha256": "25ecc50cc2675b947cfe190fb90b1a19ec947d59318e0b6d12884b106222797a"},
    "0.1.11": {"zip": "Tab5_Controller_v0.1.11.zip",
               "zip_sha256": "05253c05175a91fd3026fecfe96386203be0e9d1e8300a5b887bd272e91e7ed7",
               "papp_sha256": "61cf2e3326c973dd859ea6eb211ed56de0547ca6949d03def10b1e14be04d7cb"},
}
DEFAULT_DIR = Path.home() / "Documents/Codex/2026-12-04/new-chat-3/outputs"
LIVE_DEFAULT = Path.home() / "Documents/Codex/2026-12-04/new-chat-3/controller"
TARGET = Path(__file__).resolve().parents[1]
REPO = TARGET.parents[1]
NETWORK = REPO / "SPECTRASYNQ_K1_FIRMWARE" / "network"
TESTS = TARGET / "tests"
FLAG_SETS = {
    "sanitizers": ["-O1", "-g", "-fsanitize=address,undefined", "-fno-omit-frame-pointer"],
    "device_math": ["-O3", "-ffast-math", "-fno-finite-math-only"],
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract(release: str, root: Path, folder: Path) -> Path:
    meta = RELEASES[release]
    z = folder / meta["zip"]
    if sha256(z) != meta["zip_sha256"]:
        raise SystemExit(f"ABORT: {z} is not the Tab5 {release} release (sha256 mismatch)")
    dest = root / release
    with zipfile.ZipFile(z) as f:
        f.extractall(dest)
    if sha256(dest / "controller/build/papp/spectrasynq_controller.papp") != meta["papp_sha256"]:
        raise SystemExit(f"ABORT: Tab5 {release} PAPP digest mismatch")
    return dest / "controller"


def run(name, sources, includes, root, cxx, runs):
    for flags_name, flags in FLAG_SETS.items():
        exe = root / f"{name}_{flags_name}"
        cmd = [cxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", *flags, *[f"-I{i}" for i in includes],
               *map(str, sources), "-o", str(exe)]
        subprocess.run(cmd, check=True)
        out = subprocess.run([str(exe)], capture_output=True, text=True,
                             env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
        sys.stdout.write(f"[{name} {flags_name}] {out.stdout.strip().splitlines()[-1] if out.stdout.strip() else ''}"
                         f" exit={out.returncode}\n")
        if out.returncode:
            sys.stdout.write(out.stdout + out.stderr)
        runs.append({"test": name, "flags": flags_name, "exit_code": out.returncode,
                     "last_line": out.stdout.strip().splitlines()[-1] if out.stdout.strip() else ""})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--receipt", default=str(TARGET / "build" / "receiver-host-receipt.json"))
    a = ap.parse_args()
    folder = Path(os.environ.get("TAB5_RELEASE_DIR", str(DEFAULT_DIR)))
    cxx = os.environ.get("CXX", "c++")
    runs, codec_hashes = [], {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ctl = {r: extract(r, root, folder) for r in RELEASES}
        for r, c in ctl.items():
            codec_hashes[r] = {p: sha256(c / p) for p in
                               ["src/dashboard_midi.cpp", "src/enc8_midi.cpp", "include/ssq/dashboard_midi.hpp"]
                               + (["src/effects_midi.cpp", "include/ssq/effects_midi.hpp", "include/ssq/midi_record.hpp"]
                                  if (c / "src/effects_midi.cpp").exists() else [])}
        new = ctl["0.1.11"]
        run("tab5_fixture_dashboard_0.1.11", [new / "tests/test_dashboard_midi.cpp", new / "src/dashboard_midi.cpp",
                                              new / "src/enc8_midi.cpp"], [new / "include"], root, cxx, runs)
        run("tab5_fixture_effects_0.1.11", [new / "tests/test_effects_midi.cpp", new / "src/effects_midi.cpp",
                                            new / "src/dashboard_midi.cpp", new / "src/enc8_midi.cpp"],
            [new / "include"], root, cxx, runs)
        for r, c in ctl.items():
            run(f"receiver_home_vs_{r}", [TESTS / "dashboard_host.cpp", c / "src/dashboard_midi.cpp",
                                          c / "src/enc8_midi.cpp"], [NETWORK, c / "include"], root, cxx, runs)
        run("receiver_home_effects_vs_0.1.11", [TESTS / "effects_host.cpp", new / "src/dashboard_midi.cpp",
                                                new / "src/effects_midi.cpp", new / "src/enc8_midi.cpp"],
            [NETWORK, new / "include"], root, cxx, runs)
        # The Tab5 actually in use (6 Dec 2026: controller 0.1.17, no release zip) is read from the
        # live Tab5 project source; its version and codec hashes go into the receipt.
        live = Path(os.environ.get("TAB5_LIVE_CONTROLLER", str(LIVE_DEFAULT)))
        if (live / "src/performance_midi.cpp").exists():
            ver = (live / "version.txt").read_text().strip()
            codec_hashes[f"live-{ver}"] = {p: sha256(live / p) for p in
                                           ["src/dashboard_midi.cpp", "src/effects_midi.cpp", "src/performance_midi.cpp",
                                            "src/enc8_midi.cpp", "include/ssq/dashboard_midi.hpp",
                                            "include/ssq/effects_midi.hpp", "include/ssq/performance_midi.hpp",
                                            "include/ssq/midi_record.hpp"]}
            run(f"receiver_home_vs_live_{ver}", [TESTS / "dashboard_host.cpp", live / "src/dashboard_midi.cpp",
                                                 live / "src/enc8_midi.cpp"], [NETWORK, live / "include"], root, cxx, runs)
            run(f"receiver_home_effects_vs_live_{ver}", [TESTS / "effects_host.cpp", live / "src/dashboard_midi.cpp",
                                                         live / "src/effects_midi.cpp", live / "src/enc8_midi.cpp"],
                [NETWORK, live / "include"], root, cxx, runs)
            run(f"receiver_performance_vs_live_{ver}", [TESTS / "performance_host.cpp", live / "src/performance_midi.cpp"],
                [NETWORK, live / "include"], root, cxx, runs)
        else:
            runs.append({"test": "live_tab5_controller", "flags": "-", "exit_code": 1,
                         "last_line": f"live Tab5 controller source not found at {live}"})
        run("bloom_streak_overlay", [TESTS / "streak_host.cpp"], [REPO / "SPECTRASYNQ_K1_FIRMWARE" / "effects"],
            root, cxx, runs)
        r = subprocess.run([sys.executable, str(TESTS / "pair_storage_host.py")], capture_output=True, text=True)
        out = (r.stdout + r.stderr).strip().splitlines()
        runs.append({"test": "paired_preset_storage", "flags": "sanitizers", "exit_code": r.returncode,
                     "last_line": out[-1] if out else ""})
        print(f"[paired_preset_storage sanitizers] {'PASS' if r.returncode == 0 else 'FAIL'} "
              f"{out[-1] if out else ''} exit={r.returncode}")
    receipt = {
        "gate": "receiver_host_two_sided",
        "runs": runs,
        "tab5_releases": RELEASES,
        "tab5_codec_sha256": codec_hashes,
        "receiver_sha256": {p.name: sha256(p) for p in [NETWORK / "k1_fe_dashboard_v1.h", NETWORK / "k1_fe_effects_v1.h",
                                                         TESTS / "dashboard_host.cpp", TESTS / "effects_host.cpp"]},
        "compiler": subprocess.run([cxx, "--version"], capture_output=True, text=True).stdout.splitlines()[0],
        "host": platform.platform(),
        "hardware_access": False,
    }
    Path(a.receipt).parent.mkdir(parents=True, exist_ok=True)
    Path(a.receipt).write_text(json.dumps(receipt, indent=2) + "\n")
    print(f"receipt: {a.receipt}")
    return 0 if all(r["exit_code"] == 0 for r in runs) else 1


if __name__ == "__main__":
    sys.exit(main())
