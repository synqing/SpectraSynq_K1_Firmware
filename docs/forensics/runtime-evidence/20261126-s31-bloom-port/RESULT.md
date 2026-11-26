---
abstract: "S31 port of two Main RPL (S3) Bloom learnings, 26 Nov 2026: the measured Bloom brightness reference in S31 microphone counts (22.5 at the Captain's volume 38; 36 at volume 44; factory 128 is a dark plate), and Bloom Hybrid as bench mode 40 (twice the travel speed, no Prism ghost), measured against original Bloom on the bench S31-Zero with camera and LED payload, pinned by a host test and an emulator golden. Bench instruments only; nothing is in the product build."
---

# S31 Bloom reference and Bloom Hybrid (bench port of the Main RPL learnings)

Brief: the Captain's paste of 26 Nov 2026 20:27 AWST (source: `~/SB-MainRPL/_scratch/20261126-phase3/S31-MIGRATION.md`,
"Row 1, measured" and "Row 2, on real music"). Captain's picks afterwards: master ledger **L-20261126-051**.
Unit: bench S31-Zero, MAC `1c:29:04:d0:af:fa`. Branch `wip/s31-bloom-ref-hybrid-20261126` (off
`integrate/fe-s31-bundle-20261124` @ `734956d2`). Nothing was written in `~/SpectraSynq_K1_Firmware-restructure`
(its Phase C loop was live) or in `~/SB-MainRPL`.

## In plain English

- The Bloom brightness setting is "how loud must the sound be for a full-strength hit". On the S31 it is fixed at 128
  microphone counts. Real music at the Captain's level reaches about 22 counts at its loud moments, so at 128 the plate
  is dark: the brightest LED value sent was 2 out of 255.
- The measured setting is **22.5 counts at Mac volume 38** (the Captain's level, his pick) and **36 at volume 44**.
- Bloom Hybrid is on the unit as a separate mode (40). On the plate it falls dark between hits, swings more with the
  beat and follows the sound better than Bloom on all four sounds tested; on the dense track only narrowly.
- Hybrid on the S31 is "light travels twice as fast" plus "no returning ghost when Prism is on". With the Captain's
  stored look (Prism 0) only the first part shows.
- Hybrid did **not** lower the current here, unlike on the Main RPL.
- Nothing is in the product image. These are behaviour changes; the restructure charter holds them until it lands.

## What was built (all behind two new flags; env `k1_s31_zero_bench_bloomlab`, NON-SHIPPABLE)

| Flag | What | Files |
|---|---|---|
| `K1_BLOOM_REF_PROBE_V1` | `:hoplog_arm/_status/_dump` record EVERY hop's raw-count RMS (the value the pulse uses), the silence gate; `:bloom_ref=COUNTS` is a RAM-only reference (8..1024, restart returns to 128) | `audio/k1_bloom_ref_probe.{h,cpp}`, 6 lines in `audio/k1_audio_snapshot.cpp` |
| `K1_BLOOM_HYBRID_V1` | mode 40 BLOOM HYBRID with its OWN warp table; RAM switch `:bloom_fix=0..7` (1 = zero the mirror-discarded half after the fade, 2 = 3 ms per pixel, 4 = warp pow 0.75; default 3; 0 = Bloom's motion) | `effects/k1_bloom_hybrid.h`, `effects/light_mode_bloom_hybrid.cpp`, hooks in `effects/light_mode_bloom.cpp`, mode wiring |

Product image unchanged: `k1_fe` built from a clean export of the base and of the branch (twice: at `058fbdbd` and
again at the final firmware `09a921c9`): all 5,011 code and data symbols equal in name, type and size; only `.debug_line` differs (`data/fe-unchanged-result.txt`, `tools/fe_unchanged.sh`).

## Three places where the brief did not match the S31 (read in source, then measured)

1. **The brief's file is not in any S31 build.** `effects/light_mode_sb320_bloom.cpp` compiles only with
   `K1_SB320_BLOOM_V1` (Main RPL A/B envs). The S31's Bloom is `effects/k1_bloom_motion.h` (128-pixel history, one pixel
   per 6000 us of time, sqrt warp, fade, additive Prism) reached through `render_fe_bloom_motion()`. Hybrid was ported
   onto that engine.
2. **"Step every frame" would be slower here.** The S31 motion is clocked by time (6 ms per pixel), not by renders
   (about 205 a second on this unit). The Main RPL change was 6 ms -> 3 ms per pixel (333 renders a second, alternate
   -> every render), so the port halves the period. Measured on the unit (primary-edge trace, lag of best correlation
   from pixel 82): Bloom 0.245 s to pixel 110 and 0.345 s to pixel 130; Hybrid 0.120 s and 0.175 s.
3. **Gain position.** The pulse uses the per-hop RMS of the raw IM69D samples before any gain, AGC or DSP
   (`audio/i2s_audio.h:881-883`), gated only by `silence`. The S31 law has no noise subtraction and no broadband gate:
   `pulse = silence ? 0 : min(1, rms / reference)`; deposit = `min(255, 63.75 x pulse x (2 pulse)^(Contrast/2))`
   = 127.5 x pulse^2 at the unit's Contrast 2 (a full hit is 127 of 255, not 255).

Also: the pulse-driven Bloom (and so the reference and the Hybrid motion) only runs with mirror on, palette colour and
automatic colour shift on (`light_mode_bloom.cpp:30`). The unit's stored look has all three on (locked snapshot of
24 Nov), primary mode 18, Prism 0, Contrast 2, Sensitivity 2.4.

## A. Reference (per-hop RMS, raw S31 counts, every hop, music seconds 2..58)

Noise: 0.88 counts RMS from the 30 s no-playback cell (hops 0.25..3.5, median 0.75; the S31 has no saved raw-count
noise figure, so this replaces the S3's calibrated value). Statistic = 95th percentile of sqrt(max(0, rms^2 - N^2)).

| Track | Volume 44: typical / loud (p95) / p99 | Volume 38: typical / loud (p95) / p99 |
|---|---|---|
| dense (Avicii - Levels) | 20.7 / 36.0 / 45.0 (7,467 hops) | 12.5 / 22.5 / 28.7 (14,934 hops) |
| mid (Aethera, melodic techno) | 15.2 / 35.0 / 43.7 | 9.5 / 22.3 / 27.5 |
| sparse (bossa nova drum loop) | 3.4 / 25.7 / 32.1 | 2.1 / 17.0 / 22.2 |
| kick loop | not played | 3.4 / 12.0 / 13.5 (6,934 hops) |

**Reference = the largest per-track 95th percentile: 36.0 counts at volume 44, 22.5 counts at volume 38.**
The Captain's listening level is 38 (L-20261126-051), so the S31 value is **22.5**.

Trade-off at 22.5 (volume 38, predicted from the hop logs): dense 4.9 % of hops at full, typical deposit 39 of 127;
techno 4.9 % at full, typical 23; drum loop 0.9 % at full, typical 1.3, 69 % of its deposits below 12 (dim). At 16:
dense 27 % at full, techno 18 %, drum loop 6 %. At 36: nothing clips, typical deposit 15 / 9 / 0.5 (dim on all
three). The spread between kinds of music is 1.3 times here (2 times on the S3). The Captain's pick for covering it:
a Sensitivity knob.

Law check against the bytes sent to the LEDs (Bloom, mode verified in every traced frame, volume 38):

| Cell | Reference | Predicted loud deposit | Brightest LED value sent: typical / loud / max | Predicted at full / frames at the ceiling | Black frames |
|---|---|---|---|---|---|
| drum loop | 128 | 2.3 | 1 / 1 / 2 | 0 % / 0 % | 40 % |
| drum loop | 36 | 28 | 6 / 16 / 24 | 0 % / 0 % | 1.7 % |
| drum loop | 18 | 114 | 23 / 49 / 56 | 4.3 % / 0.5 % | 0.05 % |
| dense | 36 | 49 | 12 / 25 / 36 | 0.04 % / 0 % | 0 % |

The sent values are 0.43 to 0.57 times the predicted deposit at every reference (the output stage scales by Photons
0.6 and the canvas fade), so the law holds for brightness within about 30 %. It does not predict clipping: 4.3 %
predicted, 0.5 % observed. The reference 22.5 itself was not run as a cell; it is bracketed by 18 and 36.

Silent room at reference 36 (and at 128): both edges black in all 1,037 traced frames (hops up to 2.25 counts, silence
gate closed throughout). **Not confirmed at the chosen 22.5:** the one attempt (27 Nov 00:57, cell `e-room-22`) found
the room not silent (typical hop 9 counts, sound not played by this lane), so it shows only that Bloom lights at 22.5
with sound present (brightest LED value 54). By source the reference cannot matter in silence: the pulse is forced to
0 whenever the silence gate is closed (`audio/k1_audio_snapshot.cpp`). That is read, not measured, at 22.5.

Current estimate (bytes sent x 20 mA per channel, both edges; an estimate, not a measurement): at most 0.35 A at
reference 18 (drum loop) and 0.27 A at 36 (dense), volume 38, Contrast 2. **This is not the S31 power answer**: it was
taken at a dim setting and never at reference 22.5 with dense music. The Captain's pick is a managed cap at 2.5 A.

## B. Bloom Hybrid against original Bloom (camera on the S31 plate, both edges in the mode, reference 36, volume 38)

Picture: `data/pairs-s31.png` (not in git: the commit gate refuses binaries; it stays in this folder on disk). Measures as pre-registered in `tools/bl_run.py` (same definitions as the S3's).

| Sound | Dark share B -> H | Beat swing B -> H | Follows the sound B -> H | Current estimate median, max mA B -> H | Pass |
|---|---|---|---|---|---|
| kick loop | 0 % -> 25 % | 0.61 -> 0.99 | 0.65 -> 0.83 | 18, 27 -> 9, 45 | yes |
| drum loop | 6 % -> 35 % | 0.80 -> 0.98 | 0.70 -> 0.84 | 28, 90 -> 20, 145 | yes |
| melodic techno | 6 % -> 7 % | 0.28 -> 0.59 | 0.57 -> 0.77 | 100, 251 -> 66, 385 | yes |
| dense | 0 % -> 0.9 % | 0.20 -> 0.39 | 0.46 -> 0.50 | 111, 267 -> 120, 370 | yes (narrowly) |
| kick loop, Prism 3 | 0 % -> 25 % | 0.49 -> 0.99 | 0.64 -> 0.83 | 29, 60 -> 12, 57 | yes |

The hop logs of all eight pair cells behind the volume-38 figures are complete (every hop received).
No payload frame reached the ceiling in any pair cell. The Main RPL's "3 to 6 times lower current" did not repeat:
Hybrid's peaks were higher on three of four sounds. The Prism 3 pair changes step and ghost together, so the ghost
fix alone is shown by the golden below, not by the plate. The Main RPL plate (in the same camera frame) read the same
in both cells of each pair (mean luma within 0.7). Camera 25 fps, exposure automatic: brightness is not compared
between cells. The Captain approved the look afterwards ("Hybrid look: yes", L-20261126-051); the cells ran in his
room and the picture was opened on his screen, but what he watched is not recorded.

## Pinned by

- **Host test** `tests/test_bloom_hybrid_host.py`: 9 tests, 23,786 byte comparisons against an independent oracle (C2
  zeroing with a non-vacuity check, 3 ms step, own warp table, originals byte-identical whatever the switch, no step
  burst on switching). Covers the motion functions, not the mode routing. `data/host-test-final.log`.
- **Emulator golden** `golden/` (README there): Bloom, Hybrid `bloom_fix` 3 / 0 / 2 at Prism 0 and 3, 1,334 frames
  each, two runs, 16 files, 0 differing bytes. Hybrid 3 vs Bloom differs in 71 % (Prism 0) and 88 % (Prism 3) of
  channel values; Hybrid 0 equals Bloom exactly; `bloom_fix` 3 vs 2 differs at Prism 3 (69 %) and not at all at
  Prism 0 (the ghost fix, isolated). The frame files themselves are not in git (the commit gate refuses binaries): `golden.sha256` is the reference, and the scenario reproduces them (`golden_run.py`); copies are in the scratch folder until it expires.
- Full host suite at the final commit (`3f722f9f`): 2,143 passed, 2 failed, 10 skipped. The 2 failures
  (`test_edgemixer_palette_resolver_native`, `test_k1_ws_registry_codegen`) call `python3`, which on this Mac is 3.15
  without numpy/yaml; both pass with 3.14 first on `PATH` (run once, 27 Nov). Five other failures on the first full
  run WERE caused by this change and were fixed: the mode roster count, two serial-safety pins, the `:vp_probe=all`
  mode list, and the acceptance source pin for `config_types.h` (refreshed in `3f722f9f`, as earlier commits did).
- The golden was made at `058fbdbd`. All 8 cases were re-run once on the final firmware (`09a921c9`, emulator image
  sha256 `eea151db…e272`) and match the golden byte for byte (16 files). One case timed out once under machine load
  (no output, not a mismatch) and matched on the re-try.

## Errors and limits (agent's own first)

- **Agent error:** the first music block (cells `a-*`, and the cells renamed `x-mode18-*`) ran with the unit in mode
  18, not Bloom. The unit had restarted at about 21:43 (cause unknown) and the runner did not send the mode again.
  Their hop logs are valid; their payloads say nothing about Bloom. The law check was repeated (`c-*`).
- The Mac volume moved between 44 and 38 during the evening (not by the agent, who only reads it). Block `a` is at 44;
  the last dense cell of that block is mixed; blocks `c` and `d` are at 38.
- Reference 22.5 was not itself rendered; pairs ran at 36, so the plate was dim (kick peak about 6 luma over a dark
  level of 14).
- The clipping model is not validated (see the law check).
- `set_mode`, `prism_count`, `palette_mode`, `auto_color_shift`, `mirror_enabled` are saved by the unit. After the
  work and a restart, an 83-field settings dump equals the one taken just after the first flash (mode 18, Prism 0),
  and the saved values equal the locked snapshot of 24 Nov.
- **One live value was lost by the first flash:** before it the lower edge showed palette 40 (K1_Naberius_Gold);
  after every restart since it shows 9 (es_pinksplash_07), which is the saved value in the locked snapshot. Palette
  40 had been set live and never saved; it was not put back.
- The bench unit `1c:29:04:d0:af:fa` was flashed three times by this lane (`1b149b15`, `09a921c9`, and no others) and
  is left on `09a921c9`. The bench checkout is left on branch `wip/s31-bloom-ref-hybrid-20261126`.
- The registry rows for this work are on this branch only, not on `integrate/fe-s31-bundle-20261124`.
- Raw captures (camera clips, serial logs, traces) are in `_scratch/20261126-s31-bloom-reference-and-hybrid-port/`
  and will expire; the hop logs of the reference cells are kept as text in `data/hoplog-*.txt`.

## Ship path

1. On silicon now: bench image `k1_s31_zero_bench_bloomlab` @ `09a921c9` on the bench S31 (registry row). In source:
   this branch. Not in any product image.
2. Remaining, in order: (a) the restructure lands (its charter forbids behaviour changes before that); (b) this
   branch is merged or re-applied onto the result. Charter predicate 8 replays only commits on
   `integrate/fe-s31-bundle-20261124`; this wip branch is NOT on it, so it is not covered until the Captain has it
   merged. It edits files the restructure moves or seals (typed command table, mode enum, serial-safety pins,
   acceptance pin): check `restructure/harness/MANIFEST.sha256` first. The reference also feeds Bloom Response
   (mode 39) and Snapwave's silence test; (c) product change, each its own gated commit: reference 22.5
   with a Sensitivity knob over it; Hybrid promoted from bench mode to the product (or replacing Bloom's motion: the
   Captain approved the look, not yet which of the two); a managed 2.5 A cap, verified at reference 22.5 on dense
   music with a real current measurement; (d) flash `k1_fe` to the FE unit and observe.
3. Who: the agent does (b) to (d); the Captain decides whether Hybrid replaces Bloom or sits beside it, and watches (d).
4. Shipped means: a `k1_fe` image with these changes flashed to the FE unit by MAC, read back, and the Captain's yes.

## Changelog

| Date | By | Change |
|---|---|---|
| 2026-11-26 | agent:claude (session ae, S31 Bloom port) | Created. |

## Addendum, 27 Nov 2026 02:50 to 03:40 AWST (Perth time): the open measurements at reference 22.5

Predictions were written first: `PREDICTIONS-20261127.md`. Tools: `tools/bl_logd.py` (one continuous logger owns the
port), `tools/bl2_cell.py`, `tools/bl2_c1.py`, `tools/bl2_pick.py`. No flash. Unit uptime was continuous from the
23:26 flash through the whole run (no restart; `data/serial-watch-20261127.log`).

- **Silence at 22.5: PASS in all four modes** (Bloom 3, Hybrid 40, Bloom Response 39, Snapwave 22). 30 s each, both
  edges black in every traced frame, room quiet (loudest hop 4.25 counts, once), silence gate closed for every hop.
  `data/a2-silence-22p5-result.json`. Not exercised: a quiet room with the gate OPEN (see the predictions file).
- **Code reading:** the reference is used only in `audio/k1_audio_snapshot.cpp:51-52`. It feeds Snapwave's silence
  test (`effects/light_mode_snapwave.cpp:119`, an "equals zero" test) but cannot change its result.
- **Music cells: six valid, at Mac volume 25, not 38.** The Captain ordered the volume down twice during the run
  ("far too loud", then "still too lound"); 38 and 32 were stopped and not scored. At 25 the music reaches 9 counts at
  its loud moments (95th percentile; dense 8.75, techno 9.0, drum loop 7.25), so 22.5 is far too high for this level:
  brightest LED value sent 18 to 31 of 255, and the light sat at maximum in 0 % of frames (0.06 % in one cell).
  `data/c1-music-22p5-vol25-result.json`. **22.5 at volume 38 with music is still not measured.**
- **Finding, silence detector:** at volume 25 the drum loop sits on the edge of the K1's silence test. Take 1: Bloom
  black for the whole minute (gate closed 100 % of hops), Hybrid lit (a stray room sound 0.6 s before the music had
  opened the gate). Take 2, with 6 s of the dense track before the loop in both: Bloom lit all minute, Hybrid's gate
  closed 3.7 s into the loop and stayed closed 86 % of the minute. It flipped both ways, so it is not the mode. A
  quiet percussive track at this level cannot reliably wake or hold the plate. No run-time switch exists in this
  build to hold the gate (`:tune` is not compiled in), so a strict drum-loop pair was not possible.
- **Pick page:** `pick/pick.html` (clips beside it, not in git). Dense and techno are strict pairs. The drum-loop row
  is marked CAUTION: it uses the two takes in which the K1 stayed awake all minute (Bloom take 2, Hybrid take 1).
  Checked in a headless browser: all six clips play, every pick registers and survives a reload.
- **Current: BLOCKED ON HARDWARE.** No instrument this Mac can read is in the LED supply line (the bench hub is
  unplugged and meters only its USB sockets). No estimate is given.
- **Restart of 26 Nov:** the whole USB hub dropped off the Mac at 21:43:33.4 and returned at 21:43:35.8 (macOS log);
  the unit booted at 21:43:36. Why the hub dropped is not captured. `data/restart-investigation-20261126.md`.
- **Tests:** two tests now launch children with the interpreter running the suite; full suite 2,145 passed, 0 failed
  (commit `20dfe3d4`).
- **Ledger:** signed correction L-20261127-007 binds L-20261126-051 and L-20261127-004.
- **Light-show law, to weigh with the pick:** law 4 says "never a gap". On 26 Nov the agent scored Hybrid's darker
  gaps between hits as a point in its favour; under the law that can read as broken. The Captain's eye decides.
- **Wrong in the 26 Nov report:** it called the volume-38 figures the Captain's level without his word for it; it
  scored dark gaps as a pass; its hand-over prompt was never a file (it exists only in the chat reply), so there is
  no source copy to complete or delete.

| Date | By | Change |
|---|---|---|
| 2026-11-27 | agent:claude (session ae) | Addendum: silence at 22.5, six music cells at volume 25, silence-detector finding, pick page. |

**Captain's volume, 27 Nov 2026 about 03:55 AWST:** asked for his normal music volume he answered "this current
volume"; the Mac read 44 (he had raised it himself from 25). Ledger entry of 27 Nov (pick; replaces pick 1 of
L-20261126-051). **The S31 Bloom brightness setting is therefore 36 counts, not 22.5.** 36 was rendered with music
on 26 Nov (at volume 38) and the silent room was black at 36; it has not been rendered at volume 44.

**Captain's ruling, 27 Nov 2026 about 03:58 AWST:** the power limit is capped at 2.5 A and no meter will be fitted
(ledger, 27 Nov, ruling). The cap is a calculated firmware limit. The "real current measurement" step in the ship
path above is struck. **Lane closed for bench work.** What remains is product work after the restructure lands:
brightness setting 36 with a Sensitivity knob, Bloom Hybrid added beside Bloom, the 2.5 A cap. Open fault handed on:
the silence detector cannot reliably wake or hold the plate on a quiet drum loop at volume 25.
