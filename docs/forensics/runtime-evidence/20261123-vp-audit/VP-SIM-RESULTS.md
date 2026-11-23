---
abstract: "Paired S31 simulator runs for the visual-pipeline control audit, 23 Nov 2026: 57 runs, each changing one setting from the Captain's saved settings, scored by how many LED bytes change on each edge. Eleven faults shown, two audit claims not reproduced. Simulated, not hardware; one unit readback included."
---

# Visual-pipeline controls: what the paired simulator runs show

Read `VP-CONTROL-MAP.md` first (the code audit). This file is the test of its claims.
Every number here is **simulated, not hardware**, except the section "One unit readback".

## Method

- Image: `k1_s31_zero_bench_emu`, sha256 `82438372...`, built from the same tree as the unit's image (`1ecdbd0d`).
- Baseline: the Captain's saved settings exactly as restored to the unit: upper edge (primary) mode 18 with
  palette mode off, lower edge (secondary) mode 37 on palette 36; edge mixer on, mode split (the defaults).
- Each run appends one setting (or a short sequence) to the baseline. Input: the Solar System master excerpt at
  the level the unit measured. 1,867 frames per run, both edges.
- The simulator repeats byte for byte, so "0 bytes changed" against the reference run means the setting did
  nothing to the light. Harness check: `photons=0.4` changed 1,867 of 1,867 upper-edge frames and 0 lower-edge
  frames.
- Commands not in `run.py`'s scenario whitelist (`square_iter`, `secondary_control`, `smart_scene`,
  `vp_prism_off`, `bulb_opacity`) were sent through the production parser by the lane's runner; all were accepted.
- Records: `/Volumes/SCPP-Blender/bench/video_phase/k1_face_engine/s31-truth/vp-audit/` (`vp-score.json`,
  `sim/<run>/`, `page/index.html`); runner `s31-truth/tools/run_vp.py`.

## Faults shown (FACT, simulated)

| # | Fault | Evidence (frames changed of 1,867; upper / lower) |
|---|---|---|
| 1 | After `edge_mode=off`, choosing a colour mode does not switch the mixer back on. | `edge_mode=off;edge_mode=triadic` against mixer off: 0 / 0. With `edge_enabled=true` added it equals triadic exactly. |
| 2 | After `smart_scene=assist`, edge modes are dead until edge strength is set again. | triadic after assist: 604 (mean 0.17 of 255) / 0. After `edge_strength=0.65`: 1,867 / 1,867. |
| 3 | `palette_mode` goes to the lower edge when the encoders point at the lower edge. | `palette_mode=false`: 0 / 1,867, byte-identical to `secondary_palette_mode=false`. |
| 4 | Prism count does nothing while the prism block is on (on at every start). | `prism_count=5`: 0 / 0. `secondary_prism_count=5`: 0 / 0. With `vp_prism_off=false` each works on its own edge only. |
| 5 | Upper-edge mood also changes the lower edge. | `mood=0.9`: 1,867 / 1,867 (lower mean 5.1 of 255). |
| 6 | Lower-edge mood does nothing. | `secondary_mood=0.9`: 0 / 0. |
| 7 | Lower-edge chroma does nothing (mode 37, palette on). | `secondary_chroma=0.9`: 0 / 0. |
| 8 | Lower-edge saturation does nothing (mode 37, palette on). | `secondary_saturation=0.5`: 0 / 0. |
| 9 | Chroma does nothing in Bloom Response with palette on. | 0 / 0. |
| 10 | Saturation does nothing in Bloom Response with palette on. | 0 / 0. |
| 11 | Choosing a palette on a palette-off upper edge changes its light. | `palette_index=10`: 1,867 / 0 (INFERENCE: palette mode is switched back on, as the code at `serial_cmd_handlers.cpp:187` says). |

## Works as intended (FACT, simulated)

- Edge mixer on/off; all six colour modes; edge spatial (uniform against masked); edge strength.
- Upper edge: photons, chroma, mood, saturation, mirror, reverse, contrast (`square_iter`).
- Lower edge: photons, mirror, reverse.
- Bloom Response: photons, mood, mirror, contrast, prism (once the block is off).

## Audit claims not reproduced

- **"Edge colour modes collapse when palette mode is on."** Not on the Captain's palettes (42 upper, 36 lower):
  all six modes differ from mixer-off and from each other on both edges, with palette on and off (no identical
  pair among 15; smallest pair difference 1.1 of 255 upper, 0.25 lower).
  On the boot palette 40 on both edges (7 more runs): again no identical pair, but some pairs are close. Mean
  difference between two modes, of 255: triadic/tetradic 1.38 upper, 0.14 lower; complementary/split 1.24 upper,
  0.42 lower; split/triadic 0.63 upper, 1.06 lower (mean drive of those runs: 31 upper, 24 lower). Veil against
  any other mode: 5.1-6.9 upper, 3.6-4.2 lower. So "four modes give the same colour" is wrong as stated; "some
  modes sit close together" is right. Whether close pairs read as the same on the plate is the Captain's eye.
- **"Bloom ignores mood."** `mood=0.9` on mode 39 changed 1,867 of 1,867 frames on both edges.

## Notes

- Base coat changed nothing on either edge; base coat intensity is 0 in the saved settings, so this run cannot
  separate that from the code switching lower-edge base coat off.
- Contrast (`square_iter`) is one setting; in Bloom Response it changes both edges.
- `smart_scene=assist` also lets the director change the upper edge's mode part-way through the run.

## One unit readback (FACT, real unit, 23 Nov, `s31-truth/vp-audit/unit/u01-readback/serial.log`)

After a restart the lower edge reads palette 36, not the boot lock's palette 40, with the saved show file
present. So the saved show file wins over the boot palette lock, as the audit's boot order says. The upper edge's
live palette mode has no readback command on this image (`:show_state` answers "Bad command" although it is in
the command table), so for the upper edge this rests on the same code path (INFERENCE).

## Not tested

The serial lock and swallowed `P` key (needs bare bytes); queued presets undoing commands; smart-director
autonomy; the upper edge pass depending on the lower edge being enabled; any other track, mode pair or palette;
anything on the real LEDs beyond the readback above.

| Date | Author | Change |
|---|---|---|
| 2026-11-23 | agent:claude | Created. |
| 2026-11-23 | agent:claude | Added the six edge modes on boot palette 40. |
