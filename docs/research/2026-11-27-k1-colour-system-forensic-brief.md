---
abstract: "Assignment brief, 27 Nov 2026: a forensic excavation of ALL prior SpectraSynq research on K1 colour (render pipeline, palettes, auto colour shift, colour novelty, GDFT tie-in, single-colour dominance), reconciled against today's code on the Main RPL and the S31-Zero, ending in one evidence-backed colour contract and a proof plan. Investigation only: no firmware change, no flash, no sound."
---

# K1 colour system: forensic investigation and research brief

**This file is the assignment, in full. Do not shorten it, paraphrase it into a checklist, or drop any task ID.**
British English. Explain every abbreviation the first time you use it in anything the Captain will read.

```text
META_TASK:      One evidence-backed answer to the Captain's six colour questions (section 4), so the next
                firmware change to K1 colour is made once, from research, and holds on both units.
NOT_THE_TASK:   Writing or changing firmware. Flashing. Playing sound. Tuning constants by trial. Another
                "fix" for Bloom. A new palette set. A summary of today's session.
REFERENCE_ONLY: Today's two fixes (Main RPL image p21; the S31 ":bloom_colour" step) and their numbers. They
                are evidence about mechanism, not the answer, and one of them failed on the S31.
SUBJECT:        The K1 colour path from the Goertzel bank's bins to the bytes handed to the LED wire stage,
                on the Main RPL (ESP32-S3, Sensory Bridge 3.2.0 + audio v2) and on the S31-Zero bench build.
MEDIUM:         One Markdown report with to-scale pictures made from recorded data (PNG files beside it).
MODEL:          fable (named explicitly).
RESEARCH_DONE:  N/A. This task IS the research. Section 3 lists what is already measured.
ONE_WRITER:     You own exactly two places: the report file and your scratch folder (section 7). Nothing else.
HARD_BANS:      Section 6.
DONE_WHEN:      Section 9, every predicate.
```

GDFT = the firmware's Goertzel-based spectrum (one narrow filter per musical note, called a bin).
Main RPL = the Captain's reference K1 unit. S31 = the ESP32-S31 chip the product firmware is moving to.

---

## 1. Why this task exists (the Captain's words, verbatim)

- 26 Nov 2026: "Right now, it's too dominant in a single colour whenever it displays, its either dominant green, or blue, mostly green."
- 26 Nov 2026: "we have previously already worked out what the fucking problem with the auto colour shift on palette and how it averages/adds the colours which end up saturaturing it and it ends up blowing out ... make fucking sure you're precise about this fucking issue."
- 27 Nov 2026, while a fix was running on the Main RPL: "You're basically cycling through the fucking colour hue, not the palette library we're using."
- 27 Nov 2026: "make available on the mainRPL the same palette library as the s31zero's build".
- 27 Nov 2026, the order for this task: "YOU WRITE UP A COMPREHENSIVE AND EXHAUSTIVE forensic investigation and research task for a fable agent to conduct, excavating ALL prior research regarding: 1. FUCKING COLOUR HANDLING + RENDER PIPELINE 2. PALETTE USAGE and how to effectively maange colours in palettes so it doesn't corrupt 3. How auto colour shift works most effectively 4. how we ensure that we are getting maximum novelty in the palette colour spread 5. how to tie it in with all the GDFT bins. 6. how to ensure that a single colour cannot fucking dominate and crush all other colours".

What went wrong on 27 Nov, stated plainly so you do not repeat it: fixes were designed and flashed before the
existing research was excavated. One mechanism was assumed for both units. It was right on the Main RPL and
wrong on the S31. The Captain has said more than once that this ground was already covered in earlier sessions.
Your job is to find all of it, test it against today's code and today's measurements, and say what is true.

---

## 2. Authority and read order

1. `~/.claude/CLAUDE.md` (the Captain's standing corrections) and this repo's `AGENTS.md`, `CLAUDE.md`, `.claude/CLAUDE.md`, `docs/spec-index.md`.
2. Master ledger `~/Workspace_Management/Company/ledger/LEDGER.md`: entries L-20261126-005 and -006 (the product is the S31 build), L-20261126-051, L-20261127-009, L-20261127-010. Read only; never write or sign.
3. `~/.claude/memory/spectrasynq/L1/CANONICAL_DECISIONS.md` and the product charter `~/Workspace_Management/Software/agent-skills/knowledge-base/doctrine/spectrasynq-product-and-development-charter.md` (SQ-01 to SQ-08; the no-rainbow rule).
4. Skills, load only these: `k1-colour-truth` (hard rules HF-41 to HF-67), `sensorybridge-doctrine`, `k1-measurement-discipline`, `load-bearing-edges`, and `k1-light-show-law` (on disk at `~/.claude/skills/synced/*/k1-light-show-law/` if the tool cannot load it). `fastled-color-specialist` and `parallel-research` only when you reach palette mathematics or a web question.
5. Where two authorities disagree, write the collision down in the report (section 8, part C). Do not resolve it silently.

Precedence for facts: today's source code and recorded device bytes > a dated document > memory (claude-mem, deja).
Memory is a clue. A document is a claim until you have opened the line of code or the artefact behind it.

---

## 3. What is already established (27 Nov 2026). Re-derive two cited lines from each block before relying on it.

Labels: [FACT] = I measured or read it today and the artefact is on disk. [INFERENCE] = reasoned, not separated by a test. [UNVERIFIED] = stated by an earlier source, not checked today.

### 3.1 Main RPL (`~/SB-MainRPL`, not a git repository; image p21 on the unit; source snapshot `_scratch/20261127-mainrpl-bloom-colour/p21/source.tar.gz`)

- [FACT] Bloom's deposit colour law is `sb_audio::compose_reactive_bloom_colour` (`src/audio_display_colour.h`), called from `calc_bloom_colour()` (`src/lightshow_modes.h`). It normalises the 12 note strengths to the strongest, raises each to the power 2^(Contrast+2) (Contrast 4 on this unit, so the 64th power), ADDS 12 palette colours with those weights, then rescales the sum so its brightest channel equals a brightness set by a separate loudness pulse.
- [FACT] The 12 note strengths (`Frame.chroma`, `src/audio_frontend.h`, `map_visual`) are, per pitch class, the MAXIMUM cleaned power over bins below `CHROMAGRAM_RANGE` (60), divided by the largest of the 12, smoothed, then fourth-rooted. The bank has 64 bins at 55 x 2^((i+12)/12) Hz, so bin 0 is 110 Hz.
- [FACT] On real music one pitch class is the strongest for most of a track, so one colour band held 33 to 61 % of the light in the bytes handed to the LED stage (26 Nov payloads; `~/SpectraSynq_K1_Firmware-s31-bench/_scratch/20261127-s31-bloom-reference-22p5-cells/ssa-rpl-colour/results.txt`). The LED stage adds no colour bias at the unit's settings (same folder; worker text in `~/SB-MainRPL/HANDOFF.md` is NOT the source, the scripts are).
- [FACT] Softening the exponent does not help: dominance 0.40 to 0.26 at best while the washed share rises from 1 % to 24-58 % (`~/SB-MainRPL/_scratch/20261127-mainrpl-bloom-colour/replay/sweep_exponent.json`).
- [FACT] In the release, auto colour shift (`hue_shift -= current_punch`, `src/SENSORY_BRIDGE_FIRMWARE.ino`) does nothing in Bloom while the unit is in "chromatic" mode (CHROMA knob at or above 0.95; this unit sits exactly on 0.95).
- [FACT] p21 adds, on by default: (a) "note novelty", each pitch class divided by its own 4-second average before the same law (`sb_audio::BloomNovelty`); (b) auto colour shift moves the 12 sample points along the palette, out and back for an open palette, wrapping for a closed one (`sb_audio::bloom_palette_coordinate`). Measured on the unit with sound on S31 palette 32, share of light in the biggest of 12 palette bands, old -> novelty only -> both: dense 33 -> 24 -> 15 %, techno 29 -> 22 -> 14 %, drum loop 36 -> 28 -> 17 % (`_scratch/20261127-mainrpl-bloom-colour/ab-p21-palette32/`, scorer `palette_score.py`).
- [FACT] With the travel slowed to about the S31's rate (image p20) the same measure barely moved: 32 -> 25 %, 30 -> 30 %, 38 -> 35 % (`ab-p20-palette32/`).
- [FACT] The Captain's reaction to (b) with no palette selected was the "cycling through the colour hue" quote above. His eyes-on of p21 on a palette has NOT happened.
- Records: `~/SB-MainRPL/CHANGES.md` (rows p18 to p21), `~/SB-MainRPL/HANDOFF.md` ("Phase 5" sections).

### 3.2 S31-Zero bench unit (this repo, branch `wip/s31-bloom-ref-hybrid-20261126`, env `k1_s31_zero_bench_bloomlab`, image at commit `e916e919`)

- [FACT] Its Bloom (`SPECTRASYNQ_K1_FIRMWARE/effects/light_mode_bloom.cpp`, `bloom_pitch_pulse`) uses the same adding law (`effects/k1_bloom_donor_colour.h`), fed by `chromagram_pregate[12]` and 12 palette samples taken with `palette_manual_colour(palette, pitch/12)` (`visual/lightshow_modes.h`). Contrast is 2 on this unit (16th power).
- [FACT] The code itself states the rule Bloom breaks: `visual/lightshow_modes.h` near line 410, "Palette colour must be sampled once per rendered colour. Summing multiple palette RGB samples collapses gradients toward grey/white." See also the comment near line 589, "BLOOM-lineage effects MUST NOT call palette_chroma_colour".
- [FACT] On the S31 the 12 note strengths are nearly FLAT. Recorded on the unit, 30 s per track (`_scratch/20261127-s31-bloom-colour/run2/n-*/serial.log`, lines starting `C,`): the runner-up note is within 10 % of the strongest in 85 to 91 % of frames; the mean strength of every note is 0.44 to 0.81. So the law adds many palette colours at once.
- [INFERENCE] That is why one colour dominates there: the sum of most of a palette is one averaged colour (green for palette 32 Blue_Cyan_Yellow, pink for palette 9). The 26 Nov picture `_scratch/20261127-s31-bloom-reference-22p5-cells/bloom-colour-diagnosis.png` shows 37 to 53 % of deposits at one palette spot. Not yet separated by a single-variable test on the unit.
- [FACT] Porting note novelty alone to the S31 gave a MIXED result on the unit (`_scratch/20261127-s31-bloom-colour/run/score.json`): upper edge 59 -> 33 % (dense), 56 -> 70 % (techno), 38 -> 66 % (drum loop, 2-3 % of pixels lit); lower edge 28 -> 25 %, 39 -> 42 %, 57 -> 24 %. It is off by default. The upper edge scored 5 to 9 degrees off palette 32, so that scorer may be reading the wrong palette or an output-stage colour table. Treat those upper-edge numbers as unsafe until you have established which palette and which output stage were live.
- [FACT] Offline on the S31's own note data, taking ONE palette sample per deposit (strongest note, or strongest after novelty) gives a top band of 0.20 to 0.36 but changes colour 8 to 30 times a second (`_scratch/20261127-s31-bloom-colour/s31_candidates.py`, `.json`). Not implemented. Not a recommendation.
- [FACT] The S31 already has slow palette travel as its auto colour shift (`visual/k1_palette_phase.h`, `K1PaletteDrive`; applied inside `palette_manual_colour` under `K1_FE_BOARD_V1`: wrap if the palette is closed, out and back if not). By the code its rate is at most about 0.02 to 0.04 palette lengths a second. Not measured on the unit.
- [FACT] The unit's stored look on 24 Nov: palette 32 on the upper edge, palette 9 on the lower edge, palette mode on, auto colour shift on, mirror on.
- [FACT] `:stream_chromagram` prints nothing in this build. The bench hop log now records the 12 note strengths per audio frame (`audio/k1_bloom_ref_probe.cpp`, `[CHROMA-BEGIN]` block). That is the only note readout.
- [FACT] After the palette sample this build still has an output look table (`K1_LOOK_LIB_WS2812_V1`, `visual/k1_look_ws2812.h`), `K1_VIVID_PRECOMP_V1` (stated default off), `K1_EDGE_PALETTE_HONOUR_V1`, `K1_PALETTE_VIBRANCY_V1` and `K1_COLOUR_LAB_V1` compiled in. `ENABLE_OUTPUT_GAMMA` is 0 (`system/constants.h`). What each does to a colour on the way out has not been traced today.
- Records: `docs/forensics/runtime-evidence/20261126-s31-bloom-port/RESULT.md`, `docs/hardware/device-build-registry.md`.

### 3.3 Palette library

- [FACT] The S31 build's library is `gGradientPalettes[]` in `SPECTRASYNQ_K1_FIRMWARE/visual/Palettes.cpp` / `.h`: 44 palettes (0 to 32 from cpt-city, 33 to 43 "K1_*", adapted from the Captain's references), sampled over their full stop list in floating point (`palette_hd_unpack`, `palette_manual_colour`).
- [FACT] The Main RPL now carries the same 44 with the same sampler (IDs 256 + number, command `look_k1_palette=<0..43>`; `~/SB-MainRPL/src/sb_palettes.h`, generator `~/SB-MainRPL/tools/palettes/`). 44 of 44 read back from the unit equal an independent model of the S31 sampler (`~/SB-MainRPL/_scratch/20261127-mainrpl-bloom-colour/p19/device_palettes.json`). Before today it drew 0 to 32 through a 16-entry table with the end blended back to the start, which is a different colour (picture `~/SB-MainRPL/_scratch/20261127-mainrpl-bloom-colour/palettes/palette-library.png`).
- [FACT] The Main RPL also holds 74 donor palettes and a no-rainbow hue audit (`~/SB-MainRPL/_scratch/20261117-continuation/h07/`: `catalogue.json`, `rainbow_audit.json`, `integration.md`) and an automatic palette-scene machine (`~/SB-MainRPL/src/look_auto.h`).

### 3.4 Differences between the two units that any answer must account for

| | Main RPL | S31-Zero bench |
|---|---|---|
| Chip, firmware line | ESP32-S3, Sensory Bridge 3.2.0 + audio v2 | ESP32-S31, K1 firmware (the product line) |
| LEDs | WS2816, 16-bit, one frame for the plate | WS2812, two edges with their own palettes |
| Note strengths | max power per class, fourth root, one clear winner | `chromagram_pregate`, nearly flat |
| Contrast | 4 | 2 |
| Auto colour shift | fast, tied to spectral flux | slow palette travel with its own drive |
| After the palette | no gamma, no look table | look table, other colour stages compiled in |

---

## 4. The six questions. Each is a task. Answer every sub-question; where you cannot, say why and what would settle it.

### Q1. Colour handling and the render pipeline
Trace, stage by stage with file and line, how a colour is produced and what then happens to it, on BOTH units, for Bloom first and then for every other mode family that uses a palette or a hue:
- Q1.1 Inputs: which audio values feed colour (note strengths, spectrum bins, flux, level, pulse, tempo, chord), their units, range, smoothing and normalisation, and which thread writes and reads them.
- Q1.2 Colour authority: who decides the colour in each configuration (chromatic hue path, single-colour path, palette path, chord hue, prepared shows, look scenes). Draw the decision tree. State which paths are the default on each unit today, from a live or recorded settings dump, never from memory.
- Q1.3 Every arithmetic step between that colour and the wire: sums, saturating adds (Prism), fades, mirror, resampling between canvas and strip, brightness, dither, look tables, gamma, incandescent filter, colour order, current limiting, 8-bit to 16-bit expansion. For each: is it per-channel, can it change hue, can it wash a mixed colour, is it on by default.
- Q1.4 The known colour laws of the lineage: Sensory Bridge 3.2.0 as released, Lightwave firmware-v3 (the "donor"), the K1 firmware before and after the FE (Founders' Edition) work. What each did, and what was deliberately changed and why (dated).
- Q1.5 Every place a rule is written in code or canon about colour (for example the sample-once rule) and every place the code breaks it.

### Q2. Palette usage, and managing palette colours so they do not corrupt
- Q2.1 Define "corrupt" from the evidence: list every distinct failure the records name (washing toward white or grey, crushing to one colour, the dark-start crush, wrap jumps, end-to-start blend, white-heavy palettes, saturation loss, 16-entry flattening, colours that are not in the palette at all). For each: mechanism, the stage that causes it, a number that detects it.
- Q2.2 What every prior investigation concluded about sampling a palette correctly (one sample per rendered colour, coordinate choice, interpolation, open versus closed palettes, per-note tables versus per-pixel tables). Include the palette-resolution work of June, the palette-vibrancy work of July, the colour-fix lane of August, the palette-safe resolver, the palette coverage engine design, the colour lab, the edge-palette-honour work and the 17 Nov catalogue.
- Q2.3 Which palettes in the 44 are safe for which use, by measurement: hue span, darkest stop, white content, how much of the palette is near black, whether it is closed. Reuse `rainbow_audit.json` where its sampler matches; redo it where it does not.
- Q2.4 What a mode is allowed to do to a palette colour after sampling it (scale, add, blend, desaturate) without leaving the palette, with the measured cost of each.

### Q3. How auto colour shift works most effectively
- Q3.1 Every implementation that has existed: the release's `hue_shift` driven by `current_punch`; the K1's `hue_position`; the FE palette travel and its drive (`K1PaletteDrive`); the Main RPL's automatic palette scenes; today's wheel/travel step. For each: what moves, what drives it, its rate in palette lengths or degrees per second on real music (measured where a recording exists, computed otherwise and labelled), where it acts and where it is silently inert.
- Q3.2 The 22 Oct 2026 research (`~/Workspace_Management/Software/SpectraSynq-PRISM/docs/research/sensory-bridge-auto-colour-shift-20261022.md`) and the 25 May 2026 audit (`docs/forensics/2026-05-25-vp-palette-auto-colour-audit.md`): what they found, what was acted on, what was not.
- Q3.3 What the Captain has said he expects auto colour shift to do, quoted with dates. Separate that from what agents assumed.
- Q3.4 The trade the records show: fast shift reads as cycling and breaks the tie between music and colour; slow shift leaves one colour in place. State the evidence for where the usable region is, and what else can move the colour (section, energy, texture, harmony) instead of time.

### Q4. Maximum novelty in the palette colour spread
- Q4.1 Define the measures and fix them before you score anything: how much of the palette is used over a track; how many distinct colours are on the plate at one moment; how often the colour changes; how far colours stray from the palette; whether a change coincides with a musical change. Use the measures already in `palette_score.py`, `candidates.py` and the August `score_colour_lab.py` where they are sound, and say where they are not.
- Q4.2 Every prior mechanism aimed at spread: palette energy excursion (parked), bright excursion, vibrancy blend, the coverage engine design, the palette-utilisation study of 17 Aug (`docs/forensics/2026-08-17-palette-utilisation-7-11-32`), chord hue, note novelty. What each measured, on which build and settings, and whether that result still applies.
- Q4.3 The limit: more spread costs stability (flicker) and meaning. Give the measured relationship on the recordings listed in section 5.4, for both units' note data.

### Q5. Tying colour to all the GDFT bins
- Q5.1 What the bank provides on each unit: number of bins, frequencies, window lengths, how fast each bin responds, noise handling, and exactly how 64 (or more) bins are folded into 12 note strengths (maximum, sum, which octaves, which normalisation, which gate). Explain, with numbers, why the Main RPL's 12 values have one clear winner and the S31's are flat. This is the most important open question in this brief.
- Q5.2 Which information the fold throws away that colour could use: octave (bass against treble), per-bin onsets (`Frame.flux` on the Main RPL), spectral centroid, harmonic structure, chord.
- Q5.3 How the lineage has mapped bins to colour without folding (the release's spectrum and kaleidoscope modes, the donor's effects, K1 modes that colour per pixel) and how well each used a palette.
- Q5.4 Candidate mappings from the full bank to a palette coordinate, each tested OFFLINE on the recorded data for both units: at minimum per-class maximum, per-class sum, octave-weighted, onset-weighted and centroid. Report every measure from Q4.1 for each. No candidate is to be recommended on reasoning alone.

### Q6. Guaranteeing that one colour cannot dominate and crush the others
- Q6.1 Enumerate every mechanism in the records and in today's measurements by which one colour takes over, on each unit: one note always strongest; many notes added into an average; a held or frozen coordinate (the July collapse chain: gain control, flatness, sparseness gate, held hue; `platformio.ini` near line 185 and `docs/forensics/2026-07-02-palette-vibrancy-colour-collapse.md`); a poisoned setting (`CHROMAGRAM_RANGE` 60 to 1, August); the dark-start crush; a single-colour mode entered by a knob sitting on a threshold (CHROMA 0.95); per-channel operations that kill mixed colours; an output table.
- Q6.2 For each mechanism: the upstream stage that owns it, the cheapest place to stop it, and a host-testable invariant that would have caught it.
- Q6.3 State what "cannot dominate" can honestly mean as a number that holds on any music and in silence, and what it cannot mean (a track that really is one note).
- Q6.4 Whether the guarantee belongs in one shared colour stage that every mode uses, or per mode. Evidence, not preference.

---

## 5. Where the prior research is. Excavate all of it. These are starting points, not the limit.

### 5.1 Coverage you must prove (counts taken 27 Nov 2026 in this repo; re-count and reconcile)
- 32 paths under `docs/` whose NAME contains colou (or its American spelling), palette, hue, chroma or vibran. Every one gets a row in your inventory.
- 251 Markdown files under `docs/` that mention palette, auto colour shift, `hue_position` or chromagram. Triage all by a stated rule; read every one the rule keeps; list the rest with the reason.
- 105 firmware source files under `SPECTRASYNQ_K1_FIRMWARE/` that mention palette, `hue_position`, chromagram or `auto_color_shift`.
- 52 commits touching `visual/Palettes.cpp`, `visual/lightshow_modes.h`, `visual/k1_palette_phase.h`, `effects/light_mode_bloom.cpp`, `visual/k1_colour_lab.cpp`. Read every message; open every diff that changes colour arithmetic.
- State your own denominators for the other sources below, and the count you covered.

### 5.2 Named documents (all exist, checked 27 Nov)
- This repo: `docs/canon/SESSION_CANON_2026-08-13_colour_forensics_config_poison.md`, `docs/canon/SESSION_CANON_2026-08-14_colour_fix_twitch_instrumentation.md`, `docs/forensics/colour-nuance-regression-verdict-2026-08-13.md`, `docs/forensics/colour-fix-lane-2026-08-13.md`, `docs/forensics/colour-fix-promotion-plan-2026-08-13.md`, `docs/forensics/colour-fix-lane-2026-08-19-palette-safe-resolver.md`, `docs/forensics/chromagram-range-poison-writer-2026-08-13.md`, `docs/forensics/2026-05-25-vp-palette-auto-colour-audit.md`, `docs/forensics/2026-07-02-palette-vibrancy-colour-collapse.md`, `docs/forensics/2026-08-17-palette-utilisation-7-11-32/`, `docs/forensics/colour-fix-baselines-2026-08-13/`, `docs/forensics/colour-lab-rtrace-20260827/`, `docs/architecture/K1_PALETTE_COVERAGE_ENGINE_DESIGN_2026-08-13.md`, `docs/handover/HANDOVER_2026-08-13_colour_fix_lane.md`, `docs/handover/HANDOVER_2026-08-14_colour_lane_dc_selflock.md`, `docs/research/2026-06-10-audio-visual-resolution-investigation.md`, `docs/research/k1-runtime-lut-look-library-SPEC.html`, and under `docs/forensics/runtime-evidence/`: `20260820T-captain-music-palette`, `20260820T-dual-palette-music`, `20260820T-palette-resolver-rtrace`, `20261110-fe-show-fixes` (colour-diagnosis), `20261115-ab-bench`, `20261120-fe-colour-shift-port`, `20261124-s31-bundle` (`colour-shift-onoff`, `palette-pairs`), `20261126-s31-bloom-port`.
- `platformio.ini` (2,420 lines): the comment blocks beside `K1_PALETTE_VIBRANCY_V1`, `K1_PALETTE_ENERGY_EXCURSION_V1`, `K1_PALETTE_BRIGHT_EXCURSION_V1`, `K1_EDGE_PALETTE_HONOUR_V1`, `K1_CHORD_HUE_V1`, `K1_COLOUR_LAB_V1`, `K1_HUE_AUDIT_V1`, `K1_VIVID_PRECOMP_V1` are dated research records in their own right.
- `~/Workspace_Management/Software/SpectraSynq-PRISM/docs/research/sensory-bridge-auto-colour-shift-20261022.md`.
- `~/SB-MainRPL`: `HANDOFF.md`, `HANDOFF-PHASE2.md`, `HANDOFF-PHASE4.md`, `CHANGES.md`, `_scratch/20261117-continuation/h07/` (palette catalogue, hue audit, look controls, automatic scenes), `_scratch/20261126-phase3/`, `_scratch/20261126-phase4/`, `_scratch/20261127-mainrpl-bloom-colour/`.
- Video evidence of 20 Nov (the Captain judged the Main RPL's Bloom colour the best so far; the comparison agent was interrupted): `/Volumes/SCPP-Blender/bench/video_phase/k1_face_engine/work/boom-input-review/bloom/`.

### 5.3 Code lineages (read only)
- This repo at `HEAD`, and its history.
- `~/SB-MainRPL/src` (p21) and the upstream Sensory Bridge 3.2.0 it was ported from (`~/Workspace_Management/Software/SpectraSynq-SB-Emotiscope-Bench`, and `~/SB-MainRPL/tools/hostproof/`).
- The donor: `~/Workspace_Management/Software/Lightwave-Ledstrip/firmware-v3` (palettes, `ColorCorrectionEngine`, the Sensory Bridge K1 effects).
- `~/SpectraSynq_K1_Firmware` (the shipping S3 tree, for history only; that lane is closed for development).
- `~/SpectraSynq_K1_Firmware-restructure` is LIVE under another loop: read only, and do not run builds or tests inside it.

### 5.4 Recorded data you may analyse offline (no new recording is needed for this task)
- Main RPL note strengths, pulse, per-bin flux and per-bin spectrum per hop, six room recordings: `~/SB-MainRPL/_scratch/20261127-mainrpl-bloom-colour/replay/*.f32` (layout in `replay.cpp`; laws in `laws.py`, `candidates.py`, `palette_bits.py`). Limit: these replay MacBook-microphone room recordings; the winning note matches the unit on two tracks and not on the dense one.
- Main RPL bytes handed to the LEDs with sound: `~/SB-MainRPL/_scratch/20261127-mainrpl-bloom-colour/ab/`, `ab-palette32/`, `ab-p20-palette32/`, `ab-p21-palette32/`; and `~/SB-MainRPL/_scratch/20261126-phase4/run-*/`.
- S31 note strengths per audio frame with both edges' LED bytes: `_scratch/20261127-s31-bloom-colour/run2/n-{dense,sustained,sparse}/serial.log`; old against novelty: `_scratch/20261127-s31-bloom-colour/run/`; 26 Nov cells: `_scratch/20261127-s31-bloom-reference-22p5-cells/`. Parsers: `docs/forensics/runtime-evidence/20261126-s31-bloom-port/tools/bl_parse.py`.
- The S31 emulator replay (`tools/esp_emulator`; load the `k1-esp-emulator-replay` skill first) if, and only if, a question cannot be answered from the recordings.
- The three tracks: `~/SB-MainRPL/_scratch/20261126-phase4/tracks/`.

### 5.5 Memory (clues only; classify each as PROPOSAL, HISTORICALLY VERIFIED or SUPERSEDED)
- claude-mem: one term per search, then timeline, then get_observations. Start with these IDs: 133175, 132983, 133142, 137356, 132623, 132411, 127925, 138117, 138120, 138121, 138122. Then search each of: palette, colour, hue, chroma, vibrancy, saturation, whitewash, bloom, chromagram, novelty, dominance, gamma. List every hit by ID with a one-line disposition.
- deja (`mcp__deja__context_search`, snapshot to 10 Nov 2026): the queries "auto colour shift palette adds colours washes out", "palette collapses to one colour", "chromagram flat palette coordinate". Open evidence only with the `dejactl` command in `~/.claude/CLAUDE.md`. Say "no verified match in this snapshot" when that is the result.
- Do not search raw transcript folders, with one exception the Captain's own order makes necessary: the 26 to 27 Nov sessions are after the deja snapshot. For those two days only, you may read the main-thread text of `~/.claude/projects/-Users-spectrasynq-SpectraSynq-K1-Firmware-restructure/bc6c3073-8497-4517-9ad5-3e3efeb784b0.jsonl` and `2553cb30-00ed-4d68-8893-4b83e9ab2882.jsonl` to recover the Captain's exact words. Quote him; do not quote the agents as fact.

### 5.6 Outside sources (only for general colour science and published Sensory Bridge behaviour)
Use the `parallel-research` skill. Never send K1 design details, firmware internals or file contents to any outside service. Ask about public things: perceptual colour difference, palette interpolation, chroma features in music analysis, the published Sensory Bridge firmware.

---

## 6. Hard bans

- No firmware, test, build-config or document edits anywhere except the two places in section 7.
- No flashing, no erasing, no serial commands to any unit, no opening any serial port. Three boards are attached; leave them alone.
- No sound. Do not play, record or change the volume.
- No builds or tests inside `~/SpectraSynq_K1_Firmware-restructure`. Host-only builds elsewhere are allowed only inside your scratch folder.
- No Wi-Fi path of any kind in anything you propose for controlling the K1.
- No rainbow or full hue-wheel sweep as a default, preview, diagnostic or fallback in anything you propose.
- No planted-fault or mutation testing. No repeated full-suite runs.
- No new skills, hooks, memory systems, agents-of-agents or governance tooling. No work on a parked lane.
- No estimate presented as a measurement. No "likely". A claim is [FACT] with its artefact, or it is labelled.
- Do not recommend a design because it is elegant. Every recommendation carries a number from recorded data on BOTH units, or says which unit it has no data for.
- Do not average contradictory sources. Name the contradiction and what would settle it.
- Do not ask the Captain anything. Put decisions that are his in section D of the report.

## 7. What you may write

- The report: `docs/research/2026-11-27-k1-colour-system-forensic-report.md` in this repo, with its pictures in `docs/research/2026-11-27-k1-colour-system-forensic-report/`. One document. Front matter with an abstract; a changelog table at the end.
- Your working folder: `_scratch/20261127-k1-colour-forensics/` in this repo (already created for this task). Scripts, intermediate data, logs. Store large inputs once: read them in place, never copy them.
- If the harness refuses to let you write the report file, do NOT substitute a shorter answer: return the complete report text in your final message, in order, and say that the write was refused.
- Do not commit. The orchestrator commits after reading.

---

## 8. The report (required structure; keep every part)

- **A. One page for the Captain**, plain English, short bullets, pictures first: what the colour system does today on each unit, the real causes of single-colour dominance on each, what earlier work already knew, what must change, in that order. No jargon without a gloss.
- **B. Inventory of prior research**: one table. Columns: source (path, commit or memory ID), date, topic (Q1 to Q6), the claim in one line, evidence it rested on, classification (PROPOSAL / HISTORICALLY VERIFIED / SUPERSEDED), whether it is true in today's code on the Main RPL and on the S31 (file:line or "not checked" with the reason). Then the coverage reconciliation against section 5.1.
- **C. Contradictions and collisions**: every pair of sources, or source and code, that disagree; which is right and how you know; or what test would settle it.
- **D. Decisions that are the Captain's**: each with the options, the measured consequence of each, and the picture he would need. Include at least: what auto colour shift is for; palette colours only, or blends allowed; how much colour change per second is acceptable; one palette or one per edge on the Main RPL; whether Contrast should keep controlling colour as well as brightness.
- **E. Q1 to Q6**, each with: findings (with file:line and artefact paths), what earlier research got right and wrong, what is still unknown, and the recommendation with its measured basis.
- **F. The colour contract**: one proposed specification both units could implement, written as rules a host test can check. At minimum: where and how a palette is sampled; what may be done to a sampled colour; how the palette coordinate is derived from the bank; what auto colour shift moves and how fast; the anti-dominance invariant as numbers; behaviour in silence, at the first sound after silence, on a single sustained note and on dense music; limits on colour change per second; what the output stage may and may not do. For every rule: the evidence, the measure, the threshold and where the threshold came from.
- **G. Proof plan**: the smallest sequence of offline tests, then device measurements, that would prove the contract on each unit, in order, each with its pass number fixed in advance, what a failure would mean, and what needs the Captain (sound in his room; his eyes once at the end). Include what could not be proved from recordings alone.
- **H. Red team** (attack your own section F before handing it over): the strongest case that it fails. At minimum: it flickers; it loses the tie between music and colour; it breaks on a palette with dark or white stops; it breaks at Contrast 0 and at Contrast 10; it changes power draw (the Main RPL read an estimated 2.6 to 2.8 A in Bloom on the dense track at half player gain, with no limiter); it fights the automatic palette scenes; it does not survive the two-edge S31; it only works on the three test tracks; the scorer, not the light, improved. Mark each attack as survived (with the evidence) or open.
- **I. Second-order effects**: what each recommended change causes next, and after that. At minimum: every other mode that shares the stage; stored settings on units in the field; the restructure charter (behaviour changes wait for it; instruments do not); the emulator golden replays; CPU time per frame at 133 audio frames a second; what a future agent will wrongly conclude from this report and how the report prevents it.
- **J. What was not verified**, and the exact command or measurement that would verify it.
- **K. Re-run list**: every command that produced a number in the report.
- **Changelog table.**

## 9. DONE_WHEN (all must hold; say which do not)

1. The report file exists at the section 7 path with parts A to K and the changelog, or its full text is in the final message with the refusal stated.
2. Part B has a row for each of the 32 name-matched paths, a stated triage rule and count for the 251, a count for the firmware files and commits, and a disposition for every claude-mem ID and search term in section 5.5. Any shortfall is listed with the reason.
3. Each of Q1 to Q6 has every numbered sub-question answered or marked not answerable with the reason.
4. Q5.1 explains, with numbers taken from code and from the recordings, why the S31's note strengths are flat and the Main RPL's are not.
5. Every load-bearing statement carries a file:line, a commit, or an artefact path, and one of the labels [FACT], [INFERENCE], [UNVERIFIED].
6. Every candidate in Q5.4 and every rule in part F has numbers from recorded data for both units, or states which unit has none.
7. Parts H and I are present and each attack and effect is marked survived, open or accepted.
8. Part K's commands re-run from a clean shell and reproduce the numbers they are cited for. Run each once.
9. The storage footprint is reported: `python3 ~/Workspace_Management/Mac-Health/storage/ssq_storage.py footprint` (use `/opt/homebrew/opt/python@3.13/bin/python3.13`), with the fate of each line (KEEP, EXPIRE, LEAVE).

## 10. Stops, pacing and the return

- Work without stopping to report. If the run passes 30 minutes, add one dated progress line to `_scratch/20261127-k1-colour-forensics/THREAD.md` every 20 to 30 minutes and keep going. Keep rejected lines of inquiry there too, so they are not repeated.
- Stop only for: a source that contradicts the Captain's ledger picks; evidence that a unit is being written to by something else in a way that endangers it; a harness refusal you cannot work round without breaking a ban. Then return with what you have.
- Do not stop because a source is long. Do not stop at the first plausible cause: 27 Nov failed exactly that way.
- Shell traps on this Mac: use `/usr/bin/git` and `/usr/bin/grep`; `curl` and `wget` are blocked (use Python `urllib`); foreground `sleep` is blocked; Homebrew Python 3.14 cannot load `pyexpat` (matplotlib fails: use PIL with 3.14, or `/opt/homebrew/opt/python@3.13/bin/python3.13` for the standard library); zsh does not split `$VAR`.
- Final message, in this shape and nothing before it:

```text
STATUS:       VERIFIED | NOT_VERIFIED | CONTRADICTORY | BLOCKED
CLAIM:        <the answer to "why does one colour dominate, on each unit, and what stops it" in three sentences>
EVIDENCE:     <report path; scratch path>
COMMAND:      <the three re-run commands that carry the most weight>
METHOD_RISK:  <the main ways this could be wrong>
NOT_DONE:     <DONE_WHEN items that do not hold, with reasons>
NEXT:         <what the orchestrator should do first>
```

---

| Date | Author | Change |
|---|---|---|
| 2026-11-27 | agent:claude (orchestrator, session 2553cb30) | Created on the Captain's order of 27 Nov 2026 after two colour fixes were built without excavating prior research; one held on the Main RPL, one failed on the S31. |
