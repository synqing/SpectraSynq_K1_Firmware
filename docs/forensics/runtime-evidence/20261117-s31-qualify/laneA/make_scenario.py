#!/usr/bin/env python3
"""Lane A scenario generator (S31 qualification, 17 Nov 2026).

One case table, written once. Each output scenario binds that same table to one chip and one
build profile; nothing else differs between the files (checked by --diff).

    python3 make_scenario.py assets  --asset-dir <dir>            # fixed-seed PCM, written once
    python3 make_scenario.py scenario --chip esp32s3|esp32s31 --profile fe|bench \
        --asset-dir <repo-relative dir> --tool-lock <path> --cases a,b,... --out <file.json>

The PCM is generated once from a fixed seed and pinned by sha256 in the scenario, so both chips
read the same bytes. Levels are in raw IM69D int16 counts as the fixture injects them
(im69d_samples_i16); the firmware multiplies by K1_MIC_IM69D_INPUT_GAIN = 8 before its peak
measure, so raw peak 3-11 reads as max_raw 24-88 (silicon rest numbers, 17 Nov 2026).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

RATE = 12800
SEED = 20261117

MAINTAINED = Path(__file__).resolve().parents[5] / "tools/esp_emulator/s31_music_regression.json"


def _noise(rng, n, sigma_lo, sigma_hi, clip):
    """White Gaussian noise whose level wanders slowly between two sigmas (about 0.3 Hz)."""
    t = np.arange(n) / RATE
    wander = 0.5 + 0.5 * np.sin(2 * math.pi * 0.31 * t + rng.uniform(0, 6.28)) * np.sin(
        2 * math.pi * 0.13 * t + rng.uniform(0, 6.28))
    sigma = sigma_lo + (sigma_hi - sigma_lo) * np.clip(wander, 0.0, 1.0)
    x = rng.normal(0.0, 1.0, n) * sigma
    return np.clip(np.rint(x), -clip, clip)


def _tone(n, amp, ramp_ms=20):
    t = np.arange(n) / RATE
    x = amp * np.sin(2 * math.pi * 1000.0 * t)
    r = int(RATE * ramp_ms / 1000)
    if r == 0:
        return x
    env = np.ones(n)
    env[:r] = 0.5 - 0.5 * np.cos(math.pi * np.arange(r) / r)
    env[-r:] = env[:r][::-1]
    return x * env


def build_pcm() -> dict[str, np.ndarray]:
    rng = np.random.default_rng(SEED)
    n4 = 4 * RATE
    out = {}
    # Silicon rest: raw_i16_abs_peak 3-8, raw_i16_rms 1.0-6.7 -> max_raw 24-89, rms_raw 0.0005-0.0009.
    out["low4"] = _noise(rng, n4, 1.3, 3.4, 11)
    # 1 kHz tone well above SSL (raw amplitude 60 -> max_raw about 480-560), on the same floor.
    out["tone_loud4"] = np.clip(np.rint(_tone(n4, 60.0) + _noise(rng, n4, 1.3, 3.4, 11)), -32768, 32767)
    # 1 kHz tone at the level the silicon read from laptop speakers (max_raw 53-65, below SSL 120).
    out["tone_soft4"] = np.clip(np.rint(_tone(n4, 4.5) + _noise(rng, n4, 1.0, 1.6, 4)), -8, 8)
    # Steady floor just above SSL: per-hop raw peak about 16-25 -> max_raw about 130-200 (< 210),
    # RMS about 0.0017 (< 0.04), peak-to-mean well under 2.10.
    out["straddle4"] = _noise(rng, n4, 6.4, 7.6, 25)
    # --- second stream (added after step 1; the four arrays above are unchanged) ---------------
    # Step 1 showed the level model above missed CONFIG.SENSITIVITY = 2.4: max_raw = raw x 8 x 2.4
    # = raw x 19.2, so "low4" reads max_raw 58-211 (straddles SSL 120), not 24-89.
    # Silicon rest (bench env, peak and RMS measured after the 110 Hz high-pass): max_raw 24-89
    # -> band-limited raw peak 1.3-4.6; rms_raw 0.0005-0.0009 -> raw RMS 0.85-1.5. The unfiltered
    # raw statistics (raw_i16_abs_peak 3-8, raw_i16_rms 1.0-6.7, peak/RMS about 1.8) need a slow
    # offset under that noise: a wandering 1-5 count level far below 110 Hz.
    rng2 = np.random.default_rng(SEED + 1)
    t = np.arange(n4) / RATE

    def slow(phase):
        return 2.8 + 1.8 * np.sin(2 * math.pi * 0.25 * t + phase) + 0.7 * np.sin(2 * math.pi * 1.75 * t + 2.1 * phase)

    def floor_ac(lo, hi):
        t2 = np.arange(n4) / RATE
        w = 0.5 + 0.5 * np.sin(2 * math.pi * 0.25 * t2 + rng2.uniform(0, 6.28))
        return rng2.normal(0.0, 1.0, n4) * (lo + (hi - lo) * w)

    out["rest4"] = np.rint(slow(0.7) + floor_ac(0.75, 1.35))
    # 1 kHz tone at the level the silicon read from laptop speakers: max_raw 53-65 against 34-41
    # at rest, i.e. about 1.5 raw counts of tone on the same floor.
    out["tone_sil4"] = np.rint(slow(0.7) + floor_ac(0.75, 1.0) + _tone(n4, 1.5))
    # --- third stream (added 13:50Z for the orchestrator's extra cases; everything above unchanged) ---
    rng3 = np.random.default_rng(SEED + 2)
    hold = _tone(n4, 8.6, ramp_ms=0) + rng3.normal(0.0, 0.25, n4)          # per-hop raw peak 8-9 -> max_raw about 154-173
    out["tone_hold4"] = np.rint(hold)
    ramp = np.clip(t / 3.0, 0.0, 1.0)                                       # 3 s linear fade-in, no sharp start
    out["tone_hold_fadein4"] = np.rint(_tone(n4, 8.6, ramp_ms=0) * ramp + rng3.normal(0.0, 0.25, n4))
    out["rest_steady4"] = np.rint(slow(0.7) + rng3.normal(0.0, 1.0, n4))   # rest-level floor, constant noise level
    return {k: v.astype(np.int16) for k, v in out.items()}


def _hp_stats(pcm) -> dict:
    """What the bench env measures: peak and RMS after its one-pole 110 Hz high-pass, x19.2."""
    a = RATE / (RATE + 2 * math.pi * 110.0)
    x = pcm.astype(np.float64) * 19.2
    y = np.zeros_like(x)
    prev_y = prev_x = 0.0
    for i, v in enumerate(x):
        prev_y = a * (prev_y + v - prev_x)
        prev_x = v
        y[i] = prev_y
    hops = y[: len(y) // 96 * 96].reshape(-1, 96)
    pk = np.abs(hops).max(axis=1)
    rms = np.sqrt((hops ** 2).mean(axis=1)) / 32768.0
    return {"bench_highpassed_max_raw_min_p50_max": [round(float(pk.min()), 1), round(float(np.median(pk)), 1),
                                                    round(float(pk.max()), 1)],
            "bench_highpassed_rms_raw_min_p50_max": [round(float(rms.min()), 5), round(float(np.median(rms)), 5),
                                                    round(float(rms.max()), 5)]}


def write_assets(asset_dir: Path) -> None:
    asset_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"seed": SEED, "rate_hz": RATE, "generator": "make_scenario.py assets", "assets": {}}
    for name, pcm in build_pcm().items():
        path = asset_dir / f"lane_a_{name}.inc"
        vals = pcm.tolist()
        if path.exists():
            # Written once. A later call may only add new assets; an existing file must still be
            # exactly what this generator produces.
            import re as _re
            body = path.read_text()
            body = body[body.index("{") + 1:body.rindex("}")]
            have = [int(v) for v in _re.findall(r"-?\d+", body)]
            if have != vals:
                raise SystemExit(f"{path} exists and differs from the generator output")
        else:
            lines = [",".join(str(v) for v in vals[i:i + 32]) for i in range(0, len(vals), 32)]
            path.write_text(f"// Lane A synthetic PCM '{name}', {len(vals)} samples, mono 12800 Hz, seed {SEED}.\n"
                            "static const int16_t lane_a_pcm[] = {\n" + ",\n".join(lines) + "\n};\n")
        a = np.abs(pcm.astype(np.int64))
        hops = pcm[: len(pcm) // 96 * 96].reshape(-1, 96).astype(np.float64)
        hop_peak = np.abs(hops).max(axis=1)
        hop_rms = np.sqrt((hops ** 2).mean(axis=1))
        manifest["assets"][name] = {
            "file": path.name, "samples": len(vals), "pcm_sha256": hashlib.sha256(pcm.tobytes()).hexdigest(),
            "raw_abs_peak": int(a.max()),
            "per_hop_raw_peak_min_p50_max": [float(hop_peak.min()), float(np.median(hop_peak)), float(hop_peak.max())],
            "per_hop_raw_rms_min_p50_max": [round(float(hop_rms.min()), 2), round(float(np.median(hop_rms)), 2),
                                            round(float(hop_rms.max()), 2)],
            "full_band_max_raw_x19p2_min_p50_max": [round(float(hop_peak.min()) * 19.2, 1),
                                                    round(float(np.median(hop_peak)) * 19.2, 1),
                                                    round(float(hop_peak.max()) * 19.2, 1)],
            **_hp_stats(pcm),
        }
    (asset_dir / "lane_a_assets.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print(json.dumps(manifest, indent=1))


EPOCH = {"policy": "declared", "us": 1000000}


def case_table() -> tuple[dict, dict]:
    """assets (concat only; the c_array_inc bases are added per asset dir) and cases."""
    def rest(a, b):
        return {"asset": "rest4", "from_ms": a, "to_ms": b, "label": "rest level (silicon rest numbers)"}

    def hot(a, b):
        return {"asset": "low4", "from_ms": a, "to_ms": b, "label": "floor about 2.4x rest: raw peak straddles SSL"}

    def steady(a, b):
        return {"asset": "straddle4", "from_ms": a, "to_ms": b, "label": "steady noise, raw peak about 2-4x SSL"}

    burst = {"asset": "tone_loud4", "from_ms": 0, "to_ms": 300, "label": "0.3 s burst: 'a sound arrives'"}
    assets = {
        "silence": {"kind": "concat", "qualification": "synthetic_diagnostic",
                    "segments": [{"zeros_ms": 8100, "label": "digital silence"}],
                    "origin": "8.100 s of zeros = 1080 hops."},
        "rest12": {"kind": "concat", "qualification": "synthetic_diagnostic",
                   "segments": [rest(0, 4000), rest(0, 4000), rest(0, 4000)],
                   "origin": "12.000 s = 1600 hops of the 4 s rest-level floor, three times."},
        "tone_loud_seq": {"kind": "concat", "qualification": "synthetic_diagnostic",
                          "segments": [rest(0, 4000), rest(0, 2000),
                                       {"asset": "tone_loud4", "from_ms": 0, "to_ms": 4000,
                                        "label": "1 kHz tone, raw amplitude 60 (max_raw about 1150)"},
                                       rest(0, 4000), rest(0, 4000), rest(0, 4000)],
                          "origin": "6 s rest level, 4 s tone above SSL, 12 s rest level = 22.000 s = 2933.33 hops."},
        "tone_soft_seq": {"kind": "concat", "qualification": "synthetic_diagnostic",
                          "segments": [rest(0, 4000), rest(0, 2000),
                                       {"asset": "tone_sil4", "from_ms": 0, "to_ms": 4000,
                                        "label": "1 kHz tone at the silicon laptop-speaker level (below SSL)"},
                                       rest(0, 4000), rest(0, 4000), rest(0, 4000)],
                          "origin": "6 s rest level, 4 s tone below SSL, 12 s rest level = 22.000 s."},
        "floor_above_ssl_seq": {"kind": "concat", "qualification": "synthetic_diagnostic",
                                "segments": [hot(0, 4000), hot(0, 4000), hot(0, 1000), burst, hot(0, 4000), hot(0, 2900)],
                                "origin": "9.0 s floor straddling SSL, 0.3 s burst, 6.9 s floor = 16.200 s = 2160 hops."},
        "steady_noise_seq": {"kind": "concat", "qualification": "synthetic_diagnostic",
                             "segments": [steady(0, 4000), steady(0, 4000), steady(0, 1000), burst, steady(0, 4000),
                                          steady(0, 2900)],
                             "origin": "9.0 s steady noise above SSL, 0.3 s burst, 6.9 s noise = 16.200 s = 2160 hops."},
    }
    cases = {
        "a-silence": {"purpose": "(a) Digital silence, 8.1 s. Secondary on its default mode 18.",
                      "pcm": "silence", "epoch": EPOCH, "trace_novelty": True},
        "b-rest": {"purpose": "(b) Very low level matching the silicon rest numbers, 12 s.",
                   "pcm": "rest12", "epoch": EPOCH, "trace_novelty": True},
        "c-tone-loud": {"purpose": "(c) 6 s rest level, 4 s 1 kHz tone above SSL, 12 s rest level. Captured from 1.5 s "
                                   "before the tone to 9.5 s after it (2000 frames, every hop).",
                        "pcm": "tone_loud_seq", "epoch": EPOCH, "partial_hop": "zero_pad", "trace_novelty": True,
                        "capture": {"start_hop": 600, "end_hop": 2600, "every": 1}},
        "c2-tone-soft": {"purpose": "(c2) Same sequence with the tone at the level the silicon read (below SSL).",
                         "pcm": "tone_soft_seq", "epoch": EPOCH, "partial_hop": "zero_pad", "trace_novelty": True,
                         "capture": {"start_hop": 600, "end_hop": 2600, "every": 1}},
        "d-music": {"purpose": "(d) Maintained real-music passage (music_chorus), 12 s preroll then 10 s captured, as music-a.",
                    "pcm": "music_chorus", "epoch": EPOCH, "partial_hop": "zero_pad", "trace_novelty": True,
                    "capture": {"start_hop": 1600, "end_hop": 2934, "every": 1}},
        "e-music-gap": {"purpose": "(e) Maintained music / 3 s zero section / music composite (startup_quiet_return) on the "
                                   "declared 1.0 s epoch; hops 134-2133 captured, every hop.",
                        "pcm": "startup_quiet_return", "epoch": EPOCH, "partial_hop": "zero_pad", "trace_novelty": True,
                        "capture": {"start_hop": 134, "end_hop": 2134, "every": 1}},
        "f-floor-above-ssl": {"purpose": "(f) Floor about 2.4x the rest level, raw peak straddling SSL (max_raw about 58-211), "
                                         "RMS far below the silence threshold: 9 s, a 0.3 s burst, then 6.9 s more. "
                                         "Tests the halt state of mode 18. Hops 160-2159 captured.",
                              "pcm": "floor_above_ssl_seq", "epoch": EPOCH, "trace_novelty": True,
                              "capture": {"start_hop": 160, "end_hop": 2160, "every": 1}},
        "g-steady-noise": {"purpose": "(g) Steady noise with raw peak about 2-4x SSL (max_raw about 250-480) and a low "
                                      "peak-to-mean ratio: 9 s, a 0.3 s burst, then 6.9 s more. Hops 160-2159 captured.",
                           "pcm": "steady_noise_seq", "epoch": EPOCH, "trace_novelty": True,
                           "capture": {"start_hop": 160, "end_hop": 2160, "every": 1}},
    }
    return assets, cases


EXTRA_BASE = ("tone_hold4", "tone_hold_fadein4", "rest_steady4")


def extra_table() -> tuple[dict, dict]:
    """Cases added after the first matrix (orchestrator request, 17 Nov 2026 13:48Z)."""
    def hold(a, b):
        return {"asset": "tone_hold4", "from_ms": a, "to_ms": b, "label": "steady 1 kHz tone, max_raw about 154-173"}

    def steady(a, b):
        return {"asset": "rest_steady4", "from_ms": a, "to_ms": b, "label": "rest level, constant noise level"}

    assets = {
        "hold_seq": {"kind": "concat", "qualification": "synthetic_diagnostic",
                     "segments": [{"asset": "tone_hold_fadein4", "from_ms": 0, "to_ms": 4000, "label": "3 s linear fade-in, then steady"},
                                  hold(0, 4000), hold(0, 4000), hold(0, 4000), hold(0, 4000),
                                  {"asset": "tone_loud4", "from_ms": 0, "to_ms": 300, "label": "0.3 s burst, max_raw about 1,150"},
                                  hold(0, 4000), hold(0, 4000), hold(0, 4000), hold(0, 2950)],
                     "origin": "20.0 s steady low tone (3 s fade-in), 0.3 s burst, 14.95 s steady low tone = 35.250 s = 4700 hops."},
        "rest_steady16": {"kind": "concat", "qualification": "synthetic_diagnostic",
                          "segments": [steady(0, 4000), steady(0, 4000), steady(0, 4000), steady(0, 4000)],
                          "origin": "16.000 s = 2133.33 hops of a rest-level floor with a constant noise level."},
    }
    cases = {
        "b2-rest-steady": {"purpose": "(b2) Rest level with a constant noise level, 16 s; hops 134-2133 captured.",
                           "pcm": "rest_steady16", "epoch": EPOCH, "partial_hop": "zero_pad", "trace_novelty": True,
                           "capture": {"start_hop": 134, "end_hop": 2134, "every": 1}},
        "h-hold-a": {"purpose": "(h, window a) Steady low tone between SSL and the break level, faded in over 3 s: hops 0-1999 "
                                "(0-15 s of audio).",
                     "pcm": "hold_seq", "epoch": EPOCH, "trace_novelty": True,
                     "capture": {"start_hop": 0, "end_hop": 2000, "every": 1}},
        "h-hold-b": {"purpose": "(h, window b) Same input: hops 2300-4299 (17.25-32.25 s), across the 0.3 s burst at 20.0 s.",
                     "pcm": "hold_seq", "epoch": EPOCH, "trace_novelty": True,
                     "capture": {"start_hop": 2300, "end_hop": 4300, "every": 1}},
    }
    return assets, cases


PROFILES = {
    # profile -> chip -> (emulator env, product env used only for run.py's product-build check)
    "fe": {"esp32s3": ("k1_fe_emu", "k1_fe"), "esp32s31": ("k1_fe_emu", "k1_fe")},
    "bench": {"esp32s3": ("k1_fe_bench_b489_emu", "k1_fe_bench_b489"),
              "esp32s31": ("k1_s31_zero_bench_emu", "k1_fe_bench_b489")},
}
ADAPTERS = {
    "fe": ["K1_RENDER_TRACE_V1", "K1_EMU_FIXTURE", "K1_EMU_SKIP_EMIT", "K1_EMU_UART0", "K1_EMU_FE_MIC_ONLY",
           "K1_EMU_ONSET_TRACE", "K1_EMU_SPECTRUM_TRACE"],
    "bench": None,  # filled from the env definitions when the bench envs exist
}


def scenario(chip: str, profile: str, asset_dir: str, tool_lock: str, case_ids: list[str], pytest_sel: list[str],
             bench_adapters: list[str] | None = None, s31_product: str | None = None, extra: bool = False) -> dict:
    base = json.loads(MAINTAINED.read_text())
    emu_env, product_env = PROFILES[profile][chip]
    if s31_product and chip == "esp32s31":
        product_env = s31_product
    prof = base["profile"]
    prof["env"] = emu_env
    prof["product_env"] = product_env
    adapters = ADAPTERS[profile] or bench_adapters
    prof["adapter_flags"] = list(adapters)
    forbidden = set(base["profile"]["forbidden_in_product"]) | set(adapters)
    if profile == "bench":
        forbidden.discard("K1_RENDER_TRACE_V1")  # the bench product env carries the render trace itself
    prof["forbidden_in_product"] = sorted(forbidden)
    prof["emulator"]["chip"] = chip
    prof["emulator"]["psram"] = "16M" if chip == "esp32s31" else "8M"
    if profile == "bench":
        prof["trace"]["native_order"] = ("bench single-wire WS2812 path: final 8-bit leds_out / leds_out_secondary bytes "
                                         "(after gamma, quantisation and temporal dithering), each widened x257 to 16 bits "
                                         "and laid out G16BE R16BE B16BE; the rgb16hex dump is R16 G16 B16")
        prof["trace"]["boundary"] = ("leds_out and leds_out_secondary immediately before FastLED.show() "
                                     "(K1_RTRACE_DUAL_WS2812_V1; submission suppressed by K1_EMU_SKIP_EMIT)")
        prof["limiter"] = ("Bench WS2812 path: FastLED's own brightness and power limit apply inside show(), after the "
                           "captured bytes; the fixture records the scale FastLED would apply per frame (limit_scale).")
    else:
        prof["limiter"] = ("K1-FE-Gx: k1_fe_gx_led_scale applies one logical RGB16 scale over both edges before 48-bit "
                           "packing; the fixture records that scale and each edge's pre-limit CRC per frame (GX lines).")
    cat_assets, cat_cases = case_table()
    inc = {}
    manifest = json.loads((Path(__file__).resolve().parents[5] / asset_dir / "lane_a_assets.json").read_text())
    for name, rec in manifest["assets"].items():
        if (name in EXTRA_BASE) and not extra:
            continue          # the first-matrix scenario files stay byte-identical
        inc[name] = {"kind": "c_array_inc", "path": f"{asset_dir}/{rec['file']}", "sha256": rec["pcm_sha256"],
                     "samples": rec["samples"], "qualification": "synthetic_diagnostic",
                     "origin": f"Lane A synthetic PCM, fixed seed {manifest['seed']}, raw IM69D int16 counts."}
    assets = {**inc, **cat_assets}
    if extra:
        x_assets, x_cases = extra_table()
        assets.update(x_assets)
        cat_cases = {**cat_cases, **x_cases}
    for k in ("loreen_src", "music_chorus", "startup_quiet_return"):
        assets[k] = base["assets"][k]
    # Same fixture and source bytes (source_sha256 unchanged and checked by run.py); the maintained
    # inventory's ~/Downloads location no longer holds the file, so a local inventory names where it is.
    assets["loreen_src"]["inventory"] = f"{asset_dir.rsplit('/', 1)[0]}/lane_a_music_inventory.json"
    sc = {
        "schema": "k1-emu-scenario/2",
        "name": f"s31-qualify-lane-a-{profile}-{chip}" + ("-extra" if extra else ""),
        "description": ("Lane A of the ESP32-S31 qualification (17 Nov 2026): the same cases on both chips, secondary on "
                        "its default mode 18 (Waveform Tempo), both LED edges captured every hop. Simulated, not hardware. "
                        f"Chip {chip}, profile {profile} (emulator env {emu_env})."),
        "profile": prof,
        "tool_lock": tool_lock,
        "time": base["time"],
        "assets": assets,
        "compositions": {},
        "cases": {cid: cat_cases[cid] for cid in case_ids},
        "comparisons": [],
        "suites": {"default": list(case_ids)},
        "host_checks": {"pytest": pytest_sel, "builds": []},
        "fields_doc": {"readme": "tools/esp_emulator/README.md", "deferred": []},
    }
    return sc


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("assets")
    a.add_argument("--asset-dir", required=True)
    s = sub.add_parser("scenario")
    s.add_argument("--chip", required=True, choices=("esp32s3", "esp32s31"))
    s.add_argument("--profile", required=True, choices=("fe", "bench"))
    s.add_argument("--asset-dir", required=True, help="repo-relative directory holding lane_a_*.inc")
    s.add_argument("--tool-lock", default="tool-lock.json")
    s.add_argument("--cases", default="a-silence,b-rest,c-tone-loud,c2-tone-soft,d-music,e-music-gap,f-floor-above-ssl,g-steady-noise")
    s.add_argument("--pytest", default="tests/test_esp_emulator_acceptance.py")
    s.add_argument("--bench-adapters", default="")
    s.add_argument("--s31-product", default="")
    s.add_argument("--extra", action="store_true", help="the cases added after the first matrix (b2, h)")
    s.add_argument("--out", required=True)
    args = ap.parse_args()
    if args.cmd == "assets":
        write_assets(Path(args.asset_dir))
        return 0
    sc = scenario(args.chip, args.profile, args.asset_dir.rstrip("/"), args.tool_lock, args.cases.split(","),
                  [p for p in args.pytest.split(",") if p],
                  [f for f in args.bench_adapters.split(",") if f] or None, args.s31_product or None, args.extra)
    Path(args.out).write_text(json.dumps(sc, indent=1) + "\n")
    print(args.out, hashlib.sha256(Path(args.out).read_bytes()).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
