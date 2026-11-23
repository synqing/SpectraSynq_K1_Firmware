# DEF-003: Mode 18 (Waveform Tempo) stops travelling while a live sound is present

Status: FIX LANDED 2026-11-24 on `integrate/fe-s31-bundle-20261124`; `K1_M18_LIVE_SCROLL_V1` is set in `env:k1_fe`, so every FE build
(S3 and S31) carries it. The Captain handed the call to the agent on 24 Nov ("You have access to all the fucking tools you need to get
those answers"); it follows his 9 Aug 2026 ruling that a latched silence flag never zeroes a live signal. The freeze test admits
exactly these edits (`M18_EDITS`). Unit check pending in this file's changelog · Opened: 2026-11-17 ·
Builds affected: every build that runs mode 18 (the logic is the same on ESP32-S3 and ESP32-S31) · Owner lane:
`lane/k1-s31-qualify-20261117`

Abbreviations: SSL = sweet-spot level (`CONFIG.SWEET_SPOT_MIN_LEVEL`), the raw microphone peak below which the drive is
zero. `[AP]` = the one-line-a-second audio status the firmware prints. LED = one pixel of the strip.

## What a person sees
The edge running mode 18 shows a lit picture that stands still: the bright dot is still there and still follows the
level, but nothing flows outward from it. It starts flowing again when a sharp, louder sound arrives, and stops again
about five seconds later. Reported by the Captain on the bare S31-Zero bench unit, lower edge, 17 Nov 2026 ("freezes on
one frame until a sound arrives").

## Mechanism (FACT, source and silicon)
- `effects/light_mode_waveform_tempo.cpp`, in `tempo_scroll_step`: `idle_px_s = a.silence ? 0.0f : TEMPO_IDLE_RATE`.
  The scroll is halted on the RAW silence flag. Tempo confidence is scaled to zero under the flag, so the rate is 0.
- The same file, a few lines below: `dark_gate = (snap.silence && peak < TEMPO_PRESENCE_FLOOR) || !presence`. The dark
  gate treats "flag set but a live peak present" as live (Captain ruling, 9 Aug 2026: a latched silence flag never
  zeroes a live signal). So the dot is painted and the old picture is only faded by `1 - 0.10 x peak` per frame.
- The silence flag (`audio/i2s_audio.h`, IM69D branch) latches after 5 s below a raw level (`rms_raw`) of 0.04 and
  clears only above 0.08 or on a sharp start with raw peak at or above 1.75 x SSL. A steady or soft sound never clears
  it. On the bench unit the loudest test tone reached `rms_raw` 0.0091; the flag cleared only at sharp starts with raw
  peak about 400 or more.
- Result: flag latched + live peak = painted but not travelling. That is the held picture.

## Measured (17 Nov 2026, bare S31-Zero, MAC 1c:29:04:d0:af:fa, image `ef377f2d`, microphone uncalibrated, SSL 120)
Frames read from the unit by the render trace (CRC verified), mode 18:
- Flag set: the lit pattern moved a median 0 LEDs per 0.2 s (mean 1.5 LEDs/s over 543 frames). With a steady tone at
  raw peak 159-173 it was lit in every frame for 10 s and did not travel.
- Flag clear: median 6 LEDs per 0.2 s (mean 29.1 LEDs/s over 366 frames), the 30 LEDs/s idle scroll.
- The render loop did not stall: 2,952 trace frames over 58 s, every gap 18-21 ms.
- The strip showed what was sent: lit width on camera against lit width in the trace, correlation 0.92.
Evidence: `docs/forensics/runtime-evidence/20261117-s31-qualify/` (b3 capture, `rtrace-edge0.json`, pictures).

## Why this unit showed it (INFERENCE from the measurements)
The microphone is uncalibrated, so SSL is the default 120. Quiet-room raw peaks here are 14-85, and ordinary small
sounds land between 120 and the 210 needed to clear the flag: enough to light the dot, not enough to clear the flag.
A calibrated unit moves SSL, which changes how often the state is reached, not whether it exists.

## History: this is the second time (FACT, `git show`)
- `8b1a1976`, 26 Jul 2026, "drain to dark on presence loss instead of freezing": fixed this same held picture by making
  the dark gate `snap.silence || !presence`, so the silence flag alone always drained the edge.
- `b643b8d6`, 11 Aug 2026, "keep the plate lit on quiet-mic units (modes 18 & 32)": quiet-microphone units showed a dead
  plate with a healthy peak, so the gate became `(snap.silence && peak < 0.02) || !presence`. That was right for the
  dark plate, and it re-opened the held picture for any live peak under a latched flag, because the scroll-halt line
  beside it still read the raw flag. Nothing recorded the re-opening.

## Why it was not caught (system, not a person)
- The 9 Aug 2026 ruling was applied to the dark gate; the older scroll-halt line beside it was left on the raw flag.
- Mode 18 is outside the deterministic probe roster, and the emulator music cases never hold the flag set with a live
  peak, so no test rendered this state. The 26 Jul fix shipped with no test, so the 11 Aug change could undo it unseen.
- No rule stopped an effect from reading the raw flag.

## Fix (prepared, not in the tree)
The mode 18 source file is frozen by `tests/test_lever2_no_effect_retune_static.py`, which admits only exact edits the
Captain has approved (5 Nov and 10 Nov 2026). The fix below was written, tested and then taken back out of the tree; the
fixed file, its two tests and the reference frames are kept for the lane in `_scratch/20261117-s31-qualify/fix/`.

`K1_M18_LIVE_SCROLL_V1`: the scroll halts only in true silence, the same test the dark gate uses
(`a.silence && live_peak < TEMPO_PRESENCE_FLOOR`). With the flag latched and a live peak the picture keeps the idle
scroll, exactly as it does with the flag clear. Without the build flag the source compiles as before.
The 5 s silence dwell, the silence classifier and the "never zero a live signal" guard are untouched.

## Gates (prepared with the fix; they land with it)
1. `tests/test_m18_silence_scroll_host.py`: compiles the product effect file on the host and renders fixed inputs.
   - Against the source before the fix: 7 failed (the picture does not travel; flag set differs from flag clear).
   - Against the fixed source: 26 passed. Flag set renders frame-for-frame like flag clear when a live sound is
     present; true silence still drains to dark; a build without the flag renders the frames recorded before the fix
     (`tests/fixtures/m18_silence_scroll/golden.json`, recorded at `ef377f2d`).
2. `tests/test_effect_silence_flag_static.py`: no effect may read the raw silence flag without a live-level test in
   the same statement unless the read is listed, with its reason, in that test.

## Still open (not changed here: each is a product decision)
Raw reads of the silence flag that cut or hold an effect while a live sound may be present:
| Effect file | Line | What it does on the latched flag |
|---|---|---|
| `light_mode_chroma_constellation.cpp` | `hard_gate = snap.silence` | hard gate |
| `light_mode_dense_forge.cpp` | `hard_gate = snap.silence` | hard gate |
| `light_mode_dense_forge_chord.cpp` | `hard_gate = snap.silence` | hard gate |
| `light_mode_percussion_burst.cpp` | `hard_gate = snap.silence` | hard gate |
| `light_mode_river_surge.cpp` | `!snap.silence` in the surge trigger | no surge |
| `light_mode_tempo_comet_anticipate.cpp` | `if (audio.silence)` | silence branch |
Mode 18 also goes fully dark between separated hits (drain at x0.82 a frame when presence is lost): measured at
2 clicks a second, 13 to 36 dark frames in every 51. That is the existing design, noted against "never a gap".

## Closure
Closed when the Captain approves the edit to the frozen file, the fix and its gates land, he accepts the look on the
plate with the flag on, and the flag's place in the product default is ruled.

## Status log
| Date | Status | Evidence |
|---|---|---|
| 2026-11-17 | OPEN, mechanism proven on silicon | b3 render trace, per-second table, camera match |
| 2026-11-17 | FIX PREPARED, NOT LANDED | host gate red on the old source (7 failed), green on the fix (26 passed); class scan written; blocked by the E2 effect freeze pending the Captain |

## Unit check, 24 Nov 2026
S31-Zero, image `f5aae42c` (flag on), upper edge mode 18, steady quiet 1 kHz tone with the silence flag latched throughout: travel 10.0 LEDs/s, median 1 LED per 0.2 s, 9 % of steps zero. Before the fix (17 Nov, `ef377f2d`, same tool): 1.5 LEDs/s, median 0, 24 % zero. Evidence: `docs/forensics/runtime-evidence/20261124-s31-bundle/m18-latched-tone/`.
