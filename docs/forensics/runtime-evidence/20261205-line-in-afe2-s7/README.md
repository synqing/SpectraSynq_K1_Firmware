---
abstract: "Evidence for AFE2-S7, the K1 line-in front end, on the K1-FE-S31-Gx REV G02 board (4-5 Dec 2026). Line-in judged against the music by render traces (AFE2 section-1 measures): section tracking, contrast, movement, level invariance, silence, tempo-family drop release. Scored results, pictures, the plan, pre-registered predictions and every tool used. Raw serial logs (~600 MB of render-trace dumps) and the music files are not committed: they stay in _scratch/20261204-line-in-tempo-extension/ (gitignored)."
---

# AFE2-S7 line-in front end: evidence (G02 board, 4-5 Dec 2026)

Handover and narrative: `docs/handover/HANDOVER-2026-12-05-LINE-IN-FRONT-END.md` (sections 11-12).
Plan and pre-registered predictions: `PLAN-line-in-front-end.md`, `PREDICTIONS.md` (copies of the lane files).

## Setup (all runs)
- Board: Waveshare ESP32-S31-Zero on the K1-FE-S31-Gx REV G02 carrier, MAC `1c:29:04:d0:af:fa`, env `k1_fe_s31_ws2812`,
  flashed only with `docs/forensics/runtime-evidence/20261204-fe-g02-ws2812/tools/flash_fe_g02.sh`.
- Source: the Mac's External Headphones output (ffmpeg `-f audiotoolbox -audio_device_index 2`) into the line-in jack. Mac volume never
  changed (0.625); level varied by file gain 0 / -10 / -20 dB. The Mac-to-jack chain measured -14 / -22 dB, not -10 / -20
  (canonical RMS 82 / 16 / 6.3 for Loreen).
- Music: five 84 s passages (`results/manifest.json`: Loreen, Stay, Ride It, Secret Game, Mammoth), each returning to full at 60 s.
- Measure: render trace (`:rtrace_arm=60,6`, both edges, firmware output before FastLED's power limit) of passage 24-84 s, scored by
  `tools/score_set.py` against the played file's 3 s loudness above 110 Hz. r = section tracking, contrast = loudest third / quietest
  third, movement = frame-to-frame change in the loudest third, inner edge = innermost lit pixel of the bottom edge (0 = middle).
  Line meter telemetry: `:line_cfg=tel,1` prints `[LINEAFE]` at 1 Hz, scored by `tools/score_lineafe.py`.
- Bottom edge = the mode under test; top edge = the Captain's own (Waveform, mode 8, palette 2) unless noted.

## Run inventory (folders under the scratch lane; scores here in `results/`)
| Set | Image (sha256 prefix) | What it tested | Result file |
|---|---|---|---|
| p1 | eda4be89 (controls + session-1 line floor) | Baseline: 5 tracks x 0/-10/-20 dB x OLD (line_floor 0, hpf 0) / PROV (floor 0.30, hpf 1), mode 18 | `p1.json` |
| idle0, cal1 | e178de64 / 65e2c328 | Idle line noise; one 270 s concatenated session (silence, Loreen and Ride It at 3 levels) for the line meter floors | `lineafe.*`, `cal_segments.json` |
| fin | 65e2c328, switches by command | FINAL: 3 tracks x 3 levels, mode 18, line meter + full-res analyser + meter silence + noise bound | `score_fin.*`, `compare.json` |
| spec | 65e2c328 | Spectrum River (14), Ride It 0/-20 dB, PROV vs FINAL | `score_spec.*` |
| boot | 0b2ac7d8 | Boot defaults, no commands, Ride It -20 dB, mode 18 | `score_boot.*` |
| sweep_g0/g20, sweep2_g0/g20, sweep3_g0 | 0b2ac7d8 / 38b10bbb / b8304f90 | 9 s windows per mode (7, 11, 20, 23, 18, 14, 8) at 0 and -20 dB | `sweeps.txt` |
| boot2 | 38b10bbb | Mode 18 -20 dB after the analyser input shift | `score_boot2.*` |
| lvl | e7bdd304 | `:line_cfg=level,1` (envelope x how_much): worse, rejected | `score_lvl.*` |
| tens, tens_tel | 06d8e165 (controls image) + `level,2` by command | Tension mapping (Captain's pick); tens_tel with meter telemetry | `score_tens*.*`, `lineafe.*` |
| final_h | 03ed8622 | Boot defaults (level 2), mode 18 Loreen 0 dB and mode 14 Ride It -20 dB | `score_final_h.*` |
| prism | 03ed8622 | Pulse Prism (23), Ride It 0/-20 dB, full 60 s | `score_prism.*` |
| riv_noauto | 03ed8622 | Spectrum River with the bottom auto colour shift off (`rideit_g0_NOAUTO_disturbed`: the Captain pressed controls during it, void) | `score_riv_noauto.*` |
| c7check | BLE receiver c7 (7336132222cd, 16 DMA descriptors) | Line-in render check on the BLE lane's image | `score_c7check.*` |

## Key results
- Old line path (p1 OLD, median of 5 tracks): Waveform Tempo r -0.52 / -0.66 / -0.29 at 0 / -10 / -20 dB, contrast 0.90 / 0.59 / 0.86.
- FINAL (fin, 3 tracks): r +0.59 / +0.19 / +0.31, contrast 1.36 / 1.16 / 1.21. Spectrum River r +0.89 / +0.87 (0 / -20 dB).
- Tension default (final_h, tens_tel), Loreen: r +0.84 (0 dB) / +0.79 (-20 dB); breakdown held at the edges (reach 0.11-0.24),
  return released toward the middle (0.69-0.84); top edge r +0.89.
- Line meter floors (cal1): idle above 110 Hz S = Sq = 0.5 counts rms (unity trim); quietest music Sq p1 14; K = 115-131 at the
  Goertzel's >> 6 across all levels (7.5 after the line input shift of 4).
- Idle: dark on both edges after the fixes (idle_g_m18, idle_h_m14); the intermediate images b8304f90 / 574fc766 were not (top edge lit,
  Spectrum River boot flash).
- No silent hop during music in any FINAL run; silence ~9 s after the music stops.
- [PCMOVF] ovf = 0 in every run on every line-in image.

## Pictures
`pictures/`: `waveform_tempo_before_after.png`, `spectrum_river_before_after.png` (FINAL vs old), `modes_quiet_source.png` (light kept at
-20 dB per mode), `waveform_tempo_drop_inverted.png` (the inversion found), `waveform_tempo_drop_release_after.png` (the fix),
`line_in_before_after_session1.png` (session 1, provisional floor).

## Tools (`tools/`, run from `_scratch/20261204-line-in-tempo-extension/`; relative paths assume that folder)
Runners: `run_set.py` (matrix; `RUN_SECONDS=160`), `sweep.sh` (mode sweep), `run_leg.py` (session 1). Scorers: `score_set.py`,
`score_lineafe.py`, `score_sweep.py`, `compare_s7.py`, `score_m18.py`, `inner_reach.py`, `land.py`, `score_m7.py`, `score_comet.py`,
`score_toggle.py`, `dotsum.py`. Models: `model_gdft_quant.py` (Goertzel input quantisation), `model_line_env.py`, `model2.py`,
`model3.py`. Plots: `plot_s7.py`, `plot_inner.py`, `plot_legs.py` (matplotlib via /opt/homebrew/bin/python3.14 with the plistlib stub).

## Changelog
| Date | Author | Change |
|---|---|---|
| 2026-12-06 | agent:claude (line-in front end, AFE2-S7) | Created for the lane commit: scored results, pictures, plan, predictions, tools. |
