---
abstract: "Lane A prediction, written before any emulator run (17 Nov 2026). Derived from the source at ef377f2d: what the secondary edge (mode 18, Waveform Tempo) should do on each chip for each planned case, and whether the ESP32-S3 and ESP32-S31 builds should differ."
---

# Lane A prediction (written before the first emulator run)

Written: 2026-11-17, after builds only (no emulator run yet). File timestamp is the receipt.
Source read: `effects/light_mode_waveform_tempo.cpp` (whole file), `audio/i2s_audio.h` 1186-1300 and 1381-1510,
`audio/k1_audio_snapshot.cpp`, `system/globals.h` 891-1006, `visual/lightshow_modes.h` 806-830,
`SPECTRASYNQ_K1_FIRMWARE.ino` 286-372 and 1795-1850, `visual/led_utilities.h` show paths.
Abbreviations: SSL = sweet-spot level, the raw-peak threshold (`CONFIG.SWEET_SPOT_MIN_LEVEL`, 120 on the uncalibrated
board); RMS = root mean square; AP = audio processing.

## What drives mode 18 (FACT, from source)

Inputs per render frame: `peak` = max(snapshot `peak_scaled`, live `waveform_peak_scaled`); snapshot `vu_level`,
`silence`, `spectral_energy`, `novelty`; tempo `confidence`, `bpm`, `phase01`; frame time step from `millis()`.

- `peak_scaled` follows `max(0, max_raw - SSL) / follower`. Raw peaks at or below SSL give exactly 0 drive
  (`i2s_audio.h:1204-1211`), and the value releases at 0.15 per audio frame, so it falls under 0.02 about 0.2 s after
  the sound stops.
- `silence` (flag `K1_AP_DRIVE_CONTRACT_V1` is not set in any env used here): the RMS state goes "silent" when raw
  RMS < 0.04 and stays until RMS > 0.08, or until the joint test fires (peak-to-mean over 64 frames >= 2.10 AND
  current raw peak >= 1.75 x SSL = 210). `silence` becomes true after 5,000 ms of continuous silent state
  (`SILENCE_DWELL_MS`) and is cleared only by the two exits above. `waveform_peak_scaled` is NOT zeroed when silence
  latches in these builds (that line is inside the unset flag).
- Mode 18, per frame:

| State | Condition | Fade per frame | Scroll | Paint | What the edge does |
|---|---|---|---|---|---|
| D (drain) | `(silence && peak < 0.02)` or no presence (level < 0.02, or thin spectrum and level < 0.08) | x0.82 | still applied | none | drains to exactly 0 in about 56 frames (0.42 s at 133 frames/s), then all-zero frames |
| M (moving) | presence, silence false | x(1 - 0.10 x peak) | 30 px/s idle, blended to tempo rate by confidence 0.30-0.60 | one pixel at centre + peak x 80 (clamped to the end), then mirrored | scrolling trail |
| H (halt) | presence, silence true, peak >= 0.02 | x(1 - 0.10 x peak), i.e. 0.90-0.998 | 0 unless tempo confidence > 0.30 | same single pixel | no motion: the old picture fades slowly and the same pixel is repainted |

- FACT: no state has fade exactly 1.0 with zero scroll and a lit frame. Fade is exactly 1.0 only when peak is 0, and
  with peak 0 the state is D unless `vu_level` alone holds presence with silence false (then it scrolls).
- INFERENCE: a visibly "held" lit frame can come from two places in this logic, both needing `peak >= 0.02`
  continuously (raw peak staying above about SSL + 3):
  1. State H: silence has latched (5 s after the last exit) while a steady or low sound keeps the raw peak just above
     SSL but its RMS under 0.08 and without a peaky burst >= 210. Scroll stops, the picture stays. A peaky sound
     (>= 210, crest >= 2.10) clears `silence` and the scroll restarts: "holds until a sound arrives".
  2. State M with constant peak: the single source pixel is repainted at the same place every frame and the trail
     reaches a steady pattern. At peak near 1 the source pixel is the last pixel of the edge (and its mirror), so
     there is no trail at all: the frame is constant while the sound is steady.
- INFERENCE: at the silicon rest numbers (raw peak 24-89, below SSL 120; RMS 0.0005-0.0009) `peak` is 0, so the
  state is D and the secondary is dark. The silicon log's `silence` 0 and 1 values are consistent with the 5 s dwell
  after each port-open reset (`boot.txt` line 4 shows a reset), not with un-latching. Not verified here.

## Chip difference

HYPOTHESIS H0: with the declared 1.0 s epoch, the S3 and S31 builds give byte-identical frames on both edges in every
case. Reason: same source and flags, application clock forced to the replay clock on both (7,500 us per hop), seeded
randomness, lockstep render; the previous port run matched 27 of 27 declared-epoch cases. Falsified by any DIFFER
that survives the epoch paired control. Risk named in advance: the low-level cases sit near thresholds (0.02, 0.04,
SSL) where a last-bit float difference between the Xtensa and RISC-V maths could flip a branch; music cases did not
show this before.

## Per-case prediction (secondary edge B, mode 18; same for both chips unless stated)

| Case | Input | Predicted B behaviour | Lit held-frame runs? | Chips differ? |
|---|---|---|---|---|
| a | digital silence | D throughout. All-zero frames after the startup fade | No lit run. One long run of identical dark frames | No |
| b | low level at silicon rest numbers (raw peak 24-89, RMS about 0.0007) | D throughout: peak 0, silence latches 5 s after start. Dark | No lit run | No |
| c | low level 6 s, 1 kHz tone 4 s above SSL, low level 12 s | Dark before the tone. Tone start: peaky, >= 210, so silence clears; edge lights. Steady tone: constant source pixel (state M, later H if silence re-latches 5 s after the onset because tone RMS < 0.04). After the tone: peak under 0.02 within about 0.2 s, then drain, dark within about 0.6 s of tone end, dark to the end | Yes, DURING the steady tone (identical or near-identical lit frames). None in the quiet after the tone | No |
| c2 | same with the tone at the silicon level (raw peak 53-65, below SSL) | Dark throughout | No lit run | No |
| d, e | music | Moving trail; drains in gaps. Short identical runs only where the peak sits at the clamp | Short only | No |

Primary edge A (Bloom, mode 3) is not predicted in detail; it is expected dark or near-dark in a, b, c2.

Bench profile (`K1_AP_SUBSONIC_HPF_V1`, `K1_TEMPO_CONSUMER_BANDS_V1`, single-wire WS2812 8-bit output): same
table. The 8-bit output with temporal dithering can make a slowly fading 16-bit picture look constant for longer, or
flicker by one step; that is why identical and near-identical runs are reported separately.

## What the emulator cannot show (stated up front)

LED emission is skipped and the render is locked to the audio hop. A frame that is correct in the buffer but not sent,
sent late, or repeated by the LED driver or by task scheduling on the real S31 is invisible here. "No lit hold on
either chip in the emulator" is therefore a legitimate outcome and would point at input level (not matched) or at the
emit and scheduling path, not at the mode-18 arithmetic.

## What would prove me wrong

- Any case DIFFER between chips after the epoch control (falsifies H0).
- A lit identical-frame run in case a, b or c2, or in the quiet tail of c (falsifies the state table).
- No lit run during the steady tone of c (falsifies the constant-source-pixel inference).

| Date | Author | Change |
|---|---|---|
| 2026-11-17 | agent:claude (Lane A) | Created before the first emulator run. |

## Addendum 1 (17 Nov 2026, 12:58Z; after step 1, before any step-2 run)

What step 1 showed (one case, k1_fe_emu, both chips; output `runs/step1-fe-*`): my level model was wrong by a
factor of 2.4. `CONFIG.SENSITIVITY` defaults to 2.4 (`system/globals_config.cpp:72`), so the firmware's raw peak
is mic count x 8 x 2.4 = x19.2, not x8. The step-1 "low" input therefore read max_raw about 58-211 (straddling
SSL 120), not 24-89. With it the secondary was lit in 1,516 of 1,600 frames and `silence` latched at 4.0 s. That
run is NOT a test of prediction (b); the input was not at the silicon level. It is kept as case f.

Inputs rebuilt before any comparison (same fixed-seed method, the first four arrays unchanged, two added):
`rest4` reads, after the bench 110 Hz high-pass, max_raw 29-101 (median 53) and rms_raw 0.0004-0.0011 (silicon:
24-89, 0.0005-0.0009), with an unfiltered raw peak of 3-9 and raw RMS 1.1-5.5 (silicon: 3-8, 1.0-6.7) from a slow
1-5 count offset. `tone_sil4` adds a 1.5-count 1 kHz tone (high-passed max_raw 44-93; silicon 53-65).

Predictions for the step-2 and step-3 matrix (secondary edge B, mode 18; chips predicted identical in every case):

| Case | Bench profile (has the 110 Hz high-pass on the peak) | FE product profile (no high-pass) |
|---|---|---|
| a-silence | dark, no lit run | dark, no lit run |
| b-rest | dark: high-passed peak stays under SSL, peak_scaled 0, drain state. No lit run | NOT dark all the time: the slow offset counts in the peak (full-band max_raw 58-173), so the drive is above zero when the offset is high. Expect lit patches that come and go with the 4 s offset cycle; once silence latches (about 4 s in) they do not scroll (halt state) |
| c-tone-loud | as the first table: lit during the tone with a constant source pixel at the edge ends, dark within about 0.6 s after it, dark in the tail | same during the tone; tail as b-rest for this profile |
| c2-tone-soft | dark throughout | as b-rest for this profile |
| d-music, e-music-gap | moving; no long lit hold | same |
| f-floor-above-ssl | first 4 s: moving (silence not yet latched). From about 4 s: halt state: lit, no scroll, picture kept and repainted at the source pixel, which moves with the peak. Not byte-identical frame to frame (the peak changes every hop) but with no motion. The 0.3 s burst at 9.0 s clears silence (peaky, >= 210): scroll restarts for about 5 s, then halts again | same |
| g-steady-noise | as f, brighter and further from the centre. Silence still latches although max_raw > 210, because the peak-to-mean ratio of steady noise stays under 2.10 | same |

If f or g shows continuous scrolling after 4 s with silence latched and tempo confidence under 0.30, the halt-state
reading of the source is wrong.

## Addendum 2 (17 Nov 2026, 13:40Z; written AFTER the bench results, as a record, not as a prediction receipt)

At about 13:24Z, after one bench case (rest level, S31) showed the silence flag never latching and before any
other bench result existed, I formed this hypothesis in the session: on the bench profile the 5 s silence timer is
restarted each time the smoothed peak re-enters the silent sweet-spot state (enter at 0.35 x SSL = 42, leave at
0.55 x SSL = 66; `i2s_audio.h` 1296-1329), and my rest-level input crosses that band every few seconds. Forward
predictions made then, with no file written at the time (so there is no timestamped receipt for them):

| Prediction (bench profile) | Outcome |
|---|---|
| digital silence latches once, at about 6.5 s | held: 6.505 s on both chips |
| g-steady-noise latches at 5.0 s, then lit with no scroll | held: 5.005 s; no-scroll runs follow |
| f-floor-above-ssl probably latches at 5.0 s | held: 5.005 s |
| c2-tone-soft never latches | **wrong**: latched at 11.16 s and stayed latched |

Scorecard for the earlier, timestamped predictions:
- Chips identical in every case (H0): held on the product profile (8 of 8); **wrong on the bench profile** for
  e-music-gap (3 frames, one 8-bit step, repeatable 20 of 20 on each chip).
- a, b, c2 dark on the bench profile: held. b and c2 lit in patches on the product profile: held.
- c: lit during the tone, dark soon after: held. "Identical or near-identical lit frames during the tone":
  byte-identical was wrong (longest 45 ms); the picture is two end pixels whose level follows the peak.
- f, g: halt once silence latches, restart at the burst, halt again: held on both profiles.
- "silence latches about 5 s in" for the bench rest level (first table, case b): **wrong**, it never latched in 12 s.
- "No state has fade exactly 1.0 with zero scroll and a lit frame": consistent with the data (no byte-identical
  lit run longer than 45 ms anywhere).

## Addendum 3 (17 Nov 2026, 13:50Z; before any run of the cases named here)

New cases asked for by the orchestrator, to be run on the four images that already exist (no build):

- `h-hold-a`, `h-hold-b`: one input, two capture windows. 3 s linear fade-in to a steady 1 kHz tone whose raw
  peak reads about 155-173 (between SSL 120 and the 210 break level), held to 20.0 s; a 0.3 s burst at about
  1,150; the same tone for another 14.95 s. Window a = 0-15 s of audio, window b = 17.25-32.25 s.
- `b2-rest-steady`: 16 s of a rest-level floor with a constant noise level (no 4 s wander).

Predictions (secondary edge, mode 18; application time = audio time + 1.0 s):

| Case | Prediction |
|---|---|
| h-hold-a | Dark until the fade-in passes raw peak about 123 (about 3.2 s). Then lit and travelling at about 30 LEDs/s until `silence` latches. Latch between 5.0 and 7.5 s (5 s after the last entry to the silent sweet-spot state, which happens during the fade-in while the smoothed peak is under 42). After the latch: lit, travel near 0, to the end of the window |
| h-hold-b | Lit and not travelling until the burst at 21.0 s. Burst clears `silence`: travelling at about 30 LEDs/s for about 5 s. `silence` latches again between 26.0 and 26.6 s; lit and not travelling to the end |
| b2-rest-steady, bench profile | `silence` latches once, between 6.0 and 7.5 s, and stays latched (the smoothed high-passed peak, about 50-60, never rises over 66, so the timer is not restarted). Secondary dark throughout |
| b2-rest-steady, product profile | not predicted for the latch time (the slow offset moves the full-band peak across the band). Secondary lit in patches as in b-rest |
| chips | identical frames in all three cases on both profiles |

If h-hold shows travel staying near 30 LEDs/s after the latch, the halt reading is wrong. If b2 on the bench
profile does not latch, the timer-restart explanation of case b is wrong.

## Addendum 4 (17 Nov 2026, 13:58Z; scorecard for addendum 3, written after the S31 runs)

Run on the two S31 images only (the S3 build folder had been emptied by PlatformIO; see RESULT.md).
- h-hold-a: lit from about 3.1 s; `silence` latched at 6.505 s (predicted 5.0-7.5 s): held. After the latch the
  trail shrinks to the source pixel and its mirror and stays there to the end of the window: held ("lit, travel
  near 0"). I had not predicted that the picture would shrink to a single pixel pair.
- h-hold-b: held dot until the burst at 21.01 s; trail grows for 5.2 s; `silence` latches again at 26.2 s
  (predicted 26.0-26.6 s); dot again to the end: held.
- b2-rest-steady, bench profile: secondary dark throughout: held. Latches once and stays latched: held. Time
  5.005 s, **outside my 6.0-7.5 s window**: with a steady floor the timer was never restarted at all.
- Chips identical: not tested yet for these cases (S31 only).

## Addendum 5 (17 Nov 2026, 14:00Z; before the final rebuild and re-run at the orchestrator's commit)

What changed in the firmware between the content my images were built from (0bd3a282) and b4aa4ae1, read from
`git diff 0bd3a282 b4aa4ae1 -- SPECTRASYNQ_K1_FIRMWARE` (FACT):
- `audio/i2s_audio.h`: the once-a-second status print gets a "room in the transmit buffer" condition under
  `K1_PLATFORM_S31 && !K1_EMU_FIXTURE`. Both S31 emulator envs define `K1_EMU_FIXTURE`, so they compile the
  original line. S3 builds do not define `K1_PLATFORM_S31`.
- `system/system.h`, `init_usb()`: on `K1_PLATFORM_S31` the USB serial write timeout is 1 ms instead of 20 ms.
  This line IS compiled into both S31 emulator images. S3 images keep 20 ms.
Nothing in the audio maths, the effects or the LED output path changed.

Predictions for the final re-run (11 cases, both profiles, both chips, clean tree):
1. Every S3 case gives the same frame payload (sha256) as in the first matrix (8 cases).
2. Every S31 case gives the same frame payload as before (8 matrix cases and the 3 extra cases): the write
   timeout changes how long a blocked print waits in emulated real time, and the replay clock that drives audio
   and rendering does not depend on that.
3. Cross-chip, product profile: 11 of 11 MATCH.
4. Cross-chip, bench profile: 10 MATCH and 1 DIFFER, the same e-music-gap frames 392, 394, 397.
5. The extra cases b2, h-hold-a, h-hold-b MATCH across chips on both profiles.
Any S31 payload that differs from its earlier payload would mean the serial timeout reaches the replay, which I
do not expect and would have to localise before reporting anything else.

## Addendum 6 (17 Nov 2026, 14:03Z; replaces the premise of addendum 5, still before any rebuild)

The orchestrator is withdrawing the 1 ms USB write timeout (it damaged a large trace download on the real
board). The final commit will have `system/system.h` back at its 0bd3a282 content and keep only the status-print
room check in `audio/i2s_audio.h`, which is excluded under `K1_EMU_FIXTURE`. One build-recipe line also changes:
`targets/esp32s31/main/CMakeLists.txt` requires `esp_psram` (an include path).

So the S31 and S3 emulator images at the final commit compile the same firmware source text as my images did.
Predictions 1 to 5 of addendum 5 stand unchanged (every case's frame payload equal to its earlier payload on both
chips; product 11 of 11 MATCH; bench 10 MATCH and the same 1 DIFFER; cases b2 and h MATCH across chips).

Image hashes: I expect every firmware.bin sha256 to DIFFER from the earlier ones even with identical code,
because each image carries the commit id and a build time. Hash equality is therefore not the test; frame
payload equality is. Second check I will make: the code and data section sizes of each new S31 emulator ELF
against the old one (expected equal, since the stamp strings have fixed lengths).
