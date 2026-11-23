"""DEF-003 class gate: no effect may act on the raw silence flag without a recorded review.

The audio pipeline's `silence` flag latches after 5 s of low level and clears only on a
sharp, loud enough sound. A steady or soft sound can therefore be playing while the flag
is set. The Captain's ruling of 9 Aug 2026 is that a latched silence flag never zeroes a
live signal, and the modes written since test it as `silence && peak < FLOOR`.

DEF-003 was one line in mode 18 that still read the raw flag (the scroll halt) beside a
line that used the ruled form (the dark gate). This test stops the class from growing:

  * every read of `<something>.silence` in effects/*.cpp must be ANDed with a live-level
    test in the same statement, or be listed in REVIEWED with its reason;
  * a REVIEWED entry that no longer matches the source fails too, so the list cannot rot.

REVIEWED is not a blessing. The raw reads listed as "open" still cut their effect on the
latched flag while a live sound may be present; they are recorded in DEF-003 for a
product decision. What this test guarantees is that nobody adds another without seeing it.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EFFECTS = ROOT / "SPECTRASYNQ_K1_FIRMWARE/effects"

OPEN = "open in DEF-003: goes dark or stops on the latched flag even when a live peak is present"
REVIEWED = {
    ("light_mode_chroma_constellation.cpp", "const bool hard_gate = snap.silence"): OPEN,
    ("light_mode_dense_forge.cpp", "const bool hard_gate = snap.silence"): OPEN,
    ("light_mode_dense_forge_chord.cpp", "const bool hard_gate = snap.silence"): OPEN,
    ("light_mode_percussion_burst.cpp", "const bool hard_gate = snap.silence"): OPEN,
    ("light_mode_river_surge.cpp", "!snap.silence"): OPEN,
    ("light_mode_tempo_comet_anticipate.cpp", "if (audio.silence)"): OPEN,
    ("light_mode_waveform_tempo.cpp", "float idle_px_s = a.silence ? 0.0f : TEMPO_IDLE_RATE"):
        "the DEF-003 line itself, kept only in the branch without K1_M18_LIVE_SCROLL_V1 so builds "
        "that do not set the flag stay byte-identical",
    ("light_mode_snapwave.cpp", "bool input_silent = snap.silence || (peak == 0.0f && chroma_sum <= 0.001f)"):
        "FE builds (K1_FE_BLOOM_PITCH_PULSE) overwrite it on the next line with exact-zero microphone "
        "input (bloom_response_level == 0), so a latched flag never darkens a live sound there; the raw "
        "read remains only on non-FE builds (20-21 Nov repair stack, added after DEF-003)",
}

GUARDED = re.compile(r"\.silence\s*&&\s*\(?\s*\w*(peak|level)\w*\s*<|<\s*\w+\s*\)?\s*&&\s*\w+\.silence")
READ = re.compile(r"\b\w+\.silence\b(?!\s*=[^=])")


def _strip(code: str) -> str:
    code = re.sub(r"/\*.*?\*/", " ", code, flags=re.S)
    code = re.sub(r"//[^\n]*", " ", code)
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', code)


def _statements(code: str):
    """Yield each statement or condition that reads a .silence member."""
    for m in READ.finditer(code):
        start = max(code.rfind(c, 0, m.start()) for c in ";{}") + 1
        ends = [e for e in (code.find(c, m.end()) for c in ";{") if e >= 0]
        yield " ".join(code[start:min(ends) if ends else len(code)].split())


def _raw_reads():
    found = []
    for path in sorted(EFFECTS.glob("*.cpp")):
        seen = set()
        for stmt in _statements(_strip(path.read_text())):
            if stmt in seen or "printf(" in stmt or GUARDED.search(stmt):
                continue
            seen.add(stmt)
            found.append((path.name, stmt))
    return found


def test_scanner_tells_the_two_forms_apart():
    assert GUARDED.search("const bool dark = (snap.silence && peak < FLOOR) || !presence")
    assert GUARDED.search("const bool silence = snap.silence && (peak < WFHYB_PRESENCE_FLOOR)")
    assert not GUARDED.search("float idle_px_s = a.silence ? 0.0f : TEMPO_IDLE_RATE")
    assert not GUARDED.search("const bool hard_gate = snap.silence")


def test_no_unreviewed_raw_silence_read_in_effects():
    unreviewed = [(f, s) for f, s in _raw_reads()
                  if not any(f == rf and key in s for (rf, key) in REVIEWED)]
    assert not unreviewed, (
        "an effect reads the raw silence flag without a live-level test in the same statement. Either test it "
        "as `silence && peak < FLOOR` (a latched flag never zeroes a live signal) or add it to REVIEWED with "
        f"the reason: {unreviewed}")


def test_reviewed_list_matches_the_source():
    raw = _raw_reads()
    stale = [(rf, key) for (rf, key) in REVIEWED if not any(f == rf and key in s for f, s in raw)]
    assert not stale, f"REVIEWED names raw reads that are no longer in the source; remove them: {stale}"
