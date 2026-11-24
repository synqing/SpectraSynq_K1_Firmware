---
abstract: "Pre-registered before the run (24 Nov 2026, ~06:25 AWST). Night Drive 1:10-1:51 played to the S31-Zero bench K1; DJI Pocket 3 video + two-edge render trace recorded together; both compared with the S31 simulator's output for the same section. Written before any capture exists."
---

# Night Drive: real K1 against the simulator (pre-registered)

## Setup
- Unit: S31-Zero bench, MAC `1c:29:04:d0:af:fa`, image `f5aae42c` (`k1_s31_zero_bench_trace2`), Captain's locked-in look (modes 18 / 37, palettes 35 / 40, auto colour shift on), microphone calibrated this morning (SSL 65).
- Sound: `s31-truth/inputs/playback/NightDrive_070-111s.wav` (registered master 07ffe74e…, 70-111 s), Bose Mini II at macOS volume 50 (the lane's feed-level condition).
- Camera: DJI Osmo Pocket 3 via `camrec`, crop rows 652-1268, about 29 frames/s.
- Simulator: `s31-truth/sim/night-drive-000-208s` (head `b3bd5fba`, SSL default) and one re-run of the same section with `sweet_spot_min=65` to match the unit.

## What is compared, and what counts as agreement
Link 1, camera against the unit's own trace (is the strip showing what the firmware sent?), per edge:
- C1: brightness over time, camera strip band against trace mean drive, 10 Hz, best single lag within 0.3 s: correlation >= 0.85.

Link 2, unit trace against simulator (does the simulator predict the unit?), per edge, 0.5 s bins, one global lag fitted within +-1.5 s (Bluetooth speaker delay):
- S1: brightness envelope correlation >= 0.70.
- S2: share of lit frames within 15 percentage points.
- S3: mean drive within a factor of 2.
- S4: hue histogram overlap (36 bins, brightness-weighted, intersection) >= 0.60.

## Known differences that are not errors of the simulator
- The unit hears the room through its microphone (speaker colour, room echo, background noise); the simulator is fed the master at one gain. Frame-for-frame identity is not expected.
- The unit's calibration also subtracts a measured noise profile; the simulator has none.
- Temporal dithering differs frame to frame; bins average it out.
- The trace is before the power limiter; the camera sees after it.

## Prediction
- C1 holds on both edges (17 Nov: 0.92 on the same unit).
- S1-S4 hold on the upper edge (mode 18). On the lower edge (mode 37) S1 may fail: its palette step is latched per musical event, so small input differences can change which step it lands on.

## Amended before any capture (24 Nov 2026, ~06:35 AWST, after review)
1. **Level gate first.** Unit level over the window = RMS of its `[AP] raw_i16_rms` readings (the lane's `make_feed_level.py` measure); simulator level = RMS of `level.npz` block RMS over 70-111 s. If they differ by more than 3 dB, the section is re-simulated at the unit's measured level and S1-S4 are scored on that run (default-gain run reported beside it). macOS output volume set to 50 and read back at start and end.
2. **Simulator threshold.** The simulator starts at SSL 120 (no calibration file in the emulator; `system.h:539`, `constants.h` fallback 120). The matched re-run adds `sweet_spot_min=65`. 70-111 s spans simulator chunks c04-c07.
3. **C1 is lit width, not brightness** (the 17 Nov 0.92 was lit width against a per-column dark level). Brightness correlation and clipped-pixel share are reported as secondary. Camera bands are found in this recording by temporal variance of row brightness; each band is assigned to the trace edge it correlates with best. If neither band tracks either edge, the camera is not on this unit: stop. A partly visible edge is scored on its visible columns only, stated.
4. **Trace dump order** copied from the 23 Nov truth plans (`:ap_stream=off` before `:rtrace_dump=1`, on after). A trace CRC pass is required; no `:prsm_exit`.
5. Unit frame rate over the window is reported beside the simulator's 133.3 frames/s.

## Result (24 Nov 2026, ~07:10 AWST) — numbers in `validation-result.json`, picture `camera-trace-sim.png`
- First attempt (`unit-camera-only/`): Cursor held the serial port, camera only; colours did not match the simulator (`real-vs-sim.png`).
- Controlled run (`unit-noshift/`, colour shift off on unit and simulator, simulator SSL 65): trace 1,950 frames, CRC OK, unit 200 frames/s.
- Level gate: unit heard 9.7 counts RMS, simulator was fed 22.8: **-7.4 dB, fails the 3 dB gate.**
- C1 camera vs trace: same colour families and centre-out shapes by eye; lit-width correlation top/upper 0.53, bottom/lower 0.63 (**below the pre-registered 0.85**; the diffuser panel blends both strips). Each band tracks its own edge (cross-edge 0.11-0.18).
- S1-S4 unit vs simulator: **fail** on both edges. Brightness correlation -0.22 / 0.24; hue overlap 0.19 / 0.00; mean drive 1.5 vs 3.8 (upper), 3.0 vs 2.1 (lower). Lit share equal (100 %).
- Not proven: why. Colour shift is ruled out (off on both). Remaining candidates: the input (room + speaker + 7 dB level vs the clean master; palette colour follows the chromagram), the unit's measured noise profile, frame rate 200 vs 133 frames/s.
