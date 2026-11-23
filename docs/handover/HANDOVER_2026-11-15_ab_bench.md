---
abstract: "Main RPL A/B bench image (k1_main_rpl_ab_bench, chip 9087A500 only, non-shippable): each LED edge runs its own colour shift and settings on the same music, plus Sensory Bridge 3.2.0 Bloom as mode 38. Built and proven on host and emulator on 15 Nov 2026 (Perth). NOT flashed: FLASH GO was NO. This file says what changed, what each receipt shows, what was not tested, and the exact flash and A/B serial lines."
created: "2026-11-15"
status: "build ready, awaiting Captain's FLASH GO"
---

# Main RPL A/B bench: hand-over, 15 November 2026 (Perth time)

## Where it stands

- The bench image is built and committed. It has not been flashed. `FLASH GO` was `NO`.
- Branch `lane/ab-bench-20261115`, two commits on top of `mcpp/next-phase-fixes @ fcdefec5`:
  - `a5f1b4fe` feat(bench): per-edge colour shift + SB 3.2.0 Bloom, env, serial, tests.
  - `2d6f05fa` fix(bench): mode 38 reads its notes at 3.2.0's scale.
- Not merged, not pushed. The files that were already uncommitted in the tree
  (`docs/hardware/device-build-registry.md`, `tools/esp_emulator/run.py`, the 10 to 14 Nov
  receipts and evidence folders) were left exactly as found.
- Built image: `.pio/build/k1_main_rpl_ab_bench/firmware.bin` (742,528 bytes; flash use
  11.3%, RAM 39.4%), stamped `git=2d6f05fa`. The flash script rebuilds it anyway.

## What was built

New env `k1_main_rpl_ab_bench` = `k1_main_rpl_show_bench` (same 10 Nov rewire pins, same
two-edge LED capture) plus two bench-only flags. Emulator twin: `k1_main_rpl_ab_bench_emu`
(the upload guard blocks it).

### K1_AB_BENCH_V1: each edge has its own colour shift

Edge A = primary strip, edge B = secondary strip. Both still share one sound analysis.

| Serial line | What it does | Sent to which edge |
|---|---|---|
| `:secondary_control=false` / `=true` | Picks the edge the next lines act on (A / B) | n/a |
| `:hue_drive=0` | Today's colour-shift rule, unchanged | the selected edge |
| `:hue_drive=1` | The existing ranked rule (`K1_HUE_DRIVE_EQ_V1`), as written | the selected edge |
| `:hue_drive=2` | Ranked, moved onto hits: `0.0003 * 4.5 * pct^8 * wake` | the selected edge |
| `:hue_speed=<x>` | Speed multiplier for drives 1 and 2 (0 to 20, default 1) | the selected edge |
| `:pal_map=0` | Today's palette wrap | the selected edge |
| `:pal_map=1` | There and back: `h = 1 - |2*frac(h) - 1|` | the selected edge |
| `:bulb_opacity=<x>` | Bulb. Edge A: today's saved setting. Edge B: its own new value | the selected edge |
| `:secondary_status` | Prints every per-edge setting (`AB_EDGE_A`, `AB_EDGE_B`, `AB_RANK` lines) | both |

- Boot state is both edges exactly as today. Nothing new is saved; a reboot clears it all.
- How it works: the audio core ranks the shared novelty once per audio frame and advances
  each edge's own phase (`visual/k1_ab_hue_core.h`). The render core loads the edge's phase
  into the shared colour globals at the start of that edge's pass. The audio core no longer
  writes those globals under this flag.

### K1_SB320_BLOOM_V1: Sensory Bridge 3.2.0 Bloom as mode 38

- Source: github.com/connornishijima/SensoryBridge tag 3.2.0 (MIT),
  `effects/light_mode_sb320_bloom.cpp`. Name on the device: `BLOOM SB 3.2.0`.
- Kept from 3.2.0: 8-bit canvas, one whole-pixel step every second light frame, its own
  prism applied before the mirror at 64/255 add, warm filter forced to 0.80 on the edge
  showing it. The K1's generic prism is skipped for this mode so it is not applied twice.
- Each edge has its own canvas, so mode 38 can run on either edge or both.
- It ignores palette mode (3.2.0 has no palettes). CHROMA below 0.95 gives one hue that
  follows the edge's colour shift; CHROMA at 0.95 or above gives 3.2.0's twelve-hue mix.
- Prism count is whole numbers only for this mode, as in 3.2.0 (1.5 acts as 1).

## Decisions I made that the brief did not spell out

1. **No worktrees.** The global rule bans extra project folders and the brief named no
   path, so everything was done on one lane branch in this folder. One helper agent wrote
   the first draft of the Bloom file; I reviewed it and later rewrote its note input.
2. **Edge B's colour shift follows edge B's own on/off switch**
   (`:secondary_auto_color_shift`). Today edge B borrows edge A's phase. With both switches
   on (the boot default) the two edges are identical to today. If you turn A's off, B now
   keeps moving; today it would stop.
3. **Each edge picks its random turn-round points from its own generator, same seed.**
   That is what keeps equal settings identical on both edges and stops one edge's turns
   moving the other's.
4. **`pal_map` acts where the palette position is computed** (`palette_manual_colour`).
   That covers the existing Bloom in palette mode and the river, comet, ember, forge and
   waveform modes. It does not act on mode 38.
5. **Mode 38's note input is rebuilt inside the mode.** 3.2.0 feeds Bloom each note's
   strongest octave, relative to a running peak, stored as a fourth root; Bloom's squaring
   undoes the root. K1's spectrum is linear with an automatic gain. Fed raw, mode 38 was
   dark (0.5% lit), then dim (0.3 to 0.8 times the existing Bloom). The mode now takes the
   strongest octave from K1's spectrum, divides by a per-edge running peak (3.2.0's own
   follower rate, floor 0.10) and takes the fourth root. No part of 3.2.0's analysis chain
   was brought over.
6. **Support files touched because tests read the mode list as plain text:**
   `scripts/regression-harness/golden/oracle_ble_midi_diff.py` now skips `#ifdef` blocks
   when counting default modes; `tools/esp_emulator/k1_lightshow_acceptance.json` has the
   new hash of `config_types.h`; `scripts/regression-harness/k1_serial_safety.py` lists the
   three new commands; the VP probe and effect registry have flagged entries for mode 38;
   `scripts/agent/pio-build.sh` and `scripts/platformio/k1_device_identities.json` know the
   two new envs (bench image allowed on 9087A500 only; emulator twin blocked everywhere).
7. **`SECONDARY_BULB_OPACITY` is brace-initialised in `globals.h`** so the tunable generator
   does not register a value that only exists with the bench flag.

## Receipts

All small receipts are in `docs/forensics/runtime-evidence/20261115-ab-bench/`.

### Flags off: existing builds are byte-identical to base

File: `flags-off-byte-check.txt`. Six envs compared against base `fcdefec5`:
`k1_hardware`, `k1_fe`, `k1_main_rpl_im69d`, `k1_main_rpl_show_bench`, `k1_main_rpl_emu`,
`k1_bench_im69d_hueaud_eq`.

- Every firmware object is identical in all six, except `serial_menu.cpp`, which prints
  the build time and commit.
- `serial_menu.cpp` compiled from the base commit and from `2d6f05fa` with the same stamp
  values gives the same object (sha256 `fccc8053…ffd41` both).
- The two new source files compile to empty objects (0 symbols) without the flags.
- The three reproducible image sections are identical in all six envs.

### Host tests

- Commit gate, both commits: full suite 2,096 passed, 2 skipped; `k1_hardware` built.
- `tests/test_k1_ab_hue_host.py` compiles the new core against the unchanged production
  `process_color_shift()` text. Output in `host-test-k1_ab_hue.txt`:
  - Drive 0 equals today's rule and drive 1 equals the existing ranked rule, exactly, on
    every one of 120,000 frames, for four different test signals.
  - Drives 1 and 2, same input, mean speed ratio 1.013 to 1.015 on three signals. On a
    signal where 80% of frames are exact ties, drive 2 is 16% slower (ratio 0.84).
  - Equal settings: both edges identical for 120,000 frames.
  - Edge A cycled through every drive, speed, map and its on/off switch: edge B unchanged
    for 120,000 frames.
  - `pal_map=1`: largest step 0.0002 for a 0.0001 input step, no jump at either palette
    end or across the phase wrap. `pal_map=0` jumps by 0.9999 at the wrap.

### Emulator (tools/esp_emulator, build `2d6f05fa`)

Six tracks from the Captain's library, 22 s each (the loudest 22 s of the track), first
12 s warm-up, last 10 s captured (1,334 frames, both edges, from the final LED data).
Four at the loud level (peak 4096), two at the quiet level (peak 1024). The emulator plays
no sound aloud; cases ran one after another.

| Track | Level | Excerpt starts |
|---|---|---|
| Loreen, My Heart Is Refusing Me | loud | 186 s |
| Collapz, The Valhalla King | loud | 204 s |
| Dimitri Vegas & Like Mike, Mammoth | loud | 308 s |
| Ahmed Spins, Anchor Point | loud | 85 s |
| Ania Kanwan, The Secret Game | quiet | 111 s |
| Moonlight, Where are you now | quiet | 107 s |

- **All 29 cases accepted** (`emulator/run-ab-final.result.json`): four A/B pairs on each
  of the six tracks, plus boot and isolation cases. Both edges render in every case.
- **Frame rate: 133.33 LED frames per second in every case.** This is the emulator's replay
  clock (one frame per audio hop by design). It is not a hardware speed measurement.
- **Boot equals today.** With no commands, the A/B image's output is byte-identical to
  today's `k1_main_rpl_emu` image on all 1,334 captured frames, both edges
  (payload sha `3a58627f045294fc` both; `emulator/run-today-final.result.json`).
- **Edge A's settings never change edge B** (real firmware code): edge A's drive, speed and
  map changed at hop 2000; edge A differed on 934 frames, edge B on 0.
- **Each new control alone, on edge B** (`emulator/run-control-iso.result.json`): `pal_map=1`,
  `hue_drive=2`, `hue_drive=1` and `bulb_opacity=0.15` each changed edge B only (edge A
  frames differing: 0). The runner marks the two drive checks FAIL for one reason: the
  change first shows one audio hop (7.5 ms) after the command, not on the same hop. That
  is how a speed change reaches the colour; it is not a fault.
- **The runner's overall exit code is 1 on every run.** Its release checklist includes
  items that do not apply to a bench image (for example the product build must not contain
  the LED-capture flag, which the show bench image has by design). Case acceptance and the
  comparisons above are the receipts.

### Existing Bloom vs mode 38 (emulator, edge A = existing Bloom, edge B = mode 38)

Lit = share of pixels whose brightest colour is above 8/255 (the repo's own rule,
`palette_coverage_gate.py`). Light = mean of (R+G+B)/3 over all pixels and frames, as a
fraction of full scale, from the final LED data of each edge.

No prism, no bulb (3.2.0's own defaults have neither):

| Track | Existing Bloom lit | Existing Bloom light | Mode 38 lit | Mode 38 light | Mode 38 ÷ Bloom |
|---|---|---|---|---|---|
| Loreen (loud) | 77.5% | 0.121 | 95.0% | 0.171 | 1.41 |
| Valhalla King (loud) | 74.7% | 0.105 | 94.3% | 0.132 | 1.26 |
| Mammoth (loud) | 73.4% | 0.087 | 94.5% | 0.151 | 1.74 |
| Anchor Point (loud) | 68.5% | 0.077 | 94.2% | 0.144 | 1.88 |
| Secret Game (quiet) | 76.2% | 0.122 | 95.0% | 0.170 | 1.40 |
| Moonlight (quiet) | 80.4% | 0.147 | 95.0% | 0.171 | 1.16 |

Prism 1 + Bulb 0.15 on both edges (A/B card comparison 3):

| Track | Existing Bloom lit | Existing Bloom light | Mode 38 lit | Mode 38 light | Mode 38 ÷ Bloom |
|---|---|---|---|---|---|
| Loreen (loud) | 76.5% | 0.111 | 100% | 0.214 | 1.93 |
| Valhalla King (loud) | 73.7% | 0.095 | 100% | 0.154 | 1.62 |
| Mammoth (loud) | 72.3% | 0.079 | 100% | 0.176 | 2.23 |
| Anchor Point (loud) | 67.6% | 0.069 | 100% | 0.169 | 2.44 |
| Secret Game (quiet) | 75.1% | 0.111 | 100% | 0.213 | 1.92 |
| Moonlight (quiet) | 79.2% | 0.134 | 100% | 0.214 | 1.59 |

Against the Captain's reference from the real 3.2.0 firmware (about 69% lit, about twice the
light of 4.1.1 Bloom):

- Light agrees: 1.2 to 1.9 times plain, 1.6 to 2.4 times at the card setting.
- Lit share is higher than the reference: 94 to 95% plain. The 40% floor is cleared on
  every loud track. I could not find how the reference counted "lit" (the wiki note
  "sb-firmware-true-findings" is not on this machine), so I cannot say whether the gap is
  the counting rule or the behaviour. For scale: counting only pixels above 31% brightness
  gives 50 to 54% for mode 38 on the four tracks I measured that way (Loreen, Mammoth,
  Anchor Point, Secret Game; plain setting).
- One known difference from the real 3.2.0: K1's automatic gain already evens out loudness
  before mode 38 sees it. On a sustained loud chorus (Loreen, Secret Game) mode 38's centre
  holds one steady level for the whole capture; on Mammoth and Anchor Point it moves with
  the music. The real 3.2.0 has no gain control and would breathe more.

### The other two pairs (what the emulator does and does not show)

- **pal_map 0 vs 1** (both edges Spectrum River, palette 12): both edges render and edge B
  changes when `pal_map=1` is set. Neither edge showed a hue jump in these 10 s captures,
  so the emulator did not catch a wrap. The no-jump proof is the host test.
- **hue_drive 0 vs 2** (both edges Bloom): both edges render with different colour travel
  (for example Loreen 46.6 vs 20.8 degrees per second). The share of colour travel that
  lands on the top 10% of hits is higher on drive 2 on five of six tracks (0.113 to 0.149
  against 0.107 to 0.133), lower on one (Valhalla 0.098 against 0.112). Bloom smears colour
  along the strip, so this number is a weak witness; this pair needs eyes.

## What was not tested

1. **Nothing on hardware.** Not flashed, no SYSTEM_FPS / LED_FPS on the unit, no
   `:rtrace` capture from the unit. Emulator frame rate is the replay clock only.
2. **Render cost of the new code on the chip.** `:fps` and `:vp_status` print nothing in
   the emulator (USB serial is not captured there).
3. **The audio-core / render-core split under real timing.** The design keeps the audio
   core from writing the shared colour values, and the emulator runs the two in lockstep,
   so a real-timing fault would only show on the unit.
4. **A prepared show on the A/B image.** The phase is parked on the render core instead of
   the audio core under the flag; not exercised.
5. **Mode 38 with the effect-framework flag.** No env has both flags; the registry rows for
   mode 38 have never been compiled.
6. **Emulator determinism under load (20 parallel repeats)** was not re-run for the new
   env. One fresh repeat pair matched.
7. **The look by eye.** That is the Captain's A/B on the unit.

## To put it on the unit (when FLASH GO is YES)

1. Already in source and built: commit `2d6f05fa`, env `k1_main_rpl_ab_bench`.
2. Agent: confirm the Main RPL's port by USB serial `B4:3A:45:A5:87:90`
   (`pio device list`; on 15 Nov 13:59 it was `/dev/cu.usbmodem1401`), then run
   `bash scripts/agent/k1-flash-verified.sh k1_main_rpl_ab_bench --port /dev/cu.usbmodem1401`.
   The script and upload guard refuse any other chip.
3. Agent: confirm `IDENTITY OK: git=2d6f05fa env=k1_main_rpl_ab_bench`, read
   SYSTEM_FPS / LED_FPS with two heavy modes, capture both edges with `:rtrace_arm` /
   `:rtrace_dump` for one A/B pair, and add the deployed-state line to
   `docs/hardware/device-build-registry.md`.
4. Captain: judge the A/B card below by eye. The stamp that means "on the unit" is the
   `IDENTITY OK` line from step 3.
5. To go back: flash `k1_main_rpl_show_bench` the same way (the registry records it as the
   unit's current image, `a6bad318`, flashed 10 Nov).

Never send `start_noise_cal`. Do not flash any other unit.

## A/B card (type on the unit's serial, each line starts with a colon)

Check auto colour shift is on for both edges first: `:secondary_status`
(`auto_shift=on` on both `AB_EDGE` lines). Edge A = primary, edge B = secondary.

**1. Palette wrap vs there-and-back** (A `pal_map` 0, B `pal_map` 1)

```
:set_mode=14
:secondary_mode=14
:palette_index=12
:secondary_palette_index=12
:secondary_control=false
:pal_map=0
:secondary_control=true
:pal_map=1
:secondary_control=false
```

**2. Today's colour drive vs drive on hits** (A `hue_drive` 0, B `hue_drive` 2)

```
:set_mode=3
:secondary_mode=3
:secondary_control=false
:hue_drive=0
:secondary_control=true
:hue_drive=2
:secondary_control=false
```

**3. Existing Bloom vs 3.2.0 Bloom, Prism 1 + Bulb 0.15** (A Bloom, B mode 38)

```
:set_mode=3
:secondary_mode=38
:prism_count=1
:secondary_prism_count=1
:secondary_control=false
:bulb_opacity=0.15
:secondary_control=true
:bulb_opacity=0.15
:secondary_control=false
```

Notes for the card:
- `:set_mode`, `:palette_index`, `:prism_count` and edge A's `:bulb_opacity` save to the
  config file as they do today. The new settings do not; reboot to clear them.
- Before comparison 2 or 3, put `pal_map` back to 0 on edge B if comparison 1 was run
  (`:secondary_control=true`, `:pal_map=0`), or reboot.
- To swap sides, send the same lines with the two modes or values exchanged.

## Files

- New: `SPECTRASYNQ_K1_FIRMWARE/visual/k1_ab_hue_core.h`,
  `serial/k1_ab_bench_serial.cpp`, `effects/light_mode_sb320_bloom.cpp`,
  `tests/test_k1_ab_hue_host.py`, `tests/test_k1_ab_hue_host.cpp`.
- Changed under the flags: `SPECTRASYNQ_K1_FIRMWARE.ino`, `system/globals.h`,
  `system/config_types.h`, `system/system.h`, `visual/led_utilities.h`,
  `visual/lightshow_modes.h`, `serial/serial_menu.cpp`, `serial/serial_cmd_handlers.cpp`,
  `serial/serial_typed_dispatch.{h,cpp}`, `serial/serial_typed_cmd_table.def`,
  `effects/framework/EffectRegistry.cpp`, `platformio.ini`.
- Support: the files listed under decision 6.
- Emulator working folder (bulky, expires): `_scratch/20261115-ab-bench-emulator/`
  (`run-ab-final`, `run-today-final`, `run-control-iso` are the cited runs). The scenario,
  the wrapper that adds the new commands to the emulator's allowed list (`run_ab.py`;
  `tools/esp_emulator/run.py` itself was not edited) and the scoring script are copied into
  the evidence folder under `tools/`.

## Mistakes made on the way (so the next agent does not repeat them)

- I started a second PlatformIO build while the emulator's build was running. Two builds
  share the generated `.ino.cpp` file and the build folders were wiped; one emulator run
  was lost. Run one PlatformIO build at a time in this repo.
- `python3 scripts/tools/gen_tunables.py` with any argument other than `--check` writes the
  generated header. I ran it by mistake and restored the file from git.
- `pio run -v` crashes at the final image step on this machine (a tool fault in verbose
  printing, after compile and link succeed). Use it only to read compile commands.

---

| Date | Author | Change |
|---|---|---|
| 2026-11-15 | agent:claude-code | Created at the end of the A/B bench build. Build ready at `2d6f05fa`; not flashed (FLASH GO: NO). |
