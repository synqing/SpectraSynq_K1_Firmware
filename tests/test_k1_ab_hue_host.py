"""K1 A/B bench colour shift: host proof against the production rule text.

Compiles visual/k1_ab_hue_core.h with the unchanged process_color_shift() body
extracted from visual/led_utilities.h (today's rule and the K1_HUE_DRIVE_EQ_V1
rule) and checks: drive 0 / drive 1 match those rules exactly; drive 1 and
drive 2 have equal mean advance; equal settings keep both edges identical;
edge A's settings never change edge B; pal_map=1 has no jump at either end.
"""
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
VISUAL = ROOT / "SPECTRASYNQ_K1_FIRMWARE/visual"


def _fixedpoints():
    for env in sorted((ROOT / ".pio/libdeps").glob("*")):
        src = env / "FixedPoints/src"
        if (src / "FixedPointsCommon.h").is_file():
            return src
    raise AssertionError("no .pio/libdeps env holds FixedPoints; build any env once")


def _function(source, signature):
    start = source.index(signature)
    brace = source.index("{", start)
    depth = 0
    for pos in range(brace, len(source)):
        depth += (source[pos] == "{") - (source[pos] == "}")
        if depth == 0:
            return source[start:pos + 1]
    raise AssertionError("unbalanced production function")


def test_ab_hue_core_matches_production_rules(tmp_path):
    (tmp_path / "Arduino.h").write_text("#pragma once\n#include <stdint.h>\n")
    production = (VISUAL / "led_utilities.h").read_text()
    (tmp_path / "prod_shift.h").write_text(
        _function(production, "inline void process_color_shift() {") + "\n")
    compiler = shutil.which("g++-16") or shutil.which("g++")
    assert compiler is not None, "GCC host C++ compiler required for FixedPoints"
    binary = tmp_path / "ab_hue"
    command = [compiler, "-std=c++17", "-O1", "-Wall", "-Wextra", "-Werror",
               "-Wno-unused-variable", "-fno-exceptions", "-fno-rtti",
               "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
               f"-I{tmp_path}", f"-I{VISUAL}", f"-I{_fixedpoints()}",
               str(Path(__file__).with_suffix(".cpp")), "-o", str(binary)]
    build = subprocess.run(command, capture_output=True, text=True)
    assert build.returncode == 0, build.stdout + build.stderr
    for args in (["0"], ["1"], ["2"], ["3"], []):
        run = subprocess.run([str(binary), *args], capture_output=True, text=True)
        print(run.stdout, end="")
        assert run.returncode == 0, run.stdout + run.stderr
        assert "RESULT PASS" in run.stdout
