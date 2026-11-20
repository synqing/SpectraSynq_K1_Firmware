#!/usr/bin/env python3
"""Score an A/B bench emulator run: per case and per edge, from the captured
packed-wire frames (rtrace, both edges) plus the N/R side lines.

usage: analyse_ab.py <run_dir> [<boot_base_run_dir>]
Writes <run_dir>/ab_scores.json and prints a table.
"""
import colorsys
import json
import math
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, "/Users/spectrasynq/SpectraSynq_K1_Firmware/tools/esp_emulator")
import emu_capture as ec  # noqa: E402


def edge_px(wire: bytes):
    return ec.wire_to_rgb16(wire)


LIT_FLOOR = 8 * 257  # repo convention (palette_coverage_gate.py LIT_THRESHOLD = 8 of 255)


def light_stats(px):
    """(share of pixels with max(R,G,B) > 8/255 of full scale, mean of (R+G+B)/3 as a fraction of full scale)."""
    lit = sum(1 for r, g, b in px if max(r, g, b) > LIT_FLOOR)
    light = sum(r + g + b for r, g, b in px) / (3.0 * 65535.0)
    return lit / len(px), light / len(px)


def frame_stats(px):
    """Mean level 0..1, lit fraction, value-weighted circular-mean hue (deg) or None."""
    tot = lit = 0
    sx = sy = wsum = 0.0
    for r, g, b in px:
        v = max(r, g, b) / 65535.0
        tot += v
        if v > 0.02:
            lit += 1
            h, s, _ = colorsys.rgb_to_hsv(r / 65535.0, g / 65535.0, b / 65535.0)
            w = v * s
            sx += w * math.cos(2 * math.pi * h)
            sy += w * math.sin(2 * math.pi * h)
            wsum += w
    hue = None
    if wsum > 1e-6 and math.hypot(sx, sy) / wsum > 0.2:
        hue = (math.degrees(math.atan2(sy, sx)) + 360.0) % 360.0
    return tot / len(px), lit / len(px), hue


def dhue(a, b):
    d = abs(a - b) % 360.0
    return min(d, 360.0 - d)


def score_case(case_dir: Path):
    uart = (case_dir / "uart.txt").read_text(errors="replace")
    cap = ec.decode(uart)
    out = {"frames": len(cap.frames)}
    fps = [struct.unpack("<f", struct.pack("<I", int(v[4], 16)))[0] for v in cap.render_state.values()]
    out["led_fps_replay_mean"] = round(sum(fps) / len(fps), 2) if fps else None
    m = re.findall(r"SYSTEM_FPS:\s*([0-9.]+)", uart)
    out["system_fps_line"] = float(m[-1]) if m else None
    m = re.findall(r"LED_FPS:\s*([0-9.]+)", uart)
    out["led_fps_line"] = float(m[-1]) if m else None
    m = re.findall(r"VP_RENDER_US: last=(\d+) avg=(\d+) max=(\d+)", uart)
    out["vp_render_us"] = dict(zip(("last", "avg", "max"), map(int, m[-1]))) if m else None
    nov = [cap.novelty[g][0] for g in sorted(cap.novelty)]
    for ei, name in ((0, "A"), (1, "B")):
        levels, lits, hues, lit8, light = [], [], [], [], []
        for f in cap.frames:
            px = edge_px(f.A if ei == 0 else f.B)
            lv, lt, h = frame_stats(px)
            levels.append(lv); lits.append(lt); hues.append(h)
            l8, lg = light_stats(px)
            lit8.append(l8); light.append(lg)
        steps = [dhue(a, b) for a, b in zip(hues, hues[1:]) if a is not None and b is not None]
        buckets = set(int(h // 15) for h in hues if h is not None)
        e = {"lit_share": round(sum(lit8) / len(lit8), 4),
             "mean_light": round(sum(light) / len(light), 5),
             "mean_level": round(sum(levels) / len(levels), 4),
             "lit_fraction": round(sum(lits) / len(lits), 3),
             "hue_frames": sum(h is not None for h in hues),
             "hue_buckets_of_24": len(buckets),
             "hue_travel_deg_per_s": round(sum(steps) / (len(steps) / 133.333), 2) if steps else 0.0,
             "hue_jumps_over_45deg": sum(s > 45.0 for s in steps),
             "largest_hue_step_deg": round(max(steps), 1) if steps else 0.0}
        # Share of hue travel on the top 10% novelty frames ("moved onto hits").
        if steps and len(nov) >= len(cap.frames):
            nv = nov[-len(cap.frames):]
            thr = sorted(nv)[int(0.9 * len(nv))]
            on_hits = sum(s for s, n in zip(steps, nv[1:]) if n >= thr)
            e["travel_share_on_top10pct_novelty"] = round(on_hits / max(1e-9, sum(steps)), 3)
        out[name] = e
    return cap, out


def main():
    run = Path(sys.argv[1])
    res = json.loads((run / "result.json").read_text())
    scores = {}
    caps = {}
    for cid, c in res["cases"].items():
        if not (run / cid / "uart.txt").is_file() or cid.startswith("smoke"):
            continue
        try:
            caps[cid], scores[cid] = score_case(run / cid)
            scores[cid]["status"] = c.get("status")
        except Exception as exc:  # report, do not hide
            scores[cid] = {"status": c.get("status"), "error": str(exc)}
    if len(sys.argv) > 2:
        base = Path(sys.argv[2])
        bcap = ec.decode((base / "boot" / "uart.txt").read_text(errors="replace"))
        acap = caps.get("boot")
        if acap is not None:
            va, vb = ec.native_payload(acap), ec.native_payload(bcap)
            first = next((i for i, (x, y) in enumerate(zip(va, vb)) if x != y), None)
            scores["boot_vs_today"] = {"frames_ab": len(va), "frames_today": len(vb),
                                       "identical": va == vb, "first_differing_frame": first,
                                       "sha_ab": ec.payload_sha256(acap)[:16],
                                       "sha_today": ec.payload_sha256(bcap)[:16]}
    scores["comparisons"] = [{k: c.get(k) for k in ("id", "status", "detail")} for c in res.get("comparisons", [])]
    (run / "ab_scores.json").write_text(json.dumps(scores, indent=1))
    print(json.dumps(scores, indent=1))


if __name__ == "__main__":
    main()
