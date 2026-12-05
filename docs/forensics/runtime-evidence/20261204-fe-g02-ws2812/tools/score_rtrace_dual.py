#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""Score a dual-edge rtrace dump from the k1_fe_s31_ws2812 image (G02 board).

    score_rtrace_dual.py <serial.log> [--json out.json]

What the dump is: leds_out / leds_out_secondary, the FINAL 8-bit bytes the firmware hands
to FastLED (after brightness, gamma, dither, base coat), BEFORE FastLED.show()'s global
brightness and power-limit scale. Each value in the dump is 257 x the 8-bit level.
It proves what the firmware submitted for each strip; it does not see the wire or the LEDs.

Reports per edge (0 = primary, north pad A, GPIO22; 1 = secondary, south pad A, GPIO25):
- lit: share of pixels with any channel > 0; frames whose whole edge is zero
- changes: share of consecutive frame pairs whose edge bytes differ (animated vs held)
- peak level and near-white pixels (min channel >= 0.8 x max channel and max >= 128)
- FastLED power MODEL for both edges together (FastLED default per-channel mW, 5 V),
  before its power limit: a model of the submitted bytes, not a current measurement.
Also checks the dump's CRC32 against the header.
"""
import argparse
import json
import re
import sys
import zlib

# FastLED power_mgt.cpp defaults (mW at full level per channel, 5 V) and dark draw per LED.
R_MW, G_MW, B_MW, DARK_MW = 16 * 5, 11 * 5, 15 * 5, 1 * 5


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--json")
    ap.add_argument("--cap-ma", type=float, default=800.0)
    a = ap.parse_args()

    head = None
    frames = []
    for line in open(a.log, encoding="utf-8", errors="replace"):
        body = line.split("\t", 1)[-1].rstrip("\n")
        if head is None:
            m = re.search(r"\[RTRACE-BEGIN frames=(\d+) every=(\d+) px=(\d+) fmt=(\S+) bpp=(\d+) edges=(\d+) crc32=([0-9a-f]+)\]", body)
            if m:
                head = dict(frames=int(m[1]), every=int(m[2]), px=int(m[3]), fmt=m[4], bpp=int(m[5]),
                            edges=int(m[6]), crc32=m[7])
            continue
        if body.startswith("[RTRACE-END]"):
            break
        if body.startswith("F,"):
            # Another task's print can land inside a frame line ("F,200,ms,3[AP] ...\n,hex,hex"):
            # keep the text before the intrusion and join the continuation line that follows.
            cut = body.find("[", 2)
            if cut != -1:
                body = body[:cut]
                frames.append(None)  # placeholder, completed by the continuation line
                pending = body
                frames[-1] = pending.split(",")
                head.setdefault("repaired_frames", 0)
                head["repaired_frames"] += 1
                continue
            frames.append(body.split(","))
        elif body.startswith(",") and frames and len(frames[-1]) == 4:
            frames[-1] = (",".join(frames[-1]) + body).split(",")
    if head is None:
        sys.exit("no RTRACE-BEGIN header")
    if head["edges"] != 2 or head["bpp"] != 16:
        sys.exit(f"expected edges=2 bpp=16, got {head}")
    px = head["px"]

    crc = 0
    ok_frames = []
    for parts in frames:
        if len(parts) != 6 or any(len(p) != px * 12 for p in parts[4:6]):
            continue
        edges = []
        for hx in parts[4:6]:
            b = bytes.fromhex(hx)  # R16 G16 B16 per pixel (dump order)
            # firmware CRC is over the packed wire order G16 R16 B16
            crc = zlib.crc32(b"".join(b[i + 2:i + 4] + b[i:i + 2] + b[i + 4:i + 6] for i in range(0, len(b), 6)), crc)
            px8 = []
            for i in range(0, len(b), 6):
                r16, g16, b16 = (b[i] << 8) | b[i + 1], (b[i + 2] << 8) | b[i + 3], (b[i + 4] << 8) | b[i + 5]
                px8.append((r16 // 257, g16 // 257, b16 // 257))
            edges.append(px8)
        ok_frames.append((int(parts[1]), int(parts[2]), int(parts[3]), edges))

    n = len(ok_frames)
    res = {"header": head, "frames_parsed": n, "frames_in_header": head["frames"],
           "crc32_host": f"{crc & 0xffffffff:08x}", "crc_match": f"{crc & 0xffffffff:08x}" == head["crc32"]}
    if n:
        t0, t1 = ok_frames[0][1], ok_frames[-1][1]
        res["span_ms"] = t1 - t0
        res["modes"] = sorted({f[2] for f in ok_frames})
    per_edge = []
    for e in range(2):
        lit = 0
        zero_frames = 0
        changes = 0
        peak = 0
        white = 0
        lit_idx_max = -1
        prev = None
        for _, _, _, edges in ok_frames:
            ed = edges[e]
            any_lit = False
            for i, (r, g, b) in enumerate(ed):
                mx = max(r, g, b)
                if mx:
                    lit += 1
                    any_lit = True
                    lit_idx_max = max(lit_idx_max, i)
                peak = max(peak, mx)
                if mx >= 128 and min(r, g, b) >= 0.8 * mx:
                    white += 1
            zero_frames += 0 if any_lit else 1
            if prev is not None and ed != prev:
                changes += 1
            prev = ed
        per_edge.append({
            "edge": e,
            "lit_pixel_share": round(lit / max(1, n * px), 4),
            "all_zero_frames": zero_frames,
            "frame_change_share": round(changes / max(1, n - 1), 4),
            "peak_level_8bit": peak,
            "near_white_pixels": white,
            "highest_lit_pixel_index": lit_idx_max,
        })
    res["edges"] = per_edge

    # FastLED power model over both edges (calculate_unscaled_power_mW), before the limit.
    ma = []
    for _, _, _, edges in ok_frames:
        mw = 0
        for ed in edges:
            for r, g, b in ed:
                mw += (r * R_MW + g * G_MW + b * B_MW) / 256.0
            mw += DARK_MW * len(ed)
        ma.append(mw / 5.0)
    if ma:
        s = sorted(ma)
        res["power_model_ma_unscaled"] = {"min": round(s[0]), "median": round(s[len(s) // 2]),
                                          "p99": round(s[min(len(s) - 1, int(0.99 * len(s)))]), "max": round(s[-1]),
                                          "frames_over_cap": sum(1 for x in ma if x > a.cap_ma), "cap_ma": a.cap_ma,
                                          "note": "FastLED default model of submitted bytes, not a measurement; FastLED scales frames above the cap down"}
    out = json.dumps(res, indent=1)
    print(out)
    if a.json:
        open(a.json, "w").write(out + "\n")


if __name__ == "__main__":
    main()
