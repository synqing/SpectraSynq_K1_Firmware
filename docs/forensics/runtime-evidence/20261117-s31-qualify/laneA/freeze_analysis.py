#!/usr/bin/env python3
"""Held-frame analysis of an emulator run (Lane A, S31 qualification, 17 Nov 2026).

    python3 freeze_analysis.py --run <run folder> --output <json> [--png-dir <dir>] [--case <id> ...]

Reads each accepted case's uart.txt with the repository decoder (tools/esp_emulator/emu_capture.py,
unchanged) and reports, for each LED edge (A = primary, B = secondary):

  identical runs   consecutive frames whose 960-byte payload is byte-identical, while the edge is lit
  held runs        consecutive frames where, frame to frame, at most HELD_PIXELS of the 160 pixels
                   change by more than HELD_BOUND in any channel, while the edge is lit
  no-scroll runs   consecutive lit frames in which the trail does not move (see below)
  dark runs        consecutive frames that are not lit (summary only)

Definitions (stated, not tuned per case):
  lit              any channel of any pixel >= LIT_FLOOR = 257 of 65535 (one 8-bit step, 1/255 of
                   full scale: the smallest level a WS2812 can show)
  HELD_BOUND       1028 of 65535 (four 8-bit steps, 1.6 % of full scale) between consecutive frames
  HELD_PIXELS      2: mode 18 repaints one source pixel and its mirror every frame; a scroll step
                   moves the whole trail and changes many pixels
  listed runs      runs of at least MIN_RUN_MS = 250 ms (34 frames at one frame per 7.5 ms hop)
  scroll step      mode 18 moves its trail outward from the centre by whole pixels
                   (waveform_shift_upper_half_up). A frame has a scroll step when the lit pattern
                   of the upper half (pixels 80-159; the lower half is its mirror, the default)
                   matches the previous frame's pattern moved outward by 1 to SCROLL_MAX_SHIFT = 3
                   pixels better than it matches the unmoved pattern. Frames with fewer than
                   SCROLL_MIN_LIT = 6 lit pixels in that half are not classed (no trail to judge).
                   The idle scroll in the source is 30 px/s (TEMPO_IDLE_RATE), one step every 4 to
                   5 frames, so 250 ms of lit, classed frames with no step is a halt, not a gap
                   between steps. Defined for the secondary (mode 18); reported for A as well.
  travel           how far the lit pattern of the upper half moved outward between two frames
                   TRAVEL_FRAMES = 27 hops (0.2025 s) apart: the shift, 0 to TRAVEL_MAX_SHIFT = 30
                   pixels, that gives the best match (cosine similarity of the two brightness
                   profiles, brightness = largest channel). Counted only when both frames have at
                   least SCROLL_MIN_LIT lit pixels in that half and the best match is at least 0.5.
                   Reported in LEDs per second (mean) and LEDs per 0.2 s (median), separately for
                   frame pairs with the silence flag 1 at both ends and 0 at both ends. This follows
                   ANY movement of the lit pattern: when the source pixel itself moves with a changing
                   peak and the fade is fast (cases f, g), it reads high although nothing scrolls. It
                   is meaningful when the source position is steady (case h).
  scroll travel    the scroll steps above, added up: pixels moved by detected scroll steps per second
                   of judged frames, split by the silence flag. This counts scrolling only.

For every listed run: start and end time (application time of the frame's audio hop), length, lit
pixel count and brightest channel at the start and the end, the audio state at the start, and what
changed at the frame that ended it. Audio state per frame comes from the fixture's own lines: N
(producer: vu_level, silence), R (render thread: waveform_peak_scaled) and V (tempo confidence).
Every number is simulated, not hardware.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO / "tools/esp_emulator"))
import emu_capture as ec  # noqa: E402

LIT_FLOOR = 257
HELD_BOUND = 1028
HELD_PIXELS = 2
MIN_RUN_MS = 250
HOP_MS = 7.5
SCROLL_MIN_LIT = 6
SCROLL_MAX_SHIFT = 3
TRAVEL_FRAMES = 27
TRAVEL_MAX_SHIFT = 30


def _f32(hex_word: str) -> float:
    return struct.unpack("<f", struct.pack("<I", int(hex_word, 16)))[0]


def load_case(uart: Path) -> dict:
    cap = ec.decode(uart.read_text(errors="replace"))
    frames = sorted(cap.frames, key=lambda f: f.index)
    n = len(frames)
    edges = {e: np.array([ec.wire_to_rgb16(getattr(f, e)) for f in frames], dtype=np.int32) for e in ("A", "B")}
    raw = {e: [getattr(f, e) for f in frames] for e in ("A", "B")}
    t = np.zeros(n)
    silence = np.zeros(n, dtype=np.int8)
    vu = np.zeros(n)
    peak = np.zeros(n)
    conf = np.zeros(n)
    master = np.zeros(n)
    for i, f in enumerate(frames):
        s = cap.sidecars.get(f.index)
        t[i] = s.app_us / 1e6 if s else float("nan")
        nv = cap.novelty.get(s.generation) if s else None
        if nv:
            vu[i], silence[i] = nv[1], nv[2]
        rs = cap.render_state.get(f.index)
        if rs:
            peak[i] = _f32(rs[6])
            master[i] = _f32(rs[2])
        m = cap.meanings.get(f.index)
        if m:
            conf[i] = float(m.c_confidence)
    gx = [cap.gx_limits.get(f.index, (None,))[0] for f in frames]
    limit = [cap.sidecars[f.index].limit_scale if f.index in cap.sidecars else None for f in frames]
    return {"n": n, "edges": edges, "raw": raw, "t": t, "silence": silence, "vu": vu, "peak": peak, "conf": conf,
            "master": master, "gx": gx, "limit": limit, "header": cap.header,
            "payload_sha256": ec.payload_sha256(cap)}


def _runs(flags: np.ndarray) -> list[tuple[int, int]]:
    """Maximal runs of True in flags[1:], as (first frame, last frame) of the frames the run covers.

    flags[i] says frame i continues the run from frame i-1, so a run of k True values covers k+1 frames.
    """
    out = []
    i, n = 1, len(flags)
    while i < n:
        if flags[i]:
            j = i
            while j + 1 < n and flags[j + 1]:
                j += 1
            out.append((i - 1, j))
            i = j + 1
        else:
            i += 1
    return out


def _mark(n: int, runs: list[tuple[int, int]]) -> np.ndarray:
    out = np.zeros(n, dtype=bool)
    for a, b in runs:
        out[a:b + 1] = True
    return out


def analyse_edge(c: dict, edge: str) -> dict:
    px = c["edges"][edge]                       # frames x 160 x 3
    raw = c["raw"][edge]
    n = c["n"]
    fmax = px.max(axis=(1, 2))
    lit = fmax >= LIT_FLOOR
    lit_px = (px.max(axis=2) >= LIT_FLOOR).sum(axis=1)
    same = np.zeros(n, dtype=bool)
    held = np.zeros(n, dtype=bool)
    changed_px = np.zeros(n, dtype=np.int32)
    for i in range(1, n):
        same[i] = raw[i] == raw[i - 1]
        d = np.abs(px[i] - px[i - 1]).max(axis=1)
        changed_px[i] = int((d > HELD_BOUND).sum())
        held[i] = changed_px[i] <= HELD_PIXELS
    min_frames = int(round(MIN_RUN_MS / HOP_MS))
    # Scroll steps, judged on the lit pattern of the upper half only.
    half = px.shape[1] // 2
    mask = px[:, half:, :].max(axis=2) >= LIT_FLOOR          # frames x 80
    classed = mask.sum(axis=1) >= SCROLL_MIN_LIT
    scrolled = np.zeros(n, dtype=bool)
    step_px = np.zeros(n, dtype=np.int32)
    for i in range(1, n):
        if not (classed[i] and classed[i - 1]):
            continue
        stay = int((mask[i] == mask[i - 1]).sum())
        scores = [int((mask[i][k:] == mask[i - 1][:-k]).sum()) + k for k in range(1, SCROLL_MAX_SHIFT + 1)]
        best = max(scores)
        scrolled[i] = best > stay
        if scrolled[i]:
            step_px[i] = 1 + scores.index(best)
    still = np.zeros(n, dtype=bool)                          # frame i continues a no-scroll stretch
    still[1:] = classed[1:] & classed[:-1] & lit[1:] & lit[:-1] & ~scrolled[1:]

    def describe(a: int, b: int) -> dict:
        end = b + 1                              # the frame that broke the run, if any
        rec = {
            "first_frame": a, "last_frame": b, "frames": b - a + 1,
            "start_s": round(float(c["t"][a]), 4), "end_s": round(float(c["t"][b]), 4),
            "seconds": round((b - a + 1) * HOP_MS / 1000, 3),
            "lit_pixels_start": int(lit_px[a]), "lit_pixels_end": int(lit_px[b]),
            "brightest_start": int(fmax[a]), "brightest_end": int(fmax[b]),
            "byte_identical_frames_inside": int(same[a + 1:b + 1].sum()),
            "state_at_start": {"silence": int(c["silence"][a]), "peak_scaled": round(float(c["peak"][a]), 4),
                               "vu_level": round(float(c["vu"][a]), 5), "tempo_confidence": round(float(c["conf"][a]), 3)},
            "peak_scaled_min_max_inside": [round(float(c["peak"][a:b + 1].min()), 4), round(float(c["peak"][a:b + 1].max()), 4)],
            "silence_values_inside": sorted(set(int(v) for v in c["silence"][a:b + 1])),
        }
        if end >= n:
            rec["ended_by"] = "end of capture"
        else:
            st = {"silence": int(c["silence"][end]), "peak_scaled": round(float(c["peak"][end]), 4),
                  "tempo_confidence": round(float(c["conf"][end]), 3), "pixels_changed": int(changed_px[end]),
                  "lit": bool(lit[end])}
            rec["state_at_break"] = st
            if not lit[end]:
                why = "edge went dark"
            elif c["silence"][b] == 1 and c["silence"][end] == 0:
                why = "silence flag cleared (a sound arrived); the picture moved"
            elif c["conf"][end] > 0.30 and c["silence"][end] == 1:
                why = "scroll step while silence is latched (tempo confidence above 0.30)"
            elif c["silence"][end] == 0:
                why = "scroll step (silence not latched)"
            else:
                why = "picture changed while silence stayed latched"
            rec["ended_by"] = why
        return rec

    ident_lit_partial = [(a, b) for a, b in _runs(same & np.r_[False, lit[1:] & lit[:-1]])]
    held_runs = _runs(held & np.r_[False, lit[1:] & lit[:-1]])
    dark = _runs(np.r_[False, (~lit[1:]) & (~lit[:-1])])
    # Travel between frames 0.2 s apart (upper half brightness profile, best outward shift).
    prof = px[:, half:, :].max(axis=2).astype(np.float64)    # frames x 80
    norm = np.sqrt((prof ** 2).sum(axis=1))
    travel = np.full(n, -1, dtype=np.int32)
    for i in range(TRAVEL_FRAMES, n):
        j = i - TRAVEL_FRAMES
        if not (classed[i] and classed[j]) or norm[i] == 0 or norm[j] == 0:
            continue
        best_k, best_c = 0, -1.0
        for k in range(0, TRAVEL_MAX_SHIFT + 1):
            a, b = prof[i][k:], prof[j][:prof.shape[1] - k]
            den = np.sqrt((a ** 2).sum() * (b ** 2).sum())
            c_k = float((a * b).sum() / den) if den > 0 else -1.0
            if c_k > best_c + 1e-12:
                best_k, best_c = k, c_k
        if best_c >= 0.5:
            travel[i] = best_k

    def travel_stats(flag: int) -> dict:
        idx = [i for i in range(TRAVEL_FRAMES, n) if travel[i] >= 0 and c["silence"][i] == flag
               and c["silence"][i - TRAVEL_FRAMES] == flag]
        if not idx:
            return {"frame_pairs": 0, "mean_leds_per_s": None, "median_leds_per_0p2s": None}
        v = travel[idx].astype(np.float64)
        return {"frame_pairs": len(idx), "mean_leds_per_s": round(float(v.mean()) / (TRAVEL_FRAMES * HOP_MS / 1000), 2),
                "median_leds_per_0p2s": float(np.median(v))}

    judged_pair = np.r_[False, classed[1:] & classed[:-1]]

    def scroll_travel(flag: int) -> dict:
        sel = judged_pair & (c["silence"] == flag)
        k = int(sel.sum())
        if k == 0:
            return {"frames_judged": 0, "leds_per_s": None}
        return {"frames_judged": k, "pixels_stepped": int(step_px[sel].sum()),
                "leds_per_s": round(float(step_px[sel].sum()) / (k * HOP_MS / 1000), 2)}

    still_runs = _runs(still)
    lens_s = [b - a + 1 for a, b in still_runs]
    judged = int((classed[1:] & classed[:-1]).sum())
    lens_i = [b - a + 1 for a, b in ident_lit_partial]
    lens_h = [b - a + 1 for a, b in held_runs]
    return {
        "frames": n, "lit_frames": int(lit.sum()), "dark_frames": int((~lit).sum()),
        "brightest_channel_16bit": int(fmax.max()),
        "identical_lit": {
            "runs_total": len(ident_lit_partial), "longest_frames": max(lens_i, default=0),
            "longest_seconds": round(max(lens_i, default=0) * HOP_MS / 1000, 3),
            "frames_in_runs": int(sum(lens_i)),
            "listed": [describe(a, b) for a, b in ident_lit_partial if b - a + 1 >= min_frames],
        },
        "held_lit": {
            "runs_total": len(held_runs), "longest_frames": max(lens_h, default=0),
            "longest_seconds": round(max(lens_h, default=0) * HOP_MS / 1000, 3),
            "frames_in_runs": int(sum(lens_h)),
            "listed": [describe(a, b) for a, b in held_runs if b - a + 1 >= min_frames],
        },
        "no_scroll_lit": {
            "frames_judged": judged, "frames_with_scroll_step": int(scrolled.sum()),
            "runs_total": len(still_runs), "longest_frames": max(lens_s, default=0),
            "longest_seconds": round(max(lens_s, default=0) * HOP_MS / 1000, 3),
            "frames_in_listed_runs": int(sum(x for x in lens_s if x >= min_frames)),
            "listed": [describe(a, b) for a, b in still_runs if b - a + 1 >= min_frames],
        },
        "travel": {"silence_1": travel_stats(1), "silence_0": travel_stats(0)},
        "scroll_travel": {"silence_1": scroll_travel(1), "silence_0": scroll_travel(0)},
        "dark": {"runs_total": len(dark), "longest_frames": max((b - a + 1 for a, b in dark), default=0)},
        "_arrays": {"lit": lit, "same": same, "held": held & np.r_[False, lit[1:] & lit[:-1]],
                    "still_listed": _mark(n, [(a, b) for a, b in still_runs if b - a + 1 >= min_frames])},
    }


def render_png(c: dict, per_edge: dict, title: str, path: Path) -> None:
    """Strip-over-time picture: x = captured frame (one column per frame), y = pixel 0..159.

    Drawn with Pillow only. Colours are the captured 16-bit values through a 1/2.2 display curve, so
    dim light is visible; this is a display choice, not an optical model.
    """
    from PIL import Image, ImageDraw

    n = c["n"]
    t = c["t"]
    left, top, band_h, gap, track_h = 96, 44, 12, 10, 120
    w = left + n + 12
    y_a = top
    y_ab = y_a + 160 + 2
    y_b = y_ab + band_h + gap
    y_bb = y_b + 160 + 2
    y_tr = y_bb + band_h + gap + 6
    h = y_tr + track_h + 46
    im = Image.new("RGB", (w, h), (18, 18, 18))
    dr = ImageDraw.Draw(im)
    for edge, y0, yb, name in (("A", y_a, y_ab, "A primary"), ("B", y_b, y_bb, "B secondary")):
        px = np.clip(c["edges"][edge].astype(np.float64) / 65535.0, 0, 1) ** (1 / 2.2)
        img = (np.transpose(px, (1, 0, 2)) * 255).astype(np.uint8)
        im.paste(Image.fromarray(img, "RGB"), (left, y0))
        arr = per_edge[edge]["_arrays"]
        band = np.zeros((band_h, n, 3), dtype=np.uint8)
        band[band_h // 2:, arr["still_listed"]] = (0, 200, 220)   # lower half of the band: no scroll step for >= 250 ms
        band[:band_h // 2, arr["held"]] = (255, 150, 0)
        band[:band_h // 2, arr["same"] & arr["lit"]] = (255, 0, 0)
        band[:, ~arr["lit"]] = (70, 70, 70)
        im.paste(Image.fromarray(band, "RGB"), (left, yb))
        dr.text((4, y0 + 60), f"edge {name}", fill=(230, 230, 230))
        dr.text((4, y0 + 74), "pixel 0 at top", fill=(150, 150, 150))
        dr.text((4, yb), "held band", fill=(230, 230, 230))
    # tracks: peak_scaled (blue), tempo confidence (green), silence flag (grey fill), 0.02 and 0.30 lines
    dr.rectangle([left, y_tr, left + n, y_tr + track_h], outline=(90, 90, 90))
    sil = c["silence"]
    for x in np.nonzero(sil == 1)[0]:
        dr.line([left + int(x), y_tr + 1, left + int(x), y_tr + track_h - 1], fill=(60, 60, 60))

    def ypos(v):
        return y_tr + track_h - 1 - int(round(min(max(float(v), 0.0), 1.0) * (track_h - 2)))

    for level, col in ((0.02, (60, 90, 160)), (0.30, (50, 120, 50))):
        dr.line([left, ypos(level), left + n, ypos(level)], fill=col)
    for series, col in ((c["conf"], (80, 220, 80)), (c["peak"], (90, 160, 255))):
        pts = [(left + i, ypos(series[i])) for i in range(n)]
        dr.line(pts, fill=col)
    dr.text((4, y_tr), "blue  peak_scaled", fill=(90, 160, 255))
    dr.text((4, y_tr + 14), "green tempo conf", fill=(80, 220, 80))
    dr.text((4, y_tr + 28), "grey  silence=1", fill=(150, 150, 150))
    dr.text((4, y_tr + 42), "lines 0.02, 0.30", fill=(150, 150, 150))
    dr.text((4, y_tr + 56), "scale 0..1", fill=(150, 150, 150))
    # time axis: a tick at every whole second of application time
    first = int(np.ceil(t[0]))
    for sec in range(first, int(t[-1]) + 1):
        x = left + int(np.argmin(np.abs(t - sec)))
        dr.line([x, y_tr + track_h, x, y_tr + track_h + 5], fill=(200, 200, 200))
        dr.text((x - 6, y_tr + track_h + 8), f"{sec}", fill=(200, 200, 200))
    dr.text((left, y_tr + track_h + 24), "application time of the audio hop, seconds (simulated); one column = one 7.5 ms hop",
            fill=(200, 200, 200))
    dr.text((4, 4), title, fill=(255, 255, 255))
    dr.text((4, 20), "band under each edge. Top half: red = byte-identical to the previous frame and lit; orange = held (at most 2 "
                     "pixels change by more than 4/255). Bottom half: cyan = lit with no scroll step for at least 250 ms. "
                     "Grey = not lit.", fill=(200, 200, 200))
    im.save(path, optimize=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--png-dir")
    ap.add_argument("--case", action="append")
    args = ap.parse_args()
    run = Path(args.run)
    res = json.loads((run / "result.json").read_text())
    chip = res["profile"]["emulator"]["chip"]
    env = res["profile"]["env"]
    report = {"schema": "lane-a-freeze/1", "label": "simulated, not hardware", "run": str(run), "chip": chip,
              "env": env, "source": res["source"].get("head"), "scenario_sha256": res["scenario"]["sha256"],
              "definitions": {"lit_floor_16bit": LIT_FLOOR, "held_bound_16bit": HELD_BOUND, "held_pixels": HELD_PIXELS,
                              "min_listed_run_ms": MIN_RUN_MS, "hop_ms": HOP_MS},
              "cases": {}}
    for cid, case in res["cases"].items():
        if args.case and cid not in args.case:
            continue
        if case.get("status") != "PASS":
            report["cases"][cid] = {"status": case.get("status"), "reasons": case.get("reasons")}
            continue
        c = load_case(run / cid / "uart.txt")
        per_edge = {e: analyse_edge(c, e) for e in ("A", "B")}
        if args.png_dir:
            out = Path(args.png_dir)
            out.mkdir(parents=True, exist_ok=True)
            render_png(c, per_edge, f"{cid}  |  {env} on {chip}  |  simulated, not hardware", out / f"{cid}-{chip}.png")
        gx = sorted({g for g in c["gx"] if g is not None})
        lim = sorted({g for g in c["limit"] if g is not None})
        report["cases"][cid] = {
            "status": "PASS", "frames": c["n"], "payload_sha256": c["payload_sha256"],
            "time_s": [round(float(c["t"][0]), 4), round(float(c["t"][-1]), 4)],
            "silence_first_latched_s": (round(float(c["t"][int(np.argmax(c["silence"] == 1))]), 4)
                                        if (c["silence"] == 1).any() else None),
            "silence_frames": int((c["silence"] == 1).sum()),
            "peak_scaled_min_p50_max": [round(float(c["peak"].min()), 4), round(float(np.median(c["peak"])), 4),
                                        round(float(c["peak"].max()), 4)],
            "tempo_confidence_max": round(float(c["conf"].max()), 3),
            "gx_scale_min_max": [gx[0], gx[-1]] if gx else None,
            "fastled_limit_scale_values": lim[:4],
            "edges": {e: {k: v for k, v in per_edge[e].items() if not k.startswith("_")} for e in ("A", "B")},
        }
    Path(args.output).write_text(json.dumps(report, indent=1) + "\n")
    for cid, r in report["cases"].items():
        if r.get("status") != "PASS":
            print(f"{cid:20s} {r.get('status')}")
            continue
        b = r["edges"]["B"]
        ns = b["no_scroll_lit"]
        print(f"{cid:20s} B lit {b['lit_frames']:4d}/{b['frames']:4d} | identical longest {b['identical_lit']['longest_seconds']:5.3f} s"
              f" | held longest {b['held_lit']['longest_seconds']:5.3f} s ({len(b['held_lit']['listed'])} listed)"
              f" | no-scroll longest {ns['longest_seconds']:6.3f} s ({len(ns['listed'])} listed, "
              f"{ns['frames_in_listed_runs']} frames; {ns['frames_with_scroll_step']} scroll steps in {ns['frames_judged']} judged)"
              f" | pattern travel LEDs/s sil=1: {b['travel']['silence_1']['mean_leds_per_s']}, sil=0: {b['travel']['silence_0']['mean_leds_per_s']}"
              f" | scroll travel LEDs/s sil=1: {b['scroll_travel']['silence_1']['leds_per_s']} ({b['scroll_travel']['silence_1']['frames_judged']} fr),"
              f" sil=0: {b['scroll_travel']['silence_0']['leds_per_s']} ({b['scroll_travel']['silence_0']['frames_judged']} fr)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
