---
abstract: "Execution plan (4 Dec 2026, Captain-approved ~22:50 AWST): line-in on the K1-FE-S31-Gx G02 board responds to music as well as it can, judged against the music by the AFE2 plan's own measures. Every microphone front-end stage is assessed for relevance to a clean electrical source before anything is carried over. This is AFE2-S7 (docs/plans/AFE2-PLAN-2026-11-10.md on fe/k1-afe2-s4), re-activated by the Captain's 4 Dec approval after his 12 Nov deferral."
---

# Line-in front end: plan

## Mandate (Captain, 4 Dec 2026, verbatim)
"Okay, you are approved to proceed, however you MUST consider that the AFE for the mic is designed with mic limitations and
operational environment considerations RELATED TO audio from a "lossy" source. You cannot and MUST NOT translate or copy everything
over wholesale without giving them relevant thought as to whether they are applicable or even relevant. That is the whole premise of
what we're doing right now. Yes, we've recognised that the AFE for line-in lacks all the "post processing" the mic lane uses, but you
are responsible to assessing it's relevance"
Earlier the same evening: "I'm not just talking about the waves reaching the middle, I'm talking about OVERALL response to audio".

## What "correct" means (pre-registered; from AFE2 plan section 1, Captain-mandated 10 Nov)
Measured on LED output (render trace, both edges), against the music file, per track:
- M1 section tracking: correlation of 3 s mean brightness with 3 s loudness of the played file.
- M2 contrast: brightness in the loudest quarter / quietest quarter of the passage.
- M3 beat movement: frame-to-frame movement kept (>= 85 % of the reference variant).
- M4 source-level invariance: same M1-M3 and same picture statistics at file gain 0, -10, -20 dB (the line-in analogue of
  room level; Mac volume is never touched, gain is applied to the file).
- M5 silence: true silence dark within the dwell; music at any of the three levels never declared silent.
- M6 (tempo family, the original complaint): Waveform Tempo inner edge build vs return; Tempo Comet reach; reported, not gated.
The Captain's eye on the plate is the final judge; pictures/video at the end.

## Relevance assessment of microphone stages (each to be confirmed or overturned by measurement)
| Stage (mic lane) | Problem it solves | Line-in has it? | Verdict going in |
|---|---|---|---|
| IM69D gain, SENSITIVITY | mic sensitivity vs room SPL | level varies with source volume (26 dB measured 14-75 %) | not the mic's fix; level-free stages make absolute level matter less; audit fixed thresholds instead |
| Loud guard (input trim) | 16-bit mic clipping in loud rooms | canonical cannot clip (-24 dB trim); the ADC can clip if the analogue input is overdriven ([PCMRAW] clip counter) | not relevant to canonical; ADC clip detection is the line analogue (report only) |
| DC offset removal | PDM bias | PCM1808 has a DC high-pass; measured min/max symmetric | not relevant |
| Subsonic HPF on peak (off in this build) | rumble/ripple coupling into a mic | no rumble; sub-bass is music | doubtful; the provisional line HPF is a CANDIDATE, judged by M1-M6 |
| SSL subtraction + follower floor | room noise under the level | line hiss 0.7-3.3 RMS, peak up to 16 (source-dependent) | concept relevant (floor at source hiss), numbers line-specific; provisional floor is a CANDIDATE |
| AFE2 S2 silence (mic thresholds) | quiet room vs music | line has its own test at 13 counts (from a 5 Nov capture) | concept relevant; threshold must come from line hiss measurements |
| AFE2 S1 exposure (section loudness -> brightness) | self-normalised levels hide breakdown vs drop | yes: property of the music | relevant; own meter state, line units; room-rumble HPF reason does not apply, the plate-band reason does |
| AFE2 S4 one spectrum gain + tilt | level-free spectrum without per-band loops | yes: line spectrum currently depends on source volume (broadband AGC capped at 10x) | relevant; K measured on line audio; tilt was derived on clean files through the emulator, so expected to apply; measured |
Existing line-path choices audited the same way: -24 dB fixed trim (chosen to mimic the mic operating range), presence floor 13,
line silence test, broadband AGC cap 10x, and the two provisional changes of 4 Dec (floor 0.30, two-stage 110 Hz HPF).

## Stages
P0 Durable plan, leg index, change-gate preflight (this file). Coordinate board time with the controls session (peer).
P1 Hardware baseline on the G02 board (current image eda4be89 contains both old and provisional paths via RAM switches):
   five AFE2 tracks x gain 0/-10/-20 dB x {old path (line_floor=0, line_hpf=0), provisional (defaults)}; secondary edge
   Waveform Tempo (18) and one spectral mode; primary edge as stored. Score M1-M6. Explain the render-rate drop seen at
   60-75 % volume (144-164 fps vs ~200).
P2 Design from P1 numbers: which stages line-in needs, with line-measured constants (meter K, floors, silence threshold).
P3 Implement behind default-off flags; tell the peer before touching i2s_audio.h / platformio.ini; build; flash with the
   peer's agreement; run the P1 matrix again; compare; iterate within the STOP rule (two failed attempts -> research/redesign).
P4 Pictures/video for the Captain; registry; hand-back.
STOP: board identity mismatch; the peer needs the board; any change that alters the microphone path.

## Change-gate preflight (k1-firmware-change-gate)
Current truth: branch lane/fe-g02-ws2812-20261204, HEAD b2d50b35 + uncommitted (G02 lane, controls lane, this lane).
Change class: AP / audio (line-in front end); measured AP bug (Captain report + render traces).
Files/seams: audio/k1_audio_ingress.h, audio/i2s_audio.h (line branch only), audio/k1_afe2.h (second state), audio/k1_gdft_core.cpp
 (stage-4 source selection), system/k1_fe_board.* (switches). Never the microphone branch.
Known breakage avoided: mic path byte-identical; USB path unchanged; Waveform Fast/Hybrid gates keep full-band raw peak.
State ownership: line meter state owned by Core 0 AP; read-only on Core 1 via existing how_much path.
Runtime proof: render traces on the G02 board scored by M1-M6; picture for the Captain.
Non-goals: microphone retuning; Wi-Fi; effect redesign; committing other lanes' work.
Stop conditions: as above; calibration commands never auto-fired.

## Doctrine output (sensorybridge-doctrine)
Rules: architecture subordinate to perceptual impact; compile is not runtime proof; dual-channel independence kept.
Local evidence: render traces 4 Dec (legs below); AFE2 plan sections 1, 4, 6; 24 Nov room take.
North-star impact: musical responsiveness on line-in (section dynamics, beat movement, level invariance).
Re-test triggers crossed: AP/level path, spectrum gain. Runtime proof required: as above.

## Leg index (4 Dec, render traces in this folder)
Valid: L18 (old image, line noise only), L18m, M18 (mic, MacBook speakers 0.34), V0_06, V70_06, V70_05, V70_075, I70, I0, C0, C70,
Q70 (dump truncated, partial), Q0, T (idle toggle), MH (mic, MacBook speakers 0.60), F0/F30/F50 (pre-filtered clip), N30/N40/N50,
NOLD, LOW50, MID50, IDLE50, FINAL, P30, P40, W7OLD, W7NEW, T2HOLD, T2DROP, T2W7.
Invalid: H70 (arm refused; re-dumped Q0's buffer, crc 1eefbf58).
Withdrawn conclusions: "fixed" (floor 0.70 image), "matches the microphone", "mic near its floor" (wrong units), "median 0.03"
(silence-dominated), "speaker+mic lose sub-bass" (true for MacBook speakers only).

## Changelog
| Date | Author | Change |
|---|---|---|
| 2026-12-04 | agent:claude (line-in tempo extension) | Created after the Captain's approval. |
