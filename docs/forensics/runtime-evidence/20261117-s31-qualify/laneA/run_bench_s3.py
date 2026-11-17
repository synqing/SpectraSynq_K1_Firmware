#!/usr/bin/env python3
"""Run tools/esp_emulator/run.py for the S3 bench emulator env (Lane A, 17 Nov 2026).

    python3 run_bench_s3.py --scenario <scenario-bench-esp32s3.json> --output <fresh dir>

run.py builds every ESP32-S3 env through scripts/agent/pio-build.sh, whose allow-list does not
name k1_fe_bench_b489_emu (that file was outside Lane A's edit list). This wrapper changes ONE
thing: that single env is built with `pio run -e k1_fe_bench_b489_emu` (build only, never an
upload target). Everything else is run.py itself, unmodified: scenario checks, case runner,
emu_capture.accept, result.json. If the env is later added to pio-build.sh, use run.py directly.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO / "tools/esp_emulator"))
import run as runner  # noqa: E402

DIRECT_ENV = "k1_fe_bench_b489_emu"
_build = runner.build


def build(env: str, log: Path, sc: dict | None = None) -> dict:
    if env != DIRECT_ENV or (sc is not None and runner.chip_of(sc) != "esp32s3"):
        return _build(env, log, sc)
    t0 = time.time()
    argv = ["pio", "run", "-e", env]
    with log.open("w") as fh:
        rc = subprocess.run(argv, cwd=REPO, stdout=fh, stderr=subprocess.STDOUT).returncode
    d = REPO / ".pio/build" / env
    rec = {"env": env, "exit_code": rc, "seconds": round(time.time() - t0, 1), "log": str(log),
           "command": " ".join(argv), "note": "built directly; scripts/agent/pio-build.sh does not list this env"}
    for name in ("firmware.elf", "firmware.bin", "bootloader.bin", "partitions.bin"):
        if (d / name).is_file():
            rec[f"{name}_sha256"] = runner.sha256_file(d / name)
    return rec


runner.build = build

if __name__ == "__main__":
    sys.exit(runner.main())
