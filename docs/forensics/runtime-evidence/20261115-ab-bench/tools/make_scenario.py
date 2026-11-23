#!/usr/bin/env python3
"""Build the A/B bench emulator scenario (k1-emu-scenario/2) for six real tracks.

Each track gets a 22 s excerpt (its loudest 22 s by RMS), converted the way
s3_music_regression.json converts Loreen. Loud cases normalise the excerpt
peak to 4096 (-18 dBFS, the scenario's loud-playback level); quiet cases to
1024 (-30 dBFS). Three A/B pairs run on every track:
  pal   A and B SPECTRUM RIVER (14), palette mode on: A pal_map=0, B pal_map=1
  drive A and B BLOOM (3):                              A hue_drive=0, B hue_drive=2
  bloom A BLOOM (3) vs B SB 3.2.0 BLOOM (38), Prism 1 and Bulb 0.15 on both edges
Plus: boot (defaults, no commands) and an isolation pair (edge A's settings
change at hop 2000; edge B must not change).
"""
import array
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path("/Users/spectrasynq/SpectraSynq_K1_Firmware")
HERE = Path(__file__).resolve().parent
RATE = 12800

TRACKS = [
    # id, path, loudness level, label
    ("loreen", "/Users/spectrasynq/Downloads/Loreen-My-Heart-Is-Refusing-Me.mp3", "loud",
     "Loreen - My Heart Is Refusing Me"),
    ("valhalla", "/Users/spectrasynq/Workspace_Management/Software/AceStep-Eval/Songs/02-Collapz-The-Valhalla-King.mp3",
     "loud", "Collapz - The Valhalla King"),
    ("mammoth", "/Users/spectrasynq/Workspace_Management/Software/YT_Saver/Dimitri Vegas & Like Mike - Mammoth.mp3",
     "loud", "Dimitri Vegas & Like Mike - Mammoth"),
    ("anchor", "/Users/spectrasynq/Workspace_Management/Software/YT_Saver/Ahmed Spins - Anchor Point.mp3",
     "loud", "Ahmed Spins - Anchor Point"),
    ("secretgame", "/Users/spectrasynq/Workspace_Management/Software/YT_Saver/Ania Kanwan - The Secret Game (Piosenka z filmu Ukryta Gra).mp3",
     "quiet", "Ania Kanwan - The Secret Game"),
    ("moonlight", "/Users/spectrasynq/Workspace_Management/Software/YT_Saver/Moonlight - Where are you now.mp3",
     "quiet", "Moonlight - Where are you now"),
]
GAIN = {"loud": 4096, "quiet": 1024}

PAIRS = {
    "pal": ["set_mode=14", "secondary_mode=14", "palette_mode=true", "secondary_palette_mode=true",
            "palette_index=12", "secondary_palette_index=12",
            "secondary_control=false", "pal_map=0", "secondary_control=true", "pal_map=1"],
    "drive": ["set_mode=3", "secondary_mode=3",
              "secondary_control=false", "hue_drive=0", "secondary_control=true", "hue_drive=2"],
    "bloom": ["set_mode=3", "secondary_mode=38", "prism_count=1", "secondary_prism_count=1",
              "secondary_control=false", "bulb_opacity=0.15", "secondary_control=true", "bulb_opacity=0.15"],
    # Plain: no prism, no bulb on either edge (3.2.0's own defaults have neither).
    "plain": ["set_mode=3", "secondary_mode=38", "prism_count=0", "secondary_prism_count=0"],
}
ISO_BASE = ["set_mode=3", "secondary_mode=3", "secondary_control=true", "hue_drive=2"]
ISO_CHANGE_HOP = 2000
ISO_CHANGE = ["secondary_control=false", "hue_drive=1", "hue_speed=3", "pal_map=1"]


def loudest_window_ms(src: Path, win_s: int = 22) -> tuple[int, float, float]:
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(src), "-map", "0:a:0", "-ac", "1",
                          "-ar", str(RATE), "-f", "s16le", "-acodec", "pcm_s16le", "-"],
                         capture_output=True, check=True).stdout
    s = array.array("h"); s.frombytes(raw)
    per = []
    for i in range(0, len(s) - RATE, RATE):
        seg = s[i:i + RATE]
        per.append((sum(x * x for x in seg[::8]) / (len(seg) / 8)) ** 0.5)
    best, bi = -1.0, 0
    for i in range(0, max(1, len(per) - win_s)):
        m = sum(per[i:i + win_s]) / win_s
        if m > best:
            best, bi = m, i
    return bi * 1000, best, len(s) / RATE


def main() -> int:
    base = json.loads((REPO / "tools/esp_emulator/s3_music_regression.json").read_text())
    inv = {"schema_version": 1, "description": "A/B bench track list (15 Nov 2026). Private local files; never published.",
           "fixtures": []}
    sc = {k: base[k] for k in ("schema", "time", "fields_doc")}
    sc["name"] = "k1-ab-bench-20261115"
    sc["description"] = __doc__.strip().splitlines()[0]
    prof = dict(base["profile"])
    prof["env"] = "k1_main_rpl_ab_bench_emu"
    prof["product_env"] = "k1_main_rpl_ab_bench"
    sc["profile"] = prof
    sc["tool_lock"] = str(REPO / "tools/esp_emulator/tool-lock.json")
    sc["assets"] = {"smoke": base["assets"]["smoke"]}
    sc["compositions"] = {}
    sc["cases"] = {"smoke-a": base["cases"]["smoke-a"], "smoke-b": base["cases"]["smoke-b"]}
    sc["comparisons"] = [{"id": "repeat-smoke", "kind": "equal", "a": "smoke-a", "b": "smoke-b",
                          "criterion": "SW02", "label": "fresh repeat, strict equivalence"}]
    sc["planted"] = {"base_case": "smoke-a"}
    sc["historical"] = []
    sc["host_checks"] = {"pytest": [], "builds": [], "requires_git": []}
    capture = {"start_hop": 1600, "end_hop": 2934, "every": 1}
    suite = ["smoke-a", "smoke-b"]
    picks = []
    for tid, path, level, label in TRACKS:
        src = Path(path)
        start_ms, rms, dur = loudest_window_ms(src)
        picks.append({"track": tid, "label": label, "level": level, "start_ms": start_ms,
                      "rms_12k8": round(rms, 1), "duration_s": round(dur, 1)})
        inv["fixtures"].append({"id": f"ab_{tid}", "status": "active", "path": path, "required": False,
                                "fixture_type": "real_music", "title": label})
        sc["assets"][f"{tid}_src"] = {
            "kind": "inventory_excerpt", "inventory": str(HERE / "ab_tracks_inventory.json"),
            "fixture_id": f"ab_{tid}", "excerpt": {"start_ms": start_ms, "duration_ms": 22000},
            "conversion": {"tool": "ffmpeg", "rate_hz": RATE, "channels": 1, "downmix": "ffmpeg -ac 1 (mean of L/R)",
                           "resampler": "ffmpeg default (swr)",
                           "gain": {"peak": GAIN[level], "rule": f"{level}: excerpt peak {GAIN[level]}"}},
            "qualification": "real_music", "origin": f"{label}; loudest 22 s by RMS starts at {start_ms} ms."}
        sc["assets"][f"{tid}_pcm"] = {"kind": "concat", "qualification": "real_music",
                                      "segments": [{"asset": f"{tid}_src", "from_ms": 0, "to_ms": 22000,
                                                    "label": f"original {start_ms / 1000:.1f}-{start_ms / 1000 + 22:.1f} s"}],
                                      "origin": f"{label}, 22.000 s at {level} level."}
        for pair, cmds in PAIRS.items():
            cid = f"{tid}-{pair}"
            sc["cases"][cid] = {"purpose": f"A/B {pair} on {label} ({level}).", "pcm": f"{tid}_pcm",
                                "epoch": {"policy": "declared", "us": 1000000}, "capture": capture,
                                "partial_hop": "zero_pad", "trace_novelty": True,
                                "commands": [{"hop": 0, "text": t} for t in cmds]}
            suite.append(cid)
    # Boot (defaults) and isolation, on the first track.
    t0 = TRACKS[0][0]
    sc["cases"]["boot"] = {"purpose": "Defaults, no commands: must equal today's k1_main_rpl_emu output.",
                           "pcm": f"{t0}_pcm", "epoch": {"policy": "declared", "us": 1000000},
                           "capture": capture, "partial_hop": "zero_pad", "trace_novelty": True}
    iso = {"pcm": f"{t0}_pcm", "epoch": {"policy": "declared", "us": 1000000}, "capture": capture,
           "partial_hop": "zero_pad", "trace_novelty": True}
    sc["cases"]["iso-base"] = {**iso, "purpose": "Isolation base: A and B BLOOM, B hue_drive=2.",
                               "commands": [{"hop": 0, "text": t} for t in ISO_BASE]}
    sc["cases"]["iso-a"] = {**iso, "purpose": f"Isolation: edge A drive/speed/map change at hop {ISO_CHANGE_HOP}.",
                            "commands": [{"hop": 0, "text": t} for t in ISO_BASE] +
                                        [{"hop": ISO_CHANGE_HOP, "text": t} for t in ISO_CHANGE]}
    sc["comparisons"].append({"id": "iso-edge-a", "kind": "isolation", "a": "iso-base", "b": "iso-a", "edge": "A",
                              "from_hop": ISO_CHANGE_HOP, "criterion": "SW05",
                              "label": "edge A settings change; edge B must not change"})
    suite += ["boot", "iso-base", "iso-a"]
    sc["suites"] = {"default": suite}
    (HERE / "ab_tracks_inventory.json").write_text(json.dumps(inv, indent=1))
    (HERE / "ab_bench_scenario.json").write_text(json.dumps(sc, indent=1))
    (HERE / "track_picks.json").write_text(json.dumps(picks, indent=1))
    print(json.dumps(picks, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
