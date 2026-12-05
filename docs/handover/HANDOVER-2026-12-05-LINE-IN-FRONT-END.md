---
abstract: "Handover, 5 Dec 2026 ~00:30 AWST. Line-in on the K1-FE-S31-Gx REV G02 board responds worse to music than the microphone (Captain). Root causes found in code and render traces; a provisional level-envelope change is on the board (NOT validated against any reference for correct). The Captain approved a full line-in front-end re-evaluation (AFE2 stage 7) with a hard rule: every microphone front-end stage is judged for relevance to a clean electrical source, never copied over wholesale. A 30-run hardware baseline matrix was running when this was written."
---

# Line-in front end (AFE2-S7): handover

**Committed evidence (6 Dec 2026):** `docs/forensics/runtime-evidence/20261205-line-in-afe2-s7/` (README with run inventory, scored results, pictures, plan, predictions, tools). Paths below under `_scratch/20261204-line-in-tempo-extension/` hold the raw serial logs (gitignored, ~600 MB) and are named there as run sets.

## 1. Objective and the Captain's words (verbatim, in order)
1. Original report (4 Dec ~07:40): "ever since we've implemented the K1-FE-S31-Gx hardware, I noted that when the board is being fed audio via the line in, certain effects like the tempo family of effects have gotten "less responsive" and rarely to never ever reaches "full extension" from the edges to the middle, before when there was a build up and drop, the effect would visually store the energy and completely release the tension of the compressed waves at the edges and fully extend towards the middle, corolating with a tension release of the music, but now that appears to be completely gone. It must have something to do with the fact that the line-in audio is apparently louder than the mems feed"
2. "When you say "behaves like the microphone". Have you established if the microphone behaves and responds "correctly""
3. "Look, im not just talking about the waves reaching the middle, I'm talking about OVERALL response to audio"
4. Approval (4 Dec ~22:50): "Okay, you are approved to proceed, however you MUST consider that the AFE for the mic is designed with mic limitations and operational environment considerations RELATED TO audio from a "lossy" source. You cannot and MUST NOT translate or copy everything over wholesale without giving them relevant thought as to whether they are applicable or even relevant. That is the whole premise of what we're doing right now. Yes, we've recognised that the AFE for line-in lacks all the "post processing" the mic lane uses, but you are responsible to assessing it's relevance"
5. Standing: any outstanding item means the task is not finished; plain English; no status-only replies; pictures for visual claims.

Goal: line-in responds to music as well as it can (overall response, all effects), judged against the MUSIC, not against the microphone.

## 2. Hardware and coordination (read before touching anything)
- Board: Waveshare ESP32-S31-Zero on the K1-FE-S31-Gx REV G02 carrier, MAC `1c:29:04:d0:af:fa`, port was `/dev/cu.usbmodem1101` (names drift; MAC is truth). A second Espressif device `f0:f5:bd:75:a7:f8` (spare K1) must never be touched.
- Flash ONLY with `docs/forensics/runtime-evidence/20261204-fe-g02-ws2812/tools/flash_fe_g02.sh k1_fe_s31_ws2812 <log>` (MAC check, refuses NVS overlap). Build: `bash targets/esp32s31/build.sh k1_fe_s31_ws2812`. `:build` epoch never changes (fixed at configure time): identify images by sha256 and by `:fe_status` fields.
- Serial: use the MAC-pinned logger `docs/forensics/runtime-evidence/20261204-fe-g02-ws2812/tools/longrun.py` (refuses save/cal commands). Typed commands need ':'. A bare `:secondary_mode` with no value SETS mode 3 (it is not a query).
- **Another Claude session (name `spectrasynq-k1-firmware-s31-bench-ae`, address `uds:/tmp/cc-socks/237.sock`, physical-controls lane) shares this tree and board.** It flashed its controls image (built on top of this lane's line-in change, defaults kept). It released the board to this lane for measurement runs at ~23:55 and asked: tell it when done, and before any front-end flash. Its edits: system/k1_fe_controls*.{h,cpp}, call lines in k1_fe_board.cpp, overlay in visual/led_utilities.h, rows in serial_typed_cmd_table.def, k1_serial_safety.py (it refreshed the def blob sha and classified p/params/params_reset). It will not edit k1_fe_board.h or audio/k1_audio_ingress.h. The Captain may press the board's buttons (top-edge mode, palette, brightness, mic sensitivity); check `:fe_ctrl=status` at the start of each run (the runner logs it).
- Line-in source: the Mac's **External Headphones** output (ffmpeg `-f audiotoolbox -audio_device_index 2`). The default "Multi-Output Device" and afplay do NOT reach the jack. Do NOT change the Mac's volume (AFE2 plan rule); vary level with file gain. Captain's External Headphones volume when last read: 0.625 (speakers 0.2513). Line level at 0.625 with a mastered 0 dB file: canonical RMS ~54-72, peak ~200-300 counts; at 14 % volume music peaks ~12 counts = Mac DAC hiss.
- Git: tree on `lane/fe-g02-ws2812-20261204`, HEAD `b2d50b35` plus UNCOMMITTED work of three lanes (G02 WS2812 lane, controls lane, this lane). Nothing of this lane is committed. Never stash or commit others' work. This lane's hunks relative to the pre-edit state: `_scratch/20261204-line-in-tempo-extension/line-floor.patch` (+ later comment-only edits in k1_audio_ingress.h / k1_fe_board.h).

## 3. Root causes found (evidence-backed)
Line-in hops take an early return in `audio/i2s_audio.h` (`#if K1_PCM1808_LINE_SWITCH` branch: `k1_pcm1808_take_canonical_samples` -> `k1_audio_commit_canonical_frame`) and skip the whole microphone front end:
- AFE2 stage 1 (section loudness -> output brightness), stage 4 (one spectrum gain + fixed tilt); line falls back to the old broadband AGC (gain cap 10x) and brightness factor 1.0 (`k1_afe2_metered=false`). This is AFE2-S7, planned and deferred by the Captain on 12 Nov ("let's leave the Aux jack out of this development phase"); now re-activated by his 4 Dec approval. Plan: `git show fe/k1-afe2-s4:docs/plans/AFE2-PLAN-2026-11-10.md` (sections 1, 4 S7, 6); handover `docs/handover/K1-FE-SHOW/HANDOVER-K1-FE-SHOW-2026-11-12-S6.md` (S7: "a second meter state k1_afe2_line fed from pcm_hop ... its K and floors differ from the microphone's: measure them on line audio, never scale by inference").
- Level envelope for line (`k1_usb_update_waveform_peak_envelope` in `audio/k1_audio_ingress.h`) had no floor and clamped at 1.0: waveform-family level stayed 0.74-1.0 (0.80 even on idle hiss), so Waveform Tempo was pinned at the strip ends and at a drop got darker and more squashed (old line: light 0.83x across the drop; inner edge 0.78 -> 0.85).
- Fixed -24 dB canonical trim (`K1_PCM1808_CANON_TRIM_Q15=2048`, chosen 9 Sep to mimic the mic's operating range) makes every fixed threshold (presence floor 13 counts, line silence, VU floor, AGC cap) depend on the source volume.
- Same-clip render traces: Bloom on the mic was nearly dark while line lit 55-124 px: the two inputs reach effects at very different levels through different processing.

## 4. What is on the board now (provisional, NOT validated)
Image chain on 4 Dec (all `k1_fe_s31_ws2812`): `ca9b27a9` (G02 lane, original; restore copy in `_scratch/20261204-line-in-tempo-extension/restore/`) -> this lane `8e274ec0`, `c6b2c74b`, `e433fd50`, `13e1f441`, `d381b098` (last of this lane, 4 Dec ~22:08) -> controls lane `eda4be89` and later rebuilds (current; contain this lane's change).
This lane's code (line hops only; mic and USB paths unchanged):
- `audio/k1_audio_ingress.h`: line hop peak for the level envelope measured on a two-stage one-pole high-pass at the lowest GDFT bin (fc = 55 Hz x 2^(NOTE_OFFSET/12) = 110 Hz; own state; `max_waveform_val_raw` stays full-band); drive = peak - k x (2 s follower of that peak) [+ optional absolute floor at K1_LINE_PRESENCE_FLOOR]; no ratio clamp when the floor is on.
- `system/k1_fe_board.{h,cpp}`: RAM switches `:line_floor=<0..95>` (default 30), `:line_hpf=0|1` (default 1), `:line_abs_floor=0|1` (default 0); shown in `:fe_status` as `line_floor=0.30 line_hpf=1 line_abs_floor=0`. `:line_floor=0` + `:line_hpf=0` reproduces the old path exactly (trace NOLD = V0_06).
- `serial/serial_typed_cmd_table.def` + `scripts/regression-harness/k1_serial_safety.py`: the three commands.
Why it is NOT validated: it was tuned against a microphone take through the MacBook's own speakers (which lose sub-bass); the Captain's 24 Nov room take (Bose) did not lose sub-bass, and that real-room mic take never reached the middle either (Waveform Tempo inner edge median 0.64, 0 % of frames <= 0.15). The registry row and the source comments say PROVISIONAL.
Measured with it (render traces, Waveform Tempo secondary edge, 60 % volume): inner edge build/drop 0.80/0.86 -> 0.66/0.53 (clip 1416 s) and 0.80/0.84 -> 0.68/0.51 (clip 990 s); light across the drop up (1.15-1.41x) like every mic run; Waveform Fast stays lit and moving. At 14 % volume (floor 0.50 run) the picture moved instead of going dark, but it is mostly hiss there.

## 5. Withdrawn claims (do not repeat)
"Fixed" (floor 0.70 image: build/drop order reversed, dark at 14 %); "matches the microphone"; "mic worked near its floor" (wrong units: 24 Nov mic max_raw median 374 vs SSL 65 in music); "median 0.03" (silence-dominated); "speaker and mic lose sub-bass" (true only for MacBook speakers); "Waveform Fast gating untouched" (its gate also reads peak_scaled; measured fine, not untouched); "none of the 8 failing tests reads my files" (serial-safety does).

## 6. Relevance assessment of mic stages (going-in verdicts; each to be confirmed by measurement)
| Mic stage | Problem it solves | Line-in? | Verdict |
|---|---|---|---|
| IM69D gain / SENSITIVITY | mic sensitivity vs room SPL | line level varies with source volume (26 dB across 14-75 %) | not the mic's fix; audit fixed thresholds; SENSITIVITY never applies to line |
| Loud guard | mic 16-bit clipping | canonical cannot clip at -24 dB trim; the ADC can if overdriven ([PCMRAW] clip counter) | not relevant to canonical; ADC clip = report only |
| DC removal | PDM bias | PCM1808 high-passes DC (measured symmetric) | not relevant |
| Subsonic HPF on peak (off in this build) | rumble/ripple into a mic | no rumble; sub-bass is music | doubtful; provisional line HPF is a CANDIDATE |
| SSL + follower floor | room noise under the level | line hiss 0.7-3.3 RMS, peaks to 16, source-dependent | concept relevant, numbers line-specific; provisional floor is a CANDIDATE |
| AFE2 S2 silence | quiet room vs music | line test at 13 counts (from 5 Nov) sits at music level at low volume | concept relevant; threshold from line hiss |
| AFE2 S1 exposure | self-normalised levels hide breakdown vs drop | yes: property of the music | relevant; own meter state, line units |
| AFE2 S4 spectrum gain + tilt | level-free spectrum | yes: line spectrum depends on source volume today | relevant; K measured on line; tilt was derived on CLEAN files through the emulator (AFE2 plan S4 rows), so expected to apply; measure |
Also audit: -24 dB trim (resolution at low source volume: at -20 dB file gain music is ~5-7 counts RMS; unity trim cannot clip canonical because 24-bit full scale maps to 32767), presence floor, line silence, broadband AGC cap, and this lane's two candidates.

## 7. Measures of "correct" (pre-registered; AFE2 plan section 1, Captain-mandated 10 Nov)
On LED output (render trace, both edges) against the played file, per track: M1 section tracking (r of 3 s light vs 3 s loudness above 110 Hz), slope (dB light per dB sound), M2 contrast (loudest third / quietest third), M3 movement in the loudest third (>= 85 % kept), M4 invariance across file gain 0/-10/-20 dB, M5 silence (dark in silence, never silent during music), M6 tempo family (Waveform Tempo inner edge breakdown 45-58 s vs return 61-75 s; Tempo Comet reach). The Captain's eye on the plate is the final judge (pictures/video at the end).

## 8. Running when this was written: P1 hardware baseline
`_scratch/20261204-line-in-tempo-extension/run_set.py p1 OLD=... PROV=...` (nohup, PID was 65195): five AFE2 tracks (loreen, stay, rideit, secret, mammoth; 84 s passages ending 24 s after the breakdown returns at 60 s; files `set/<track>_g{0,10,20}.wav`, manifest `set/manifest.json`) x gain 0/-10/-20 dB x {OLD = line_floor 0 + hpf 0, PROV = defaults}; secondary edge Waveform Tempo (18); primary edge as the Captain set it (was Waveform, mode 8). 30 runs x ~3 min. Each run folder `p1/<track>_g<g>_<variant>` (a `_retry` folder if the first failed); valid only with ARMED and RTRACE-END (runner prints `valid=`). Score: `/opt/homebrew/opt/python@3.13/bin/python3.13 score_set.py p1 --json p1.json`. First four runs (loreen): OLD 0 dB m18 r +0.56 contrast 1.38, PROV r +0.44 contrast 1.30 movement +59 %; at -10 dB OLD r +0.32, PROV r -0.42 (light anti-correlated with loudness): not yet interpreted. Render rate ~158-167 fps with music on line vs ~200 on mic/idle (unexplained, listed in the plan).
When it finishes: tell the controls session the board is free (SendMessage to `uds:/tmp/cc-socks/237.sock`).

## 9. Remaining work, in order (plan with STOP rules: `_scratch/20261204-line-in-tempo-extension/PLAN-line-in-front-end.md`)
P1 finish and score the baseline; explain the render-rate drop.
P2 design from the numbers: line meter state (k1_afe2_line) fed from pcm_hop for S1 exposure and S4 spectrum gain, with K, anchor minimum and silence floors MEASURED on line audio (add a 1 Hz line telemetry line under AP_STREAM, like the mic's [AP] afe fields, because [AP] does not print on line hops); decide trim, presence floor, envelope candidates by M1-M6; every stage justified for a clean source.
P3 implement behind default-off flags; tell the controls session before editing audio/i2s_audio.h or platformio.ini and before flashing; build, flash, re-run the matrix; two failed attempts -> research/redesign.
P4 pictures/video for the Captain, registry (`docs/hardware/device-build-registry.md`, deployed-state + changelog), plain-English hand-back with ship path (commit needs the other lanes' work separated or committed first).

## 10. Evidence and tools (all in `_scratch/20261204-line-in-tempo-extension/`, EXPIRE)
PREDICTIONS.md (pre-registered predictions and results); legs listed in the plan's leg index (H70 invalid; Q70 partial); scorers score_m18.py, inner_reach.py, land.py, score_m7.py, score_comet.py, score_set.py; runners run_leg.py, run_set.py, verify_*.sh; host models model_line_env.py, model2.py, model3.py; picture line_in_before_after.png (plot_inner.py; matplotlib via /opt/homebrew/bin/python3.14 with the plistlib stub); 24 Nov room take `docs/forensics/runtime-evidence/20261124-s31-bundle/nightdrive-validation/unit-mic2/` (mic-raw.wav, trace, mic-analysis.json).
Host tests: full suite 2,137 passed / 8 failed before the controls lane's fixes (failures from other lanes' uncommitted edits); serial-safety now passes per the controls session.

## 11. Session 2 outcome (5 Dec 2026, ~00:30-02:30 AWST)
- P1 baseline complete: 30/30 valid (`p1/`, `p1.json`). Old line path: Waveform Tempo light anti-correlated with section loudness
  (r median -0.52/-0.66/-0.29 at 0/-10/-20 dB); provisional floor: more movement, r ~0. Render-rate drop = lit-pixel cost (r -0.90).
- Found: the Goertzel drops 6 bits; the 1/16 canonical trim (9 Sep, set against a 5-15 dB hotter source) starves it at quiet sources
  (desk model `model_gdft_quant.py`); line idle noise is a sub-110 Hz offset (46 counts rms at unity) with 0.5 counts above 110 Hz.
- Built AFE2-S7 (line-in hops only, mic path unchanged): line meter state `k1_afe2_line` on the unity-trim hop (S1 brightness,
  S4 spectrum gain K 120, S2 silence 2/3 counts, anchor min 4), analyser on the unity hop, level-envelope noise bound 0.5
  (canonical, above 110 Hz) with the peak from the unity hop. `:line_cfg` (RAM) switches each back off. Constants measured in one
  5-min session (`s7/cal1`).
- Result on the board (`s7/fin`, 3 tracks x 3 levels; `s7/spec`; `s7/boot`): see the registry row. Pictures `s7/pictures/`.
- Open: top-edge Waveform (mode 8) mixed at -10/-20 dB (its brightness is the self-normalising chroma, shared with the mic; not
  changed here); Spectrum River colour differs between 0 and -20 dB (magenta vs yellow) [observed in the picture, not analysed];
  the Captain's eye on the plate; commit (needs the other lanes' work separated first).

## 12. Session 2, second half (5 Dec 2026, ~03:00-08:10 AWST)
- Analyser precision on line-in: samples shifted left 4 before the Goertzel's >> 6 (`k1_gdft_input_shl`, line only), K 120 -> 7.5;
  Waveform Fast/Hybrid presence gate on line-in uses the line noise bound. Quiet-source light kept at -20 dB: Tempo Comet 26 -> 80 %,
  Waveform Fast -> 98 %, Hybrid -> 65 %; Pulse Prism full-run invariant (22.0 / 22.6).
- Drop release (the Captain's original complaint): the self-normalising envelope reached the middle when the music got quieter and
  sat at the edges when loud (picture `s7/pictures/waveform_tempo_drop_inverted.png`). Envelope x how_much (level 1) was worse.
  Captain's pick ("Flip it, all waveform modes"): level 2 tension, published level = 1 - 0.9 x how_much x envelope, 0 while quiet;
  default on the G02 image. Loreen 0 / -20 dB: r +0.84 / +0.79, breakdown held at the edges, return released toward the middle
  (`s7/pictures/waveform_tempo_drop_release_after.png`). Waveform Tempo's effect file stays frozen (lever2 test); the change is in
  the line front end, so it applies to every waveform-family mode on line-in.
- Idle: full precision exposed the jack's idle noise (top edge lit); fixed by zeroing the line spectrum gain while the line meter is
  quiet, and clearing the analyser history at the mic-to-line switch. Fresh-boot idle dark on both edges.
- Spectrum River colour difference between levels: palette travel (auto colour shift), confirmed with it off.
- Resident: 03ed8622 (registry). Open: commit (my hunks sit in files shared with the G02 and controls lanes' uncommitted work;
  an isolated commit cannot be built or tested until those lanes commit); the Captain's eye on the plate.

## Changelog
| Date | Author | Change |
|---|---|---|
| 2026-12-05 | agent:claude (line-in tempo extension) | Created at the Captain's request before a context reset. |
| 2026-12-05 | agent:claude (line-in front end, session 2) | Section 11: session 2 outcome. |
| 2026-12-05 | agent:claude (line-in front end, session 2) | Section 12: analyser precision, drop-release tension mapping (Captain's pick), idle fixes, colour check. |
| 2026-12-06 | agent:claude (line-in front end, session 2) | Pointer to the committed evidence folder; lane committed. |
