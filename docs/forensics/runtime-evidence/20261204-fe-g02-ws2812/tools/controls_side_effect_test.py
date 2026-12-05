#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""Side-effect test for the G02 physical controls: every action may change ONLY the fields it is
meant to change. Reads [FESTATE] lines (:fe_ctrl=state) taken before and after each injected press.

    controls_side_effect_test.py plan  > plan.txt          # longrun.py --cmd arguments, one per line
    controls_side_effect_test.py check <serial.log>        # exit 1 on any unexpected change

Each step: state, action, wait, state. A step lists the fields it may change; any other field that
differs is a failure. 'p_applied' (the director's shown mode) may follow p_mode when auto-pilot is
off. 'save_pending' and 'fade' are bookkeeping and are reported but never fail.
"""
import re
import sys

# (action, allowed fields). Actions are :fe_ctrl=<x>. Sequence returns every setting to its start.
STEPS = [
    ("b1", []), ("right", ["p_mode", "p_shown"]), ("left", ["p_mode", "p_shown"]),
    ("b1", []), ("right", ["p_pal", "p_palmode"]), ("left", ["p_pal"]),
    ("b1", []), ("left", ["p_photons"]), ("right", ["p_photons"]),
    ("b3", []), ("right", ["s_mode", "s_enabled"]), ("left", ["s_mode"]),
    ("b3", []), ("right", ["s_pal", "s_palmode"]), ("left", ["s_pal"]),
    ("b3", []), ("left", ["s_photons"]), ("right", ["s_photons"]),
    ("b2", []), ("right", ["edge_mode", "edge_en", "edge_str"]), ("left", ["edge_mode", "edge_en"]),
    ("b2", []), ("right", ["p_auto", "s_auto"]), ("left", ["p_auto", "s_auto"]),
    ("b2", []), ("right", ["dir_en", "dir_assist", "dir_auto"]),
    # auto-pilot now on: palette / brightness / sensitivity nudges must not move any mode
    ("b1", []), ("b1", []), ("right", ["p_pal", "p_palmode"]), ("left", ["p_pal"]),
    ("push", []),             # push = OK / done: ends the top-edge pick, changes nothing
    ("push", []), ("right", ["sens"]), ("left", ["sens"]),  # nothing picked: push picks sensitivity
    ("b2", []), ("b2", []), ("b2", []), ("left", ["dir_en", "dir_assist", "dir_auto"]),
    ("push", []),             # done: ends the colour-modes pick
    ("right", []),            # nothing picked: show nudge (no shows saved -> cue only)
    # The Captain's real timing (G02 run6): presses 0.11-0.25 s long, quick steps 0.38-0.42 s apart.
    # Two quick B3 steps at his pace must each step (no double-press reading), then push ends.
    ("b3+b3", []), ("push", []),
]
BOOKKEEPING = {"save_pending", "fade"}
T0, GAP = 3.0, 1.2


def plan():
    t = T0
    lines = []
    for action, _ in STEPS:
        lines.append(f"--cmd {t:.2f}=:fe_ctrl=state")
        if "+" in action:  # quick repeat at the Captain's measured pace: 0.40 s press-down to press-down
            a1, a2 = action.split("+")
            lines.append(f"--cmd {t + 0.25:.2f}=:fe_ctrl={a1}")
            lines.append(f"--cmd {t + 0.65:.2f}=:fe_ctrl={a2}")
        else:
            lines.append(f"--cmd {t + 0.25:.2f}=:fe_ctrl={action}")
        t += GAP
    lines.append(f"--cmd {t:.2f}=:fe_ctrl=state")
    print("\n".join(lines))
    print(f"# run seconds >= {t + 2:.0f}", file=sys.stderr)


def parse_state(line):
    st = dict(kv.split("=", 1) for kv in line.split("[FESTATE] ", 1)[1].split())
    # The top edge's mode as SHOWN: the director's applied mode only while auto-pilot is on;
    # otherwise the render task draws CONFIG's mode and the director's record goes stale
    # (sketch render block: smart_director_config.enabled ? resolve(...) : CONFIG.LIGHTSHOW_MODE).
    st["p_shown"] = st["p_applied"] if st.get("dir_en") == "1" else st["p_mode"]
    del st["p_applied"]
    return st


# A thumb nudge with nothing picked steps to the next SAVED SHOW (a top + bottom slot pair). With no
# shows saved it only cues; with shows saved (the Captain saved 3 through the Tab5, 6 Dec 2026) it
# loads one, which may change any per-edge field. Allowed only when the engine logged the load.
SHOW_FIELDS = {"p_mode", "p_shown", "p_pal", "p_palmode", "p_photons", "p_auto",
               "s_mode", "s_pal", "s_palmode", "s_photons", "s_auto", "s_enabled"}
SHOW_LOAD = re.compile(r"\[FECTRL\] nudge (next|prev) show=\d+/\d+ .*commit=1")


def check(path):
    states, events = [], [[]]  # events[i] = engine lines between state i and state i+1
    for l in open(path, errors="replace"):
        text = l.split("\t", 1)[-1]
        if "[FESTATE]" in text:
            states.append(parse_state(text))
            events.append([])
        else:
            events[-1].append(text)
    if len(states) != len(STEPS) + 1:
        print(f"FAIL: expected {len(STEPS) + 1} state lines, got {len(states)}")
        return 1
    bad = 0
    show_loaded = False
    for i, (action, allowed) in enumerate(STEPS):
        a, b = states[i], states[i + 1]
        allowed = set(allowed)
        loaded = any(SHOW_LOAD.search(e) for e in events[i + 1])
        if loaded:
            allowed |= SHOW_FIELDS
            show_loaded = True
        changed = {k for k in a if a.get(k) != b.get(k)}
        unexpected = changed - allowed - BOOKKEEPING
        note = ",".join(f"{k}:{a[k]}->{b[k]}" for k in sorted(changed)) or "no change"
        verdict = "FAIL" if unexpected else "ok"
        bad += bool(unexpected)
        print(f"{i + 1:2d} {action:5s} {verdict:4s} {note}" + (" (saved show loaded)" if loaded else "")
              + (f"   UNEXPECTED {sorted(unexpected)}" if unexpected else ""))
    end_diff = {k for k in states[0] if states[0][k] != states[-1][k]} - BOOKKEEPING
    if show_loaded:  # a show load is meant to leave the edges on the show
        end_diff -= SHOW_FIELDS
    print("end state equals start state" if not end_diff else f"end state differs: {sorted(end_diff)}")
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        plan()
    else:
        sys.exit(check(sys.argv[2]))
