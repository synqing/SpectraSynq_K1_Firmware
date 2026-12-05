"""Indicator proposal picture from REAL G02 render-trace frames (run5-dump, 5 Dec 2026).

BEFORE = today's firmware marker (exact port of k1_fe_ctrl_mark_edge / overlay) drawn on a real
unmarked frame. AFTER = the proposed indicator drawn on the same frame. Palette bands use the real
palette tables from visual/Palettes.cpp. Writes indicators.html next to this script.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DUMP = os.path.join(HERE, "../run5-dump/serial.log")
N = 160
AM = (110, 44, 0)


def frames():
    out = []
    for line in open(DUMP, errors="replace"):
        b = line.split("\t", 1)[-1].rstrip("\n")
        if not b.startswith("F,"):
            continue
        p = b.split(",")
        if len(p) != 6 or any(len(x) != N * 12 for x in p[4:6]):
            continue
        e = []
        for hx in p[4:6]:
            bb = bytes.fromhex(hx)
            e.append([[int.from_bytes(bb[i + k:i + k + 2], "big") >> 8 for k in (0, 2, 4)] for i in range(0, len(bb), 6)])
        out.append(e)
    return out


def unmarked(e):
    return all(tuple(e[s][i]) != AM for s in (0, 1) for i in (0, 1, 2, 4, 5, N - 1))


# Real palettes (Palettes.cpp)
PAL = {
    "BlacK_Red_Magenta_Yellow (top, 31)": [(0, 0, 0, 0), (42, 42, 0, 0), (84, 255, 0, 0), (127, 255, 0, 45), (170, 255, 0, 255), (212, 255, 55, 45), (255, 255, 255, 0)],
    "K1_Vepar_Pink (bottom, 40)": [(0, 14, 0, 14), (38, 64, 0, 48), (78, 150, 0, 80), (116, 220, 0, 120), (152, 255, 0, 150), (188, 255, 30, 120), (220, 255, 70, 150), (255, 14, 0, 14)],
}


def pal_band(stops, level=0.7):
    out = []
    for i in range(N):
        x = i * 255 / (N - 1)
        for a, b in zip(stops, stops[1:]):
            if a[0] <= x <= b[0]:
                t = (x - a[0]) / max(1, b[0] - a[0])
                out.append([round((a[k] + (b[k] - a[k]) * t) * level) for k in (1, 2, 3)])
                break
    return out


def dim(edge, f):
    return [[round(c * f) for c in px] for px in edge]


def put(edge, i, rgb):
    if 0 <= i < N:
        edge[i] = list(rgb)


# ---- BEFORE: exact port of today's firmware marker ----
def before(edge, setting, level=0):
    e = [list(p) for p in edge]
    if setting == 0:
        for i in range(3):
            put(e, i, AM); put(e, N - 1 - i, AM)
    elif setting == 1:
        for i in (0, 1, 4, 5):
            put(e, i, AM); put(e, N - 1 - i, AM)
    elif setting == 3:
        for i in (0, 2, 4):
            put(e, i, AM); put(e, N - 1 - i, AM)
    else:
        half = N // 2
        ln = 1 + level * (half - 2) // 255
        for k in range(2):
            put(e, half - ln - k, AM); put(e, half - 1 + ln + k, AM)
    return e


# ---- AFTER: proposed ----
CYAN, GOLD, TEAL, VIOLET = (0, 150, 190), (230, 140, 0), (0, 190, 120), (150, 0, 230)
SHOW_UNDER = 0.12


SHOW_KEEP = 0.45  # mode / colour-mode picks: you are choosing the show, so it stays visible


def after_mode(edge, idx, count):
    e = dim(edge, SHOW_KEEP)
    w = N / count
    a, b = round(idx * w), round((idx + 1) * w) + 1
    put(e, a - 1, (0, 0, 0)); put(e, b, (0, 0, 0))  # black border so the block reads over any show
    for i in range(a, b):  # the current mode: bright block at its place in the list of 29
        put(e, i, CYAN)
    return e


def after_palette(stops):
    return pal_band(stops, 0.75)


def after_bar(edge, steps, cur, rgb, scale_by_level=False):
    e = dim(edge, SHOW_UNDER)
    half = N // 2
    seg = (half - 4) / steps
    for s in range(steps):
        a, b = round(s * seg) + 1, round((s + 1) * seg) - 1  # 2 px gap between steps
        f = 1.0 if s <= cur else 0.10
        if scale_by_level and s <= cur:
            f = 0.35 + 0.65 * (cur + 1) / steps
        c = [round(x * f) for x in rgb]
        for d in range(a, b):
            put(e, half + d, c); put(e, half - 1 - d, c)
    return e


def after_selector(edge, count, cur):
    e = dim(edge, SHOW_KEEP)
    segw, gap = 12, 5
    total = count * segw + (count - 1) * gap
    x0 = (N - total) // 2
    for k in range(count):
        c = VIOLET if k == cur else tuple(round(v * 0.18) for v in VIOLET)
        a = x0 + k * (segw + gap)
        put(e, a - 1, (0, 0, 0)); put(e, a + segw, (0, 0, 0))
        for i in range(a, a + segw):
            put(e, i, c)
    return e


def main():
    fr = [f for f in frames() if unmarked(f)]
    # liveliest real frame: most light on both edges
    f = max(fr, key=lambda e: min(sum(map(sum, e[0])), sum(map(sum, e[1]))) )
    top, bot = f
    pals = list(PAL.values())
    rows = [
        ("Top edge: MODE picked (mode 14 of 29)", (before(top, 0), bot), (after_mode(top, 13, 29), bot),
         "Ticks 3 LEDs long at the very ends", "Show stays visible (dimmed half); a cyan block sits at the mode's place in the list of 29: left end = first mode, right end = last"),
        ("Top edge: PALETTE picked", (before(top, 1), bot), (after_palette(pals[0]), bot),
         "Two 2-LED ticks at the ends", "The whole edge shows the palette you are on, as a still band"),
        ("Top edge: BRIGHTNESS picked (step 7 of 10)", (before(top, 2, 170), bot), (after_bar(top, 10, 6, GOLD, True), bot),
         "Two amber dots somewhere near the middle", "Gold bar from the centre: length = step, glow = how bright"),
        ("Button 2: EDGE COLOURS picked (split, 4 of 7)", (before(top, 0), before(bot, 0)), (after_selector(top, 7, 3), after_selector(bot, 7, 3)),
         "Same end ticks as top-edge mode", "Both edges, show stays visible: 7 violet boxes in the centre, current one bright (auto colour = 4 boxes, auto-pilot = 3)"),
        ("Thumb push: SENSITIVITY picked (step 6 of 11)", (before(top, 2, 127), before(bot, 2, 127)), (after_bar(top, 11, 5, TEAL), after_bar(bot, 11, 5, TEAL)),
         "Amber dots near the middle of both edges", "Both edges: teal bar from the centre, 11 steps, show dimmed"),
        ("Nothing picked (push = done)", (top, bot), (top, bot), "Show only", "Show only, full brightness"),
    ]
    data = [{"title": t, "before": b, "after": a, "bn": bn, "an": an} for t, b, a, bn, an in rows]
    html = open(os.path.join(HERE, "indicators_tpl.html")).read().replace("__DATA__", json.dumps(data))
    open(os.path.join(HERE, "indicators.html"), "w").write(html)


if __name__ == "__main__":
    main()
