---
abstract: "Lane A of the ESP32-S31 qualification, 17 Nov 2026. Emulator comparison of the K1 firmware on the ESP32-S3 and ESP32-S31 with the same input, both LED edges captured every audio hop, secondary on mode 18 (Waveform Tempo). Product profile: 8 of 8 cases identical. Bench profile (the Captain's board): 7 identical, 1 differs by one 8-bit step in 3 pixels, from the audio side. The held picture on the secondary appears on both chips identically, only when the input peak is above the silence threshold level; at the measured rest level the bench secondary is dark on both. Simulated, not hardware."
---

# Lane A: S3 against S31 in the emulator, and the mode-18 hold

Every number here is **simulated, not hardware** (esp-emu 0.49.0). LED emission is skipped and the render is
locked to the audio hop, so wire timing, task scheduling and the LED driver are outside this evidence.
Labels: FACT (receipt named), INFERENCE (fits the facts, not proven), HYPOTHESIS (not tested).
Abbreviations: SSL = sweet-spot level, the raw-peak threshold (120 on the uncalibrated board); RMS = root mean
square; hop = one 96-sample audio block, 7.5 ms.

## Answers

**Question 1. Same source, same input: do the two chips produce different light frames?**

- Product profile (`k1_fe_emu`, 16-bit WS2816 path): **no difference found**. 8 cases, 14,014 frames per chip, both
  edges: every frame and its metadata identical. FACT.
- Bench profile (the profile of the Captain's bare S31-Zero, 8-bit WS2812 path): **yes, a very small one**.
  7 of 8 cases identical. In one music case 3 frames of 2,000 differ, one pixel each, by one 8-bit step, on the
  secondary edge only. It repeats exactly: 20 of 20 repeats on each chip gave that chip's own result. It starts on
  the audio side, not in the LED code, and is not caused by the clock. FACT. Cause: HYPOTHESIS below.

**Question 2. Does the held lit frame on the secondary appear on both chips, or only on the S31?**

- **Both chips, identically, and only for input above the SSL level.** With a floor whose raw peak is above SSL
  and whose RMS is far under the silence threshold (cases f, g), the secondary stops scrolling and keeps a lit
  picture from the moment the `silence` flag latches, and starts scrolling again when a short burst clears the
  flag. Same frames on S3 and S31, on both profiles. FACT.
- **At the Captain's measured rest level, and at his measured tone level, the bench secondary is dark on both
  chips for the whole case.** No held lit frame was reproduced at those levels. FACT.
- No **byte-identical** lit frame was held anywhere: the longest run of byte-identical lit frames is 45 ms. The
  hold is a picture that stops moving and fades slowly while one source pixel is repainted. FACT.
- So in the emulator the hold is a property of mode 18 and the silence flag, not of the chip.
- With the board's own numbers at a measured hold (orchestrator's capture on the real S31: `silence`=1, steady
  tone, max_raw 159-173, peak_scaled about 0.4), case h reproduces it on the S31 images of both profiles: lit,
  and the trail shrinks to one pixel pair that stays put; a burst makes it travel for 5.2 s; then it stops
  again. S3 side of case h: NOT RUN YET (see "Extra cases").
- NOT ANSWERED by any emulator run: the LED send path, task timing and USB serial of the real S31. The
  orchestrator reports (camera, real board) that the freeze the Captain saw is mainly an S31-only stall in the
  USB serial write when the host port is open but not read. The emulator has no USB host and these envs log
  on UART0, so a MATCH here says nothing about that.

## Runs and their status

| Run folder (under `_scratch/20261117-s31-qualify/laneA/runs/`) | Chip, env | Built from | Status |
|---|---|---|---|
| `fe2-esp32s3` | S3, `k1_fe_emu` | ef377f2d, clean tree | **valid**, 8 of 8 accepted |
| `fe3-esp32s31` | S31, `k1_fe_emu` | ef377f2d, clean tree, image 35c0fb6b... | **valid**, 8 of 8 accepted |
| `bench-esp32s3` | S3, `k1_fe_bench_b489_emu` | ef377f2d + the five Lane A files (= commit 0bd3a282, byte-identical) | **valid**, 8 of 8 accepted |
| `bench-esp32s31` | S31, `k1_s31_zero_bench_emu` | same content, image 05747610... | **valid**, 8 of 8 accepted |
| `stress-bench-e-esp32s3`, `stress-bench-e-esp32s31` | the two bench images above, not rebuilt | | 20 repeats each of the differing case |
| `epoch-control-bench-e` | the two bench images above, not rebuilt | | clock control |
| `fe-esp32s3` | S3, `k1_fe_emu` | ef377f2d | valid repeat, 6 cases (music source missing at the time) |
| `step1-fe-esp32s31`, `fe-esp32s31` | S31, `k1_fe_emu` | **defective build**, image 8901893b... | **not evidence for question 1**; kept as a converter comparison |
| `fe2-esp32s31` | S31 | build failed in 3 s | failed attempt, 0 cases |
| `smoke-bench-*` | both | as the bench runs | one-case checks of the tap |

The defective S31 build (FACT): I started the S3 and S31 builds in one command at 12:36:42Z. PlatformIO keeps a
temporary `SPECTRASYNQ_K1_FIRMWARE.ino.cpp` in the source folder while it builds; the S31 project lists its
sources by scanning that folder when it configures, and picked the file up. The S31 image then contained
PlatformIO's conversion of the sketch as its only sketch unit instead of the S31 project's own
(`riscv32-esp-elf-objdump --dwarf=info` on the image). After a fresh configure with nothing else building, every
S31 image used here was checked before any case ran (`s31_image_check.sh`: 2,002 sources, no reference to the
temporary file, sketch unit `k1_sketch.ino.cpp`). Defective against clean S31 image, 6 shared cases: 6 MATCH
(`results/s31-defective-vs-clean.json`).

## Product profile (`k1_fe_emu`)

`python3 tools/esp_emulator/cross_chip_compare.py --base <fe2-esp32s3> --other <fe3-esp32s31> --output <json>`
exit status **0**: 8 MATCH, 0 DIFFER, 0 not compared (`results/fe-cross-chip-clean.json`, `.stdout.txt`).

| Case | Chips | Secondary lit frames (S3 / S31) | Silence first latched, s | Byte-identical lit run, longest | No-scroll lit runs of 250 ms or more: count, longest | Prediction |
|---|---|---|---|---|---|---|
| a-silence (digital silence) | MATCH | 0 / 0 of 1,080 | 6.505 | none | 0 | right (dark) |
| b-rest (silicon rest level) | MATCH | 853 / 853 of 1,600 | 5.005 | none | 3, 2.02 s | right. INFERENCE for a real board: this profile has no high-pass, so the slow 1-5 count offset I put under the noise (to match the board's unfiltered raw peak 3-8) lifts the peak over SSL; the board's true low-frequency content was not measured |
| c-tone-loud | MATCH | 1,280 / 1,280 of 2,000 | 5.5075 | 0.015 s | 4, 2.03 s | partly right: lit during the tone at the two end pixels, but not byte-identical |
| c2-tone-soft (silicon tone level) | MATCH | 1,248 / 1,248 of 2,000 | 5.5075 | none | 5, 2.03 s | right (as b on this profile) |
| d-music | MATCH | 1,334 / 1,334 of 1,334 | never | none | 0 (longest 0.045 s) | right (moving) |
| e-music-gap | MATCH | 1,638 / 1,638 of 2,000 | never | none | 0 (longest 0.068 s) | right (moving) |
| f-floor-above-ssl | MATCH | 1,880 / 1,880 of 2,000 | 5.005 | none | 4, 3.67 s | right (halt from the latch, restart at the burst, halt again) |
| g-steady-noise | MATCH | 2,000 / 2,000 of 2,000 | 5.005 | none | 4, 3.83 s | right |

Audio-side checksums (the fixture's per-hop `N` lines) are identical between the chips at every hop of every case
on this profile. FACT.

## Bench profile (`k1_fe_bench_b489_emu` on S3, `k1_s31_zero_bench_emu` on S31)

Same command on `bench-esp32s3` and `bench-esp32s31`: exit status **1**: 7 MATCH, **1 DIFFER**, 0 not compared
(`results/bench-cross-chip.json`, `.stdout.txt`). 14,014 frames per chip compared; no frame with differing metadata.

| Case | Chips | Secondary lit frames (S3 / S31) | Silence first latched, s | Byte-identical lit run, longest | No-scroll lit runs of 250 ms or more: count, longest | Prediction |
|---|---|---|---|---|---|---|
| a-silence | MATCH | 0 / 0 of 1,080 | 6.505 | none | 0 | right (dark) |
| b-rest (silicon rest level) | MATCH | **0 / 0 of 1,600** | never in 12 s | none | 0 | dark: right. Silence latch about 5 s in: **wrong** |
| c-tone-loud | MATCH | 579 / 579 of 2,000 | never in the capture | 0.045 s | 0 | lit only during the tone (two end pixels), dark 0.35 s after: right. Byte-identical during the tone: wrong |
| c2-tone-soft (silicon tone level) | MATCH | **0 / 0 of 2,000** | 11.16 | none | 0 | dark: right. "Never latches": **wrong** |
| d-music | MATCH | 1,334 / 1,334 of 1,334 | never | none | 0 (longest 0.037 s) | right |
| e-music-gap | **DIFFER** | 1,641 / 1,641 of 2,000 | never | none | 0 (longest 0.105 s) | "chips identical": **wrong** |
| f-floor-above-ssl | MATCH | 1,896 / 1,896 of 2,000 | 5.005 | 0.015 s | 4, 2.75 s | right |
| g-steady-noise | MATCH | 2,000 / 2,000 of 2,000 | 5.005 | none | 6, 1.86 s | right |

The rest-level input does land in the silicon's range on this profile: producer level 0.00035-0.0011 against the
board's rms_raw 0.0005-0.0009; `peak_scaled` exactly 0 in every frame (board: 0.000-0.001). FACT.

### The one difference (e-music-gap, bench profile)

- FACT: frames 392, 394 and 397 (4.95-4.99 s), secondary edge, one pixel each, one colour channel one 8-bit step
  apart (for example red 126 on S3, 127 on S31). Primary edge identical.
- FACT: `stress_repeat.localise` puts the first divergence on the producer (audio) side at hop 4, 522 hops before
  the first differing pixel. The render input that differs is `waveform_peak_scaled`, at 343 of 2,000 captured
  frames, by at most 1.65e-05; `audio_vu_level` differs at 5 frames by 1 part in 65,536.
- FACT: on this profile the chips' audio checksums differ at 348 of 2,134 hops in e-music-gap and at 149 of 2,934
  hops in d-music (whose captured frames still match), and at no hop in the six synthetic cases.
- FACT, determinism: `stress_repeat.py run --case e-music-gap --runs 20 --parallel 4` on the S3 bench image: 20 of
  20 accepted, one payload group, equal to the matrix run; "0 of 20 diverged: true rate below about 0.150 at 95%
  confidence". S31 bench image, 20 runs, parallel 5: 20 of 20
  accepted, one payload group, equal to the S31 matrix run, same bound. The two groups differ from each other, so
  the difference is steady, not run-to-run variation (`results/stress-bench-e-esp32s3.json`, `-esp32s31.json`).
- FACT, clock control (`epoch_control.py`, method of the 15 Nov control): the same case on both chips with the
  clock declared at 2.0 s instead of 1.0 s gives the same difference (3 frames on B, 348 hops, first at hop 5).
  The clock is not the cause.
- HYPOTHESIS, not tested: the bench-only 110 Hz high-pass on the peak measure (`K1_AP_SUBSONIC_HPF_V1`, a
  single-precision recursive filter compiled with fast-math by two different compilers) rounds differently on
  the two CPUs when samples are large. It fits: only the bench profile, only loud music, and it enters through the
  peak. Test that would settle it: the bench emulator env built once without that flag on both chips (needs one
  more env or a flag override; not done, outside this lane's edit list).

### The hold (question 2), in detail

FACT, from the source at ef377f2d and from cases f and g on both profiles and both chips:

1. Mode 18 scrolls its trail at 30 pixels per second unless the `silence` flag is set; then the scroll rate is
   zero unless tempo confidence is above 0.30.
2. It keeps painting one source pixel while `peak_scaled` is 0.02 or more, that is while the raw peak is above
   about SSL + 3. Below that it drains to black in about 0.4 s.
3. On the microphone path `silence` latches after 5 s of low RMS (under 0.04) and is cleared by RMS over 0.08 or
   by a peaky sound of at least 1.75 x SSL (`i2s_audio.h` 1416-1481). A steady low sound above SSL does neither.
   The line-input path has its own silence logic (`i2s_audio.h` 570, 610), not exercised here.

So a room level that keeps the raw peak above SSL while staying quiet and steady gives: lit, scrolling for 5 s,
then a picture that stays put and fades slowly, until a sharper sound arrives. In case f on the bench profile:
silence latches at 5.005 s, no scroll step from 5.9 s to 8.65 s, burst at 10.0 s, scrolling until about 15.2 s,
then no scroll to the end of the capture. See `strips/bench-f-floor-above-ssl-esp32s3.png` and
`strips/bench-g-steady-noise-esp32s3.png` (diagonal streaks = moving, horizontal streaks = held).

INFERENCE: on the bench profile the 5 s timer is restarted each time the smoothed peak falls back under
0.35 x SSL (42) after rising over 0.55 x SSL (66) (`i2s_audio.h` 1296-1329). The board's rest peak (24-89)
straddles that band, so at rest `silence` can stay 0 for long stretches or stay 1, depending on history. Predicted
from this in the session at about 13:24Z, before the other bench results existed (no file was written at that
moment; recorded afterwards in `PREDICTION.md` addendum 2): digital silence latches at about 6.5 s (it did,
6.505 s), g and f latch at 5.0 s (they did, 5.005 s). It failed for c2 (latched at 11.16 s), which showed a
latched flag is not cleared by the rest floor. The emulator does not print the state that restarts the timer, so this is not directly observed.
My own rest-level input wanders on a 4 s cycle, which by itself can prevent latching; "never latches at rest"
would over-read case b.

## Extra cases after the first matrix (S31 images only so far)

Asked for by the orchestrator at 13:48Z; predictions in `PREDICTION.md` addendum 3 before the runs. Run with
`run_cases_nobuild.py` on the two S31 images of the matrix (hashes checked), 3 of 3 accepted on each. The S3
images no longer existed (see "PlatformIO empties its build folder"), so the cross-chip comparison of these
cases waits for the final rebuild.

| Case | Profile | `silence` | Secondary edge |
|---|---|---|---|
| b2-rest-steady (rest level, constant noise level, 16 s) | bench | latches at 5.005 s, stays latched | dark in all 2,000 frames, peak_scaled 0 |
| b2-rest-steady | product | latches at 5.005 s, stays | lit in 1,129 of 2,000 frames (slow offset, no high-pass) |
| h-hold-a (fade-in to a steady tone, max_raw 165-181 after the high-pass, peak_scaled 0.42) | bench | latches at 6.505 s | lit from about 3.1 s; trail of 11-26 pixels per half while `silence`=0; from the latch it shrinks to 2 pixels at index 113 and stays to 16.0 s |
| h-hold-b (same input, across the burst at 21.01 s) | bench | 1 until 21.01 s, 0 until 26.2 s, then 1 | 2 pixels until the burst; trail grows to 66 pixels per half over 5.2 s; back to 2 pixels from about 27 s to 33.25 s |
| h-hold-a, h-hold-b | product | same times | same picture (1 pixel per half when held) |

So a rest-level floor with a steady noise level does latch `silence` (as the real board does); case b did not
only because its level crossed the 42-66 band every 4 s. And at the level where the real board was measured
holding, the emulated S31 holds too. Pictures: `strips/bench-h-hold-a-esp32s31.png`, `-h-hold-b-`, `-b2-`.

Hardware counterpart (FACT reported by the orchestrator, real S31-Zero, bench image with the two-edge tap, not
measured by this lane): secondary edge, `silence`=1, steady tone at max_raw 154-223: lit in 51 of 51 frames a
second for 14 s, travel median 0 LEDs per 0.2 s (mean 2.9 LEDs/s over 1,375 frames). That is case h on silicon.

## Travel per case

Two figures (definitions in `freeze_analysis.py`): scroll travel = pixels moved by detected scroll steps, per
second; pattern shift = median outward shift of the lit pattern between frames 0.2 s apart. Same on S3 and S31
in every matrix case. Orchestrator's real-board figures for comparison (primary edge, mode 18): 1.5 LEDs/s with
`silence`=1, 29.1 LEDs/s and a median 6 LEDs per 0.2 s with `silence`=0.

| Case | Product: scroll travel LEDs/s, `silence`=1 / 0 | Product: pattern shift per 0.2 s, 1 / 0 | Bench: scroll travel LEDs/s, 1 / 0 | Bench: pattern shift per 0.2 s, 1 / 0 |
|---|---|---|---|---|
| b-rest | 0.0 / 29.1 | 0 / 6 | dark | dark |
| c-tone-loud | 0.4 / 30.0 | 1 / 6 | - / 29.3 | - / 6 |
| c2-tone-soft | 0.0 / - | 0 / - | dark | dark |
| d-music | - / 37.3 | - / 12 | - / 40.3 | - / 11 |
| e-music-gap | - / 30.6 | - / 6 | - / 31.4 | - / 5 |
| f-floor-above-ssl | 0.0 / 29.5 | 0 / 6 | 6.9 / 31.1 | 0 / 6 |
| g-steady-noise | 0.3 / 30.4 | 5 / 3 (not valid, see below) | 5.4 / 30.3 | 5 / 3 (not valid) |

Reading it: with `silence`=1 the scroll stops (0.0-0.4 LEDs/s on 16-bit data); with `silence`=0 it runs at the
30 LEDs/s idle rate or faster on music. The bench figures of 5-7 LEDs/s under `silence`=1 are the instrument's
false steps on dithered 8-bit data, not motion (same input reads 0.0-0.3 on the product profile). The pattern
shift is not valid for g: its source pixel moves with the level and the fade is fast, so the pattern changes
without scrolling. For case h neither figure applies once held: fewer than 6 pixels are lit; the trail length
in the table above is the measure there.

## Finding: PlatformIO and S31 builds collide in one checkout

- What: `targets/esp32s31/tools/k1_pio_profile.py` builds the S31 source list by scanning the firmware folder at
  configure time (`apply_filter`, line 52 `glob.glob(...)`, used at line 100) and drops only `.ino` files (line
  110). While PlatformIO builds, `SPECTRASYNQ_K1_FIRMWARE/SPECTRASYNQ_K1_FIRMWARE.ino.cpp` exists in that folder
  and is taken as a source. `targets/esp32s31/main/CMakeLists.txt` then compiles it next to its own
  `k1_sketch.ino.cpp`; the scan is not repeated on later builds.
- Receipts: `runs/fe2-esp32s31/build-emu.log` (ninja: the file is "needed by" `__idf_main`, exit 2 in 3.1 s);
  the defective image 8901893b..., whose only sketch unit is the PlatformIO file; 2,003 against 2,002 sources.
- Smallest change that would close it (NOT made): at line 110 also drop any file whose name ends in `.ino.cpp`.
- Until then: one builder at a time; `s31_image_check.sh <env>` before trusting any S31 image.

## Finding: PlatformIO empties its build folder when platformio.ini changes

FACT: after `platformio.ini` is edited, the next PlatformIO build deletes every env's output under
`.pio/build`. Seen twice: my first build after adding the two envs (13:21Z) removed `k1_fe_emu`, `k1_fe` and the
`k1_hardware` output that was there before this lane started; a later edit by the orchestrator removed both of my
S3 emulator images (by 13:49Z only `k1_hardware` was left). Consequences: the S3 images of the matrix exist now
only as hashes in the result files and as ELF copies in the case folders; `.pio/build/k1_fe_bench_b489`, the
by-product I reported, is gone too; any S3 re-run needs a rebuild.

## Images, and the tree they were built from

| Image (firmware.bin sha256) | Env, chip | Built | `git rev-parse HEAD` at build | Tree at build |
|---|---|---|---|---|
| e629bd9c... | `k1_fe_emu`, S3 | 13:04Z | ef377f2d | clean for firmware paths (`dirty_inputs` empty hash) |
| 35c0fb6b... | `k1_fe_emu`, S31 | 13:10Z | ef377f2d | clean (same) |
| 45c8cfc9... | `k1_fe_bench_b489_emu`, S3 | 13:27Z | ef377f2d | the five Lane A files modified, nothing else in firmware paths (`dirty_inputs c0425852514e`) |
| 05747610... | `k1_s31_zero_bench_emu`, S31 | 13:18Z | ef377f2d | same five files modified (same hash) |

The five files as built are byte-identical to commit 0bd3a282 (`results/released-files.sha256`). The extra
cases ran on 35c0fb6b... and 05747610... while HEAD was already b4aa4ae1; they were not rebuilt.

## The bench difference, ranked

1. (only item) e-music-gap, bench profile: 3 of 2,000 frames, one pixel each, one 8-bit step, secondary edge.
   Size at its source: `waveform_peak_scaled` differs by at most 1.65e-05, `audio_vu_level` by 1 part in 65,536.
   INFERENCE (upgraded from hypothesis): it arises inside the `K1_AP_SUBSONIC_HPF_V1` block. Reasons: on the
   audio side that flag is the only code difference between the two profiles (the other bench-only audio flag,
   `K1_TEMPO_CONSUMER_BANDS_V1`, is used only in two render effects); the high-passed wave feeds exactly the two
   values that differ (peak, `i2s_audio.h` 1051-1057; RMS, 1925); and the product-profile images fed the same
   PCM agree at every hop. NOT determined: which operation, and whether the two compilers, the two CPUs or the
   emulator's float model differ. The same audio-side difference exists in d-music without reaching a pixel.

## Method limits

- The hold is shown with inputs built for this lane (f, g) and with one input built to the orchestrator's
  silicon numbers (h). The h and b2 cases have run on the S31 images only.
- The bench difference could in principle come from esp-emu's floating-point model of one of the two CPUs, not
  from the compilers or the silicon. All audio checksums matching on the product profile argues against a
  general modelling error; it does not exclude an operation used only by the high-pass.
- One run per chip per profile for the matrix; 20 repeats only for the differing case. An S3 repeat from a second
  build matched on 6 of 6 cases. I do not claim the replay is deterministic beyond those bounds.
- The scroll measure is my own instrument (`freeze_analysis.py`). In frames where the firmware cannot scroll it
  still reports a step in about 2% of bench frames (14 of 775, 18 of 859) and 0-0.2% of product frames; elsewhere
  22%. Bench no-scroll run lengths are therefore lower bounds. All 17 pictures in `strips/` were opened and
  looked at (two at full size, fifteen on contact sheets at about 0.7 scale) and agree with the numbers.
- run.py's product-build check reads FAIL on both bench runs, for structural reasons (the real bench env carries
  the render trace; the S31 bench run names `k1_fe` as its product env so the orchestrator's flash image folder is
  never rebuilt). Case acceptance does not depend on it.
- The bench emulator images print `git=ef377f2d tag=-` although they include the then-uncommitted Lane A files
  (`dirty_inputs c0425852514e`); that content is byte-identical to commit 0bd3a282.
- Receipts: `PREDICTION.md` was created at 12:47:10Z and the first emulator run folder at 12:50:58Z (file birth
  times). Each of the four matrix runs recorded a scenario hash equal to the scenario file in this folder.
- The maintained music source was missing from `~/Downloads`; the byte-identical file (sha256 a62e1f09...,
  checked by run.py) was found in the local media library and named in `lane_a_music_inventory.json`.

## The two-edge tap on the single-wire path (`K1_RTRACE_DUAL_WS2812_V1`)

Captures `leds_out` and `leds_out_secondary`, the final 8-bit bytes handed to FastLED: after brightness, gamma,
quantisation, temporal dithering, base coat and reverse; before FastLED's own show-time brightness and power
limit. Each level is stored as 257 x level in the existing 16-bit slot (`bpp=16 edges=2`); checked over all 16
bench captures: 26,906,880 values, every one an exact multiple of 257. Cost per frame: 1,920 byte stores, armed or not, plus the
existing 1,920-byte copy when armed; no time was measured. This lane never ran it on hardware and never compiled
the board combination (tap on, `K1_EMU_SKIP_EMIT` off). The orchestrator did both (FACT reported by the
orchestrator, real S31-Zero, image b4aa4ae1 with the tap, emission on): dump header `frames=1981 every=4 px=160
fmt=rgb16hex bpp=16 edges=2`, CRC verified, every value a multiple of 257; camera against the secondary trace,
lit-width correlation 0.86. Builds without the flag see source text identical to
before (`unifdef` compare, and the real S3 bench env built from the edited tree contains none of the tap symbols).

## Re-run

```bash
cd /Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench
R=_scratch/20261117-s31-qualify/laneA/runs
E=docs/forensics/runtime-evidence/20261117-s31-qualify/laneA
export K1_ESP_EMU=/Users/spectrasynq/Workspace_Management/Software/SpectraSynq-ESP-Emulator/tools/esp-emu-pin/bin/esp-emu
# compare the existing runs (what DONE_WHEN names)
python3 tools/esp_emulator/cross_chip_compare.py --base $R/fe2-esp32s3   --other $R/fe3-esp32s31   --output <json>   # exit 0
python3 tools/esp_emulator/cross_chip_compare.py --base $R/bench-esp32s3 --other $R/bench-esp32s31 --output <json>   # exit 1
python3 $E/freeze_analysis.py --run $R/bench-esp32s3 --output <json> --png-dir <dir>
# run again from scratch: ONE build at a time, S31 first, never a PlatformIO build during an S31 configure
bash $E/s31_reconfigure_build.sh k1_s31_zero_bench_emu && bash $E/s31_image_check.sh k1_s31_zero_bench_emu
python3 tools/esp_emulator/run.py --scenario $E/scenario-bench-esp32s31.json --output <fresh>
python3 $E/run_bench_s3.py        --scenario $E/scenario-bench-esp32s3.json  --output <fresh>
python3 tools/esp_emulator/run.py --scenario $E/scenario-fe-esp32s31.json    --output <fresh>
python3 tools/esp_emulator/run.py --scenario $E/scenario-fe-esp32s3.json     --output <fresh>
python3 tools/esp_emulator/stress_repeat.py run --scenario $E/scenario-bench-esp32s3.json --case e-music-gap --runs 20 --parallel 4 --output <fresh>
python3 $E/epoch_control.py --case e-music-gap --epoch-us 2000000 --output <fresh>
```

A from-scratch re-run reproduces these images only from commit 0bd3a282 (or ef377f2d for the product profile);
the branch has moved on since. The compare, analysis, stress and control commands above need no rebuild.
Use Python 3.14 (`/opt/homebrew/bin/python3.14`) as `python3`. Raw captures stay in scratch; their sha256 are in
`results/uart-sha256.txt`.

## Files here

`scenario-{fe,bench}-{esp32s3,esp32s31}.json` (the four scenarios used; cases and audio identical in all four),
`scenario-extra-*.json` (cases b2 and h), `run_cases_nobuild.py` (runs cases on an existing image, hash-checked),
`assets/` (fixed-seed test audio and its measured levels), `make_scenario.py`, `lane_a_music_inventory.json`,
`freeze_analysis.py`, `epoch_control.py`, `run_bench_s3.py`, `s31_reconfigure_build.sh`, `s31_image_check.sh`,
`PREDICTION.md` (written before the first run; addendum 1 before the matrix runs; addendum 2 afterwards, a scorecard), `results/` (cross-chip, held-frame, stress and
control outputs), `strips/` (strip-over-time pictures: all 16 S3 matrix pictures plus the S31 picture of the differing
case; the other S31 matrix pictures are identical to the S3 ones below the title line, 15 of 16; and the six S31
pictures of the extra cases).

## Still to do

1. Done and in this folder: both profiles compared on both chips at ef377f2d / 0bd3a282 content; the one
   difference repeated and localised; the hold reproduced, including at the board's measured level (S31).
2. Remaining: rebuild and re-run both profiles on both chips at the orchestrator's final commit with a clean
   tree, with cases b2 and h included, so every image's stamp is truthful and the extra cases are compared
   across chips. Who: Lane A, after the orchestrator's BUILD-DONE and commit id. One builder at a time.
3. That re-run's `cross_chip_compare.py` exit status and table replace the ones above as the decisive result.

| Date | Author | Change |
|---|---|---|
| 2026-11-17 | agent:claude (Lane A) | Created. |
