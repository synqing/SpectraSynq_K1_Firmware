#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""Real-press timing from a longrun.py serial.log of the G02 controls engine.

    press_timing.py <serial.log> [--burst 1.0]

Reads the engine's debounced edge lines ('[FECTRL] b1=0 gpio=50 pressed' / '[FECTRL] b1=1 gpio=50').
Per control prints every press: hold (down->up), gap since the same control's previous release,
down-to-down interval, and what the firmware did with it (press / double / nudge). Presses of one
control less than --burst seconds apart (down-to-down) form one burst, i.e. one attempted gesture.
Host stamps: the logger stamps each line when its bytes arrive (single-byte reads), so intervals
carry USB jitter of a few ms; the 20 ms debounce delays both edges equally.
"""
import argparse
import re
import statistics

EDGE = re.compile(r"\[FECTRL\] (b1|b2|b3|left|push|right)=([01]) gpio=\d+")
ACT = re.compile(r"\[FECTRL\] (double \w+|press \w+|nudge \w+)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--burst", type=float, default=1.0)
    a = ap.parse_args()
    presses = {}  # control -> list of dict(down, up, act)
    last = None
    for line in open(a.log, errors="replace"):
        if "\t" not in line:
            continue
        t, text = line.split("\t", 1)
        t = float(t)
        m = EDGE.search(text)
        if m:
            c, lv = m.group(1), m.group(2)
            lst = presses.setdefault(c, [])
            if lv == "0":
                lst.append({"down": t, "up": None, "act": ""})
                last = lst[-1]
            elif lst and lst[-1]["up"] is None:
                lst[-1]["up"] = t
            continue
        m = ACT.search(text)
        if m and last is not None and not last["act"]:
            last["act"] = m.group(1).split()[0]
    for c, lst in presses.items():
        print(f"\n== {c}: {len(lst)} presses")
        holds = [p["up"] - p["down"] for p in lst if p["up"] is not None]
        bursts, cur = [], [lst[0]] if lst else []
        for prev, p in zip(lst, lst[1:]):
            if p["down"] - prev["down"] < a.burst:
                cur.append(p)
            else:
                bursts.append(cur)
                cur = [p]
        if cur:
            bursts.append(cur)
        for b in bursts:
            parts = []
            for i, p in enumerate(b):
                hold = (p["up"] - p["down"]) * 1000 if p["up"] is not None else float("nan")
                s = f"hold {hold:4.0f}"
                if i:
                    q = b[i - 1]
                    gap = (p["down"] - q["up"]) * 1000 if q["up"] is not None else float("nan")
                    s = f"gap {gap:4.0f} d2d {(p['down'] - q['down']) * 1000:4.0f} | " + s
                parts.append(f"{s} [{p['act'] or '-'}]")
            print(f"  t={b[0]['down']:7.2f} n={len(b)}: " + "  ->  ".join(parts))
        if holds:
            print(f"  hold ms: min {min(holds) * 1000:.0f} median {statistics.median(holds) * 1000:.0f} "
                  f"max {max(holds) * 1000:.0f}; short (<40 ms) {sum(h < 0.04 for h in holds)}")
        pairs = [(b[i]["down"] - b[i - 1]["down"], b[i]["down"] - (b[i - 1]["up"] or b[i - 1]["down"]))
                 for b in bursts for i in range(1, len(b))]
        if pairs:
            d2d = sorted(p[0] * 1000 for p in pairs)
            gap = sorted(p[1] * 1000 for p in pairs)
            print(f"  in-burst down-to-down ms: {', '.join(f'{v:.0f}' for v in d2d)}")
            print(f"  in-burst release-to-press ms: {', '.join(f'{v:.0f}' for v in gap)}")


if __name__ == "__main__":
    main()
