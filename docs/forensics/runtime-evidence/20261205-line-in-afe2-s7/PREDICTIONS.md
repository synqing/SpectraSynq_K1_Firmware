---
abstract: "Pre-registered before any capture (4 Dec 2026). Why the tempo family stops reaching full extension on line-in on the K1-FE-S31-Gx REV G02 board. Two candidate mechanisms, the runs that separate them, and what each predicts."
---

# Line-in tempo extension: predictions (written before the runs)

## Board and image
G02 carrier, S31-Zero MAC 1c:29:04:d0:af:fa, /dev/cu.usbmodem1101, image `k1_fe_s31_ws2812`
(b2d50b35 + uncommitted, epoch 1796329771). No flash for these runs. Secondary mode 18
(Waveform Tempo) is the instrument: its newest dot sits at 80 + peak_scaled x 80 in the upper
half, so the dot radius in the render trace reads the published peak envelope directly.

## Facts already measured (r01, r02)
- Line-in after the fixed -24 dB trim: whole-session canonical peak 108-168 counts, RMS
  11.5-22.5 counts; idle noise RMS 2.8-3.0 counts. Line presence floor = 13 counts RMS
  (k1_audio_input_state.h, derived at trim 2048). Raw 24-bit peaks about -21 dBFS.
- In September (Main RPL) the trim was chosen when raw line RMS was 0.58-2.04 M counts;
  here it is 47-93 k counts, 16-26 dB lower. Microphone music max_raw then: median ~1,121.
- Code: the line hop uses its own peak envelope (k1_audio_ingress.h): no floor subtraction,
  ratio clamped at 1.0, no AFE2. The mic tail subtracts SSL and does not clamp.

## Mechanisms
- A (shape): the line envelope has no absolute reference, so peak_scaled stays high and flat.
  Level-independent.
- B (level): the trim leaves the programme at the presence floor, so line silence and the
  tempo tracker's novelty-contrast silence latch during quiet passages; lock is lost in the
  build-up and is not back for the drop.

## Clip
`clip/drop_990_1035.wav` (sha256 cdb577fc...), Tomorrowland 2027 mix 990-1035 s: bass-less
build-up 1-27 s (RMS 0.18, peaks 0.70-0.82), drop from 27.5 s (RMS 0.29, bass x10, peaks
0.76-0.86). Peaks are brick-walled: build and drop peaks differ by under 10 %.

## Runs
- L18: jack in (line), secondary 18, clip via Multi-Output, render trace 45 s every 5th frame.
- M18: `:audio_src=mic`, same clip and level, same trace. Mic runs at cal_valid=0 (default
  SSL 120); labelled, no calibration is run. `:audio_src=auto` restored after.
- Bracket each with `:fe_status` (per-clip line level).

## Predictions
1. L18 clip window canonical RMS will be 10-25 counts (at or just above the 13-count floor).
2. If B holds: on L18 the mode-18 dot shows dark-gate frames (no new dot) in the build-up
   above 10 % of frames, and the drop does not show more full-extension frames (dot radius
   >= 0.95 x 80) than the build-up does by more than 2x.
3. If A holds (and B does not): L18 dark-gate frames under 5 %, but the dot radius median
   stays >= 0.6 in both build-up and drop (no low resting position, so no tension/release).
4. M18 (mic): drop shows at least 2x the share of full-extension frames of the build-up, and
   the build-up median radius is lower than L18's.
5. If M18 also shows no build/drop contrast, the cause is not the line path; then the
   difference is in the image or settings, not the source.

## What the runs showed (before the change), and a metric change made after seeing data
- The first L18 leg had no music on line-in (the Mac's default output does not feed the jack;
  the jack is "External Headphones", at 0.1375). With noise only, the mode-18 dot sat at median
  0.80. L18m (clip to External Headphones at 0.60, raw peaks ~600k): dot median 0.86 build /
  0.90 drop, p10 0.74 / 0.81, no dark frames. M18 (mic, speakers 0.34): 0.59 / 0.64, p10
  0.26 / 0.43. Mechanism A holds; B is not supported for mode 18 (0 % dark frames on line).
- Prediction 4 missed its own 2x test (full-extension share 4.7 % -> 8.5 %, 1.8x), and line
  had MORE >= 0.95 frames than mic. Reading the Captain's words against mode 18's geometry
  (dot at radius r, trail scrolls outward), "full extension towards the middle" is the
  INNER edge of the lit picture, so the metric was changed after seeing data to inner reach
  (innermost pixel above 15 % of the frame maximum): mic 0.49 / 0.46 (0.39 in the drop's
  first second), line 0.80 / 0.84.

## After the change (written before flashing it)
Change: line hops subtract max(k x 2 s follower of the line hop peak, 13 counts) before the
existing follower, follower floored at 13, no ratio clamp; k RAM-switchable with
`:line_floor=<pct>`, 0 = the old path, default 70. Holdout clip `clip/hold_1416.wav` (same mix,
1388.5-1433.5 s, drop at 27.5 s), never used for tuning; host model at k = 0.70 predicts dot
median 0.56 / 0.70, p10 0.21 / 0.44.
1. k = 0 at volume 0.60 reproduces the old picture: dot median >= 0.80 and inner reach >= 0.75
   in both windows.
2. k = 0.70 at volume 0.60: dot median 0.45-0.70 build, 0.55-0.80 drop; inner reach median
   <= 0.60 in both windows; dark frames < 5 %.
3. k = 0.70 at volumes 0.50 and 0.75: inner reach medians within 0.10 of the 0.60 run.
4. Idle (no music), k = 0.70: no dot painted from noise (dark or dot radius < 0.1) in >= 90 %
   of frames; k = 0 on idle reproduces the 0.80 noise picture.
5. Mode 27 (Tempo Comet Anticipate), k = 0 vs 0.70: reported, not gated (peak_scaled feeds
   the onset detector, so comet launches may change).

## Final image (written before its run, 4 Dec ~09:35)
Image: filter on the level envelope only (max_waveform_val_raw full-band), floor 0.40, noise floor
off, all at boot defaults (no :line_* command sent). Clip drop_990_1035.wav (not used to pick 0.40),
External Headphones 0.60, secondary 18. Before = L18m (old image, same clip, same volume): inner
edge build 0.80 / drop 0.84.
Prediction: inner edge build-up <= 0.70 and drop <= build-up + 0.05; no dark frames above 2 %.

## Two-stage filter image, floor 0.30 (written before its runs, 4 Dec ~10:05)
Boot defaults, Captain's current headphone volume (0.625), secondary 18.
hold_1416: inner edge before-drop minus after-drop >= +0.10 (mic +0.27, one-stage image +0.02), build-up >= 0.62.
drop_990 (not used for tuning): build-up <= 0.72, drop below build-up, after-drop below before-drop.

## AFE2-S7 session 2 (5 Dec 2026, ~01:00 AWST), written before any spectral-mode run
Desk model `model_gdft_quant.py` (+ rectangular-window rerun, the FE build's lane-4 Goertzel: input `sample >> 6`,
no window). Board-measured line levels (P1 [PCMCAN], trim 1/16): Loreen 0 dB 82 counts RMS, -10 dB 16, -20 dB 6.3
(the Mac-to-jack chain gives -14 / -22 dB, not -10 / -20). Per-bin log-magnitude correlation with the exact spectrum,
median over 18 bins, Loreen / Ride It: today 0.84 / 0.81, 0.45 / 0.40, 0.45 / 0.39 at 0 / -10 / -20 dB; analyser fed
at unity trim (x16) 0.995 / 0.99, 0.94 / 0.92, 0.83 / 0.78. Control, microphone working level (raw x 8, 100 and 400
counts RMS): 0.87 / 0.84 and 0.98 / 0.98. Reading: at 0 dB line-in reaches the analyser about as well as the microphone;
10-20 dB quieter it does not (error energy above signal energy). Cause: trim 2048 was chosen on 9 Sep against a source
5-15 dB hotter (P5_SOURCE_COMPARE: 2.3-8 k counts RMS at unity), and the Goertzel drops 6 bits.
Prediction for the board (spectral leg, secondary mode 14 Spectrum River, Loreen and Ride It, 0/-10/-20 dB):
1. Today (line_fullres 0): M1 r and M2 contrast at -10 and -20 dB fall well below their 0 dB values (r drop >= 0.2 on
   at least one track), and the picture at -20 dB stays lit at a similar level through breakdown and drop.
2. line_fullres 1 (analyser fed at unity, everything else unchanged): -10 dB within 0.1 of its 0 dB M1 r on both tracks;
   0 dB unchanged within run-to-run spread (the broadband AGC normalises the 24 dB step).
If (1) does not show on the board, the model's measure does not reach the LEDs and the trim finding is withdrawn.
Result (5 Dec ~02:00): the PROV-vs-FR spectral leg was stopped after one run (too slow, Captain); the comparison that ran
is PROV vs FINAL (meter + fullres together), Ride It, mode 14: r -0.59 -> +0.89 at 0 dB, -0.54 -> +0.87 at -20 dB.
Prediction 1 as written (today's path falls at -10/-20 relative to 0 dB) is NOT shown: the old path is already negative at
0 dB on this mode. Full resolution alone was not isolated on the board; its effect is measured only together with the meter.
K measured 101-131 across 0/-10/-20 dB (level-invariant), consistent with the analyser seeing the music at every level.
