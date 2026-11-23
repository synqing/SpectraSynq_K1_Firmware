"""E2 freeze: this slice must not retune hsv/palette/nscale8 effect files.

C1 (2026-08-22) retired ColorFromPalette on seven live modes via
palette_manual_colour. Those files are no longer in FORBIDDEN.
Waveform / bloom / framework stay frozen until a named rewrite.
light_mode_waveform_hybrid_k1.cpp was unfrozen by the Captain on 2026-11-04
("Unfreeze waveform hybrid").
light_mode_waveform_tempo.cpp carries two exact prepared-show edits approved by
the Captain on 2026-11-10 ("All fixes now"); see PREPARED_SOURCE_EDITS.
It also carries two exact prepared-show level edits under the same approval
(change request R3-2); see PREPARED_LEVEL_EDITS. The FE auto-colour-shift
refactor also replaces its live dark-stop rescue; see SHIFT_CALL.
"""

from __future__ import annotations

import re
import subprocess
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# This slice vs this branch tip — not the live mainline, which keeps moving.

FORBIDDEN = [
    "SPECTRASYNQ_K1_FIRMWARE/effects/light_mode_waveform_fast.cpp",
    "SPECTRASYNQ_K1_FIRMWARE/effects/light_mode_waveform.cpp",
    "SPECTRASYNQ_K1_FIRMWARE/effects/light_mode_waveform_hybrid.cpp",
    "SPECTRASYNQ_K1_FIRMWARE/effects/light_mode_waveform_tempo.cpp",
    "SPECTRASYNQ_K1_FIRMWARE/effects/light_mode_bloom.cpp",
    "SPECTRASYNQ_K1_FIRMWARE/effects/framework/effect_lgp_transient_lattice.cpp",
    "SPECTRASYNQ_K1_FIRMWARE/effects/framework/effect_lgp_flux_rift.cpp",
    "SPECTRASYNQ_K1_FIRMWARE/effects/framework/effect_beat_pulse_resonant.cpp",
    "SPECTRASYNQ_K1_FIRMWARE/effects/framework/effect_lgp_beat_prism.cpp",
    "SPECTRASYNQ_K1_FIRMWARE/effects/framework/effect_lgp_harmonic_tide.cpp",
    "SPECTRASYNQ_K1_FIRMWARE/effects/framework/RenderPrimitives.cpp",
    "SPECTRASYNQ_K1_FIRMWARE/effects/framework/ZoneComposer.cpp",
]

WAVEFORM_FAST = ROOT / "SPECTRASYNQ_K1_FIRMWARE" / "effects" / "light_mode_waveform_fast.cpp"
# Four live hsv() call sites (CRUSH_MAP §3a); one mention lives in a comment.
WAVEFORM_FAST_HSV_CALLS = 4

# Captain's 5 November end-to-end S3 qualification authorises the measured quiet
# mirror restoration. Keep this effect's colour/motion freeze: permit only the
# exact reviewed three-line repair from the original source, not arbitrary edits.
QUIET_MIRROR_PATH = "SPECTRASYNQ_K1_FIRMWARE/effects/light_mode_waveform_tempo.cpp"
QUIET_MIRROR_BEFORE = "88b9e82f4cd862c04a97be3d90cfc5fdfad9c4ab16eab52770796e366e0581e8"
QUIET_MIRROR_AFTER = "dce8c6b2a92e5d3f09e624657ab31797f97a5ccefd3c37c2c7c54e89a5d1edd5"


def _approved_quiet_mirror_repair(path, before, after):
    return (path == QUIET_MIRROR_PATH
            and hashlib.sha256(before).hexdigest() == QUIET_MIRROR_BEFORE
            and hashlib.sha256(after).hexdigest() == QUIET_MIRROR_AFTER)


# Captain, 10 November 2026 ("All fixes now", K1-FE-SHOW change requests rev 2):
# prepared-show playback must not depend on the live microphone or on the
# device's own tempo estimate. Exactly two edits to this effect are permitted on
# top of the quiet-mirror file, both inert unless k1_vp_prepared_active():
# the live peak is not OR-ed in, and the scroll runs its unlocked branch.
# Colour and live motion stay frozen: any other byte change fails.
PREPARED_SOURCE_AFTER = "15940ebaade9ce1e69c045cac87d6d0dfdbf6338375c080df86fd78fa0d1b4b7"
PREPARED_SOURCE_EDITS = (
    (b"  // Not during prepared-show playback: there the snapshot is the only source.\n"
     b"  const float live_peak = k1_vp_prepared_active() ? 0.0f : (float)waveform_peak_scaled;\n"
     b"  const float peak = tempo_clamp01(fmaxf(snap.peak_scaled, live_peak));\n",
     b"  const float peak =\n"
     b"      tempo_clamp01(fmaxf(snap.peak_scaled, (float)waveform_peak_scaled));\n"),
    (b"    a = k1_vp_audio_snapshot_read();\n"
     b"    if (k1_vp_prepared_active()) {\n"
     b"      // Prepared show: the stream carries no beat clock, and the device's own\n"
     b"      // tempo estimate depends on everything it has heard since it locked, so\n"
     b"      // the same show position would not always render the same. Run this\n"
     b"      // mode's unlocked branch (steady scroll, halted in prepared silence).\n"
     b"      t.confidence = 0.0f;\n"
     b"      t.locked = false;\n"
     b"    }\n",
     b"    a = k1_vp_audio_snapshot_read();\n"),
)


def _without_prepared_source_edits(after):
    """The file with the two permitted prepared-source edits taken back out."""
    for new, old in PREPARED_SOURCE_EDITS:
        assert after.count(new) == 1
        after = after.replace(new, old, 1)
    return after


def _approved_prepared_source_isolation(path, before, after):
    return (path == QUIET_MIRROR_PATH
            and hashlib.sha256(before).hexdigest() == QUIET_MIRROR_AFTER
            and hashlib.sha256(after).hexdigest() == PREPARED_SOURCE_AFTER)


# Same approval, change request R3-2 (prepared-show level, 10 November 2026):
# during a prepared show the fallback colour takes its hue from the palette and
# its level from the show (visual/k1_prepared_level.h). Exactly two more edits
# on top of the prepared-source file, both inert unless k1_vp_prepared_active():
# the include and the level rule. Live colour and motion stay frozen.
PREPARED_LEVEL_AFTER = "4db9993a09dc94e2f5fb35ceef38b090ecfbde20730b54975ad77347ad0a2191"
PREPARED_LEVEL_EDITS = (
    (b'#include "k1_vp_audio_access.h"\n'
     b'#include "k1_prepared_level.h"\n',
     b'#include "k1_vp_audio_access.h"\n'),
    (b"    if (k1_vp_prepared_active()) {\n"
     b"      // Prepared show: the palette gives the hue, the show gives the level\n"
     b"      // (k1_prepared_level.h). Without this the level is multiplied by how\n"
     b"      // dark the palette is at the CHROMA coordinate.\n"
     b"      (void)k1_prepared_level_colour(\n"
     b"          palette_manual_colour(pal, SQ15x16(rp->CHROMA), SQ15x16(1.0f)), fb, &fallback_col);\n"
     b"    }\n",
     b""),
)


def _without_prepared_level_edits(after):
    """The file with the two permitted prepared-level edits taken back out."""
    for new, old in PREPARED_LEVEL_EDITS:
        assert after.count(new) == 1
        after = after.replace(new, old, 1)
    return after


def _approved_prepared_level(path, before, after):
    return (path == QUIET_MIRROR_PATH
            and hashlib.sha256(before).hexdigest() == PREPARED_SOURCE_AFTER
            and hashlib.sha256(after).hexdigest() == PREPARED_LEVEL_AFTER)


# Live FE auto-colour-shift preserves authored dark stops. Permit exactly the
# replacement of the legacy HSV rescue with the edge-aware palette helper.
SHIFT_CALL = b"    fallback_col = waveform_palette_fallback(fallback_col, rp, render_secondary, fb);\n"
LEGACY_RESCUE = (
    b"    const float fb_max = fmaxf(fmaxf(float(fallback_col.r), float(fallback_col.g)),\n"
    b"                               float(fallback_col.b));\n"
    b"    if (fb > 0.0f && fb_max < 0.02f) {\n"
    b"      fallback_col = hsv(SQ15x16(rp->CHROMA), SQ15x16(rp->SATURATION), SQ15x16(fb));\n"
    b"    }\n"
)


def _approved_palette_fallback(path, before, after):
    return (path == QUIET_MIRROR_PATH
            and hashlib.sha256(before).hexdigest() == PREPARED_LEVEL_AFTER
            and before.count(LEGACY_RESCUE) == 1
            and after == before.replace(LEGACY_RESCUE, SHIFT_CALL, 1))


# DEF-003 (Captain delegated the call, 24 Nov 2026: "You have access to all the fucking tools you
# need to get those answers"; his 9 Aug 2026 ruling: a latched silence flag never zeroes a live
# signal). Exactly these four insertions, all inside K1_M18_LIVE_SCROLL_V1 except the comment.
M18_BEFORE = '5aecbc79aecca368934ff910200b789f54b6f6782bf9998b8c0d04c242c4abe8'
M18_AFTER = '541a6706b302b55222bdfc3322d43ef95bdcadaeb648ee33470cf3f81d3cd1a6'
M18_EDITS = [
    (b'// Bench Unit 2 / IM73D dark-plate (2026-08-09 Captain correction \xe2\x80\x94 mode 18):',
     b'// DEF-003 (17 Nov 2026, docs/defects/DEF-003-mode18-scroll-halts-under-latched-silence.md):\n//   the scroll was halted on the RAW silence flag while the dark gate below treats\n//   "flag set but a live peak present" as live (Captain ruling, 9 Aug 2026: a latched\n//   silence flag never zeroes a live signal). With the flag latched and a steady or soft\n//   sound present the dot kept being painted but the picture stopped travelling until a\n//   sharp sound cleared the flag. Measured on the bare S31-Zero: 1.5 LEDs/s with the flag\n//   set against 29 LEDs/s with it clear. K1_M18_LIVE_SCROLL_V1 makes the scroll use the\n//   same live test as the dark gate. Without the flag the code is unchanged.\n//\n// Bench Unit 2 / IM73D dark-plate (2026-08-09 Captain correction \xe2\x80\x94 mode 18):'),
    (b'static void tempo_scroll_step(float& accum, uint32_t& last_ms, const RenderParams* rp) {\n',
     b'#ifdef K1_M18_LIVE_SCROLL_V1\nstatic void tempo_scroll_step(float& accum, uint32_t& last_ms, const RenderParams* rp,\n                              float live_peak) {\n#else\nstatic void tempo_scroll_step(float& accum, uint32_t& last_ms, const RenderParams* rp) {\n#endif\n'),
    (b'  float idle_px_s = a.silence ? 0.0f : TEMPO_IDLE_RATE;      // halt in true silence\n',
     b'#ifdef K1_M18_LIVE_SCROLL_V1\n  // DEF-003: halt only in TRUE silence, the same test the dark gate uses. A latched\n  // silence flag with a live peak keeps the idle scroll, so the picture keeps travelling.\n  const bool scroll_silent = a.silence && live_peak < TEMPO_PRESENCE_FLOOR;\n  float idle_px_s = scroll_silent ? 0.0f : TEMPO_IDLE_RATE;\n#else\n  float idle_px_s = a.silence ? 0.0f : TEMPO_IDLE_RATE;      // halt in true silence\n#endif\n'),
    (b'  tempo_scroll_step(fx.tempo_scroll_accum, fx.tempo_last_ms, rp);\n',
     b'#ifdef K1_M18_LIVE_SCROLL_V1\n  tempo_scroll_step(fx.tempo_scroll_accum, fx.tempo_last_ms, rp, peak);\n#else\n  tempo_scroll_step(fx.tempo_scroll_accum, fx.tempo_last_ms, rp);\n#endif\n'),
]


def _apply_m18_live_scroll(before):
    for old, new in M18_EDITS:
        if before.count(old) != 1:
            return None
        before = before.replace(old, new, 1)
    return before


def _without_m18_live_scroll(after):
    for old, new in reversed(M18_EDITS):
        if after.count(new) == 1:
            after = after.replace(new, old, 1)
    return after


def _approved_m18_live_scroll(path, before, after):
    return (path == QUIET_MIRROR_PATH
            and hashlib.sha256(before).hexdigest() == M18_BEFORE
            and _apply_m18_live_scroll(before) == after)


def test_waveform_fast_hsv_call_count_frozen():
    src = WAVEFORM_FAST.read_text(encoding="utf-8")
    calls = [
        line
        for line in src.splitlines()
        if re.search(r"\bhsv\s*\(", line) and not line.lstrip().startswith("//")
    ]
    assert len(calls) == WAVEFORM_FAST_HSV_CALLS, (
        f"waveform_fast hsv() call count changed: {len(calls)} "
        f"(frozen {WAVEFORM_FAST_HSV_CALLS})"
    )


def test_forbidden_effect_files_untouched():
    diff = subprocess.check_output(
        ["git", "diff", "--name-only", "HEAD", "--"] + FORBIDDEN,
        cwd=ROOT,
        text=True,
    ).strip()
    violations = []
    for path in diff.splitlines():
        before = subprocess.check_output(["git", "show", f"HEAD:{path}"], cwd=ROOT)
        after = (ROOT / path).read_bytes()
        if not (_approved_quiet_mirror_repair(path, before, after)
                or _approved_prepared_source_isolation(path, before, after)
                or _approved_prepared_level(path, before, after)
                or _approved_palette_fallback(path, before, after)
                or _approved_m18_live_scroll(path, before, after)):
            violations.append(path)
    assert not violations, f"E2 freeze violated; touched:\n{chr(10).join(violations)}"


def test_quiet_mirror_allowance_rejects_other_edits_and_reversal():
    live = (ROOT / QUIET_MIRROR_PATH).read_bytes()
    shifted = _without_m18_live_scroll(live)
    assert hashlib.sha256(shifted).hexdigest() == M18_BEFORE
    assert _approved_m18_live_scroll(QUIET_MIRROR_PATH, shifted, live)
    assert not _approved_m18_live_scroll(QUIET_MIRROR_PATH, shifted, live + b"\n// another edit\n")
    assert not _approved_m18_live_scroll(QUIET_MIRROR_PATH, live, shifted)
    assert shifted.count(SHIFT_CALL) == 1
    levelled = shifted.replace(SHIFT_CALL, LEGACY_RESCUE, 1)
    assert _approved_palette_fallback(QUIET_MIRROR_PATH, levelled, shifted)
    assert not _approved_palette_fallback(QUIET_MIRROR_PATH, shifted, levelled)
    assert not _approved_palette_fallback(QUIET_MIRROR_PATH, levelled, shifted + b"\n")
    assert not _approved_palette_fallback("other.cpp", levelled, shifted)
    assert hashlib.sha256(levelled).hexdigest() == PREPARED_LEVEL_AFTER
    current = _without_prepared_level_edits(levelled)
    assert _approved_prepared_level(QUIET_MIRROR_PATH, current, levelled)
    assert not _approved_prepared_level(QUIET_MIRROR_PATH, current,
                                        levelled + b"\n// another edit\n")
    assert not _approved_prepared_level(QUIET_MIRROR_PATH, levelled, current)
    assert hashlib.sha256(current).hexdigest() == PREPARED_SOURCE_AFTER
    after = _without_prepared_source_edits(current)
    assert _approved_prepared_source_isolation(QUIET_MIRROR_PATH, after, current)
    assert not _approved_prepared_source_isolation(QUIET_MIRROR_PATH, after,
                                                  current + b"\n// another edit\n")
    repair = (b"    // Scrolling can move the two halves apart even while draining. Preserve\n"
              b"    // the requested centre mirror before returning without a new colour seed.\n"
              b"    if (rp->MIRROR_ENABLED) mirror_image_downwards(leds_16);\n")
    assert after.count(repair) == 1
    before = after.replace(repair, b"", 1)
    assert _approved_quiet_mirror_repair(QUIET_MIRROR_PATH, before, after)
    assert not _approved_quiet_mirror_repair(QUIET_MIRROR_PATH, before,
                                            after + b"\n// another edit\n")
    assert not _approved_quiet_mirror_repair(QUIET_MIRROR_PATH, after, before)
    assert not _approved_quiet_mirror_repair("other.cpp", before, after)
