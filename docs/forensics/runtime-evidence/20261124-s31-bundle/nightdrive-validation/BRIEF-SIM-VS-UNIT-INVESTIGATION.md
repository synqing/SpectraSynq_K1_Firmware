---
abstract: "Execution brief, 24 Nov 2026 (~08:00 AWST). The S31 simulator does not reproduce the real S31-Zero K1: on the same music, settings and firmware the two edges show different colours and the brightness does not move together. Find the cause(s), fix the simulator path (or prove the residual is physical), re-validate against pre-registered thresholds, and report what the fault invalidates downstream. Everything needed is linked below; nothing here is a claim until you re-check it."
---

# Brief: why the S31 simulator does not match the real K1

## 0. The order
Captain, 24 Nov 2026: *"regarding the issue with the simulator accuracy to the actual K1, can you write up a comprehensive investigation, research and evaluation task for a separate agent to execute."* Before that he asked: *"use the DJI pocket 3 and record the actual K1 in action and cross check with your simulation output to validate accuracy"* and *"can we just reduce the input audio level of the simulator by 7dB? Can you check?"* (done: it did not fix it, section 3).

You are that agent. You have authority to read, build, run the simulator, run read-only and settings-restoring sessions on the bench unit, and change the simulator harness. Product firmware changes are allowed only if the root cause is a product defect, and then through the normal gate (section 8).

## 1. Definition of done
Done means **one** of these, with evidence:

- **A. The simulator matches.** On Night Drive 1:10–1:51, with auto colour shift OFF on both edges, the paired comparison (unit render trace vs simulator, section 6.4) passes the thresholds pre-registered in `PREDICTIONS.md` (this folder) on **both** edges. Then a second track from the lane also passes (`BOOM` or `SolarSystem`, see section 5.5), to show the fix is not tuned to one passage:
  - S1: brightness envelope correlation ≥ 0.70.
  - S2: lit-frame share within 15 percentage points.
  - S3: mean drive within ×2.
  - S4: hue-histogram overlap ≥ 0.60.
- **B. The remaining gap is physical and measured.** Every difference caused by the simulator itself is fixed, and what remains is shown, by a controlled experiment, to come from the input. "The input" here means speaker, room and microphone versus the clean master. The gap must be quantified per metric, and the simulator path must be improved as far as it can be without recordings.

Not done:
- Changing a threshold after seeing results.
- Fitting fudge factors (gains, hue offsets, LUTs) with no mechanism.
- Using a microphone recording as simulator input without the Captain's explicit OK (section 7).
- "Matches by eye".
- A green test you have never seen fail.

## 2. Read first, in this order
1. Global rules: `~/.claude/CLAUDE.md` (the Captain's rules: plain English, no Wi‑Fi for K1 control, evidence before claims, restore what you change, no new worktrees or clones, no push).
2. Firmware repo `AGENTS.md` / `CLAUDE.md` / `.claude/CLAUDE.md` in `/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench`.
3. This folder: `PREDICTIONS.md` (pre-registration, amendments, results), `validation-result.json`, `level-test.json`, the pictures `camera-trace-sim.png`, `level-test.png` and `real-vs-sim.png`, and `tools/`.
4. `../RESULT.md`: what the S31 bundle contains, today's flashes, the mode 18 fix and the calibration.
5. S31 truth lane: `/Volumes/SCPP-Blender/bench/video_phase/k1_face_engine/s31-truth/PREDICTIONS.md` and `results/SCORE.md`. The 23 Nov comparison was of brightness only, on mode 39. It had drops 16/18 and quiet passages 7/18, and a "compression" finding with slope 0.39–0.81 decades per decade.
6. Emulator doc: `/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench/tools/esp_emulator/README.md`. Read especially the sections on lockstep, startup ordering, the render-loop application-time seam, seeded randomness, and the `trace_novelty` / `V,` / `R,` diagnostics.
7. VP audit, which used the simulator to make product decisions: `/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench/docs/forensics/runtime-evidence/20261123-vp-audit/` (`RESULT.md`, `VP-SIM-RESULTS.md`, `HANDOVER-NEXT-AGENT.md`).

Skills to load:
- `k1-esp-emulator-replay` (first; it encodes 26 earlier emulator failures).
- `bench-hub` (before any port use).
- `firmware-c-cpp`.
- `systematic-debugging`.
- `instrument-not-captain-eyes`.
- The repo skills `k1-colour-truth` and `k1-measurement-discipline` (in the repo's `.claude/skills/`).
- `plain-english-work-summaries` and `ship-path-required` (reporting).

## 3. What is already measured (24 Nov 2026) — re-check, don't trust

All runs below used Night Drive (Audavista "Melodic Techno Mix 2026 Night Drive #010"), master sha256 `07ffe74e…`, section 70–111 s, and the Captain's locked-in look unless stated. That look is:
- upper edge (primary): mode 18, palette 35 `K1_Chameleon_Flare`;
- lower edge (secondary): mode 37, palette 40 `K1_Naberius_Gold`;
- edge mixer: triadic, strength 0.75, spread 55, OKLab, masked, one-sided;
- `look=2`.

| What | Number | Where |
|---|---|---|
| Unit render trace (colour shift OFF) | 1,950 frames, CRC OK, **200.1 frames/s**, every 4th frame | `unit-noshift/serial.log` |
| Simulator frame rate | **133.3 frames/s** (one frame per 96-sample audio hop, lockstep) | emulator README; `sim/.../chunks/*/frames.npz` |
| Level the unit heard vs simulator feed | 9.72 vs 22.77 counts RMS (`[AP] raw_i16_rms`, 39 readings) = **−7.4 dB** | `validation-result.json` |
| Best playback delay (Bluetooth speaker) | 0.55–0.75 s | same |
| Unit vs simulator, upper edge | brightness corr **−0.21**, hue overlap **0.19**, mean drive 1.54 vs 3.83 | same |
| Unit vs simulator, lower edge | brightness corr **0.24**, hue overlap **0.00**, mean drive 2.97 vs 2.10 | same |
| Simulator at −7.4 dB (`--gain-scale 0.4269`) | unchanged: hue 0.19 / 0.00, corr −0.28 / 0.28 | `level-test.json` |
| Same, edge mixer off (`edge_enabled=false`) | unchanged: hue 0.19 / 0.00 | same |
| Any single colour-channel swap | none fixes both edges (best: upper R↔G 0.39, lower R↔B 0.53) | session log; method in `tools/lvl.py` |
| Colours vs the selected palette (hue overlap) | unit 0.40 (upper, pal 35) / 0.25 (lower, pal 40); **simulator 0.30 / 0.00**. The palette the simulator's lower edge most resembles is 12 (`es_landscape_64`) | `tools/lvl.py` tail |
| Camera vs unit's own trace | same colour families and centre-out shapes by eye; lit-width corr 0.53 (top/upper), 0.63 (bottom/lower); cross-edge 0.11–0.18. The diffuser panel blends the strips, so this was below the pre-registered 0.85 | `validation-result.json`, `camera-trace-sim.png` |
| Earlier camera-only run, colour shift ON | colours differ between real and simulator | `unit-camera-only/`, `real-vs-sim.png` |

The plain reading: the real strip shows what the firmware sends (camera ≈ trace). The **simulator renders different colours from the same settings**, and on the lower edge those colours are not even in palette 40. Input level and the edge mixer are ruled out as the colour cause. Brightness timing also disagrees; that may be a second, separate cause.

## 4. Hypotheses, ranked, each with the cheapest decisive test

**H1 — the colour "look" differs (prime suspect).**
- `settings.json` sends `look=2`. `look` (`serial_typed_dispatch.cpp:1206`) calls `k1_look_publish(n)`. If the slot is empty it prints `LOOK: empty` / Bad command.
- Looks are K1LT files on LittleFS (`visual/k1_look_file.h`) or compiled WS2812 tables (`visual/k1_look_ws2812*.h`, `K1_LOOK_LIB_WS2812_V1`). They are applied at output (`visual/led_utilities.h:733,745`, `k1_look_ws2812_apply_u8`).
- The unit has its file system. The emulator may not, or may have different contents.
- Tests:
  - (a) Does the emulator's `uart.txt` show a reply to `look=2`? It currently shows only `EMU_CMD` echoes; command replies may be silent.
  - (b) Send `:look_status` on the unit and as a simulator command at hop ≥ 50, and compare.
  - (c) Read where the rtrace tap sits relative to the look stage and to anything guarded by `K1_EMU_SKIP_EMIT`.

**H2 — the simulator's effective state is not the unit's.**
- The simulator applies the 41 commands at hop 0, after the startup animation (README "Startup ordering").
- The unit boots from files:
  - `/CONFIG_IM69_40103.BIN`
  - `/SHOW_STATE_V1.BIN` (95 B)
  - `/cal_profile_im69d.bin`
- Decoded snapshots: `s31-truth/sessions/settings-snapshot-locked-20261124-{primary,show}.json`. The raw file system is `settings-snapshot-locked-20261124-littlefs.bin`.
- Known routing traps from the VP audit: `palette_mode` goes to the secondary edge when `secondaryMode` is on, and the `secondary_control` order matters (`VP-CONTROL-MAP.md`).
- Tests:
  - (a) Append read-back commands to the simulator list with `--extra` at a later hop if the tool allows, or extend it to schedule commands at hop N. Candidates: `secondary_status`, `look_status`, `get_mode`, an edge-mixer status command (find its name in `serial/serial_typed_cmd_table.def`), and the palette and incandescent getters.
  - (b) Diff that against the same read-back on the unit.
  - (c) Best fidelity: boot the emulator with the unit's own LittleFS snapshot, if esp-emu can take a file-system image (check `tools/esp_emulator/run.py`, `emu_blob.py`). Then its start state is the unit's by construction.

**H3 — build differences.**
- Unit env: `k1_s31_zero_bench_trace2` (extends `k1_s31_zero_bench_ws2812` + `-DK1_RTRACE_DUAL_WS2812_V1`).
- Simulator env: `k1_s31_zero_bench_emu`, which adds:
  - `-DK1_EMU_FIXTURE`, `-DK1_EMU_SKIP_EMIT`, `-DK1_EMU_UART0`, `-DK1_EMU_FE_MIC_ONLY`;
  - `-include k1_emu_clock_force.h`.
- Unit firmware is `f5aae42c`. The simulator ran `b3bd5fba`, a docs-only commit after `f5aae42c`; verify the source is identical.
- Test: grep every `#if`/`#ifdef` on those five symbols in the render, colour, look, incandescent and limiter paths, and list what the simulator skips or substitutes. `K1_EMU_FE_MIC_ONLY` also bears on AFE2 (`k1_afe=on`, microphone only, `how=` exposure). Is AFE2 metering active in the simulator?

**H4 — frame rate and pacing.**
- The unit renders free-running at about 200 frames/s; the simulator shows each hop once (133.3/s).
- Anything stepped per frame rather than per unit time will differ: fades, the mode 37 latched palette step, edge mixer smoothing, temporal dithering.
- Test: read mode 18 (`effects/light_mode_waveform_tempo.cpp`), mode 37 (`effects/light_mode_wfhyb_k1_variants.cpp`, `wfhyb_k1_step`), the edge mixer (`director/k1_edgemixer.cpp`) and palette phase for per-frame state. Then predict the size of the effect before measuring it.

**H5 — input differences (physical).**
- Speaker + room + microphone vs the clean master: −7.4 dB, plus the compression measured on 23 Nov.
- The unit has a measured noise profile (calibrated this morning, SSL 65); the simulator starts at SSL 120 unless sent `sweet_spot_min=65`.
- In palette mode the colour position follows the chromagram, so a different spectrum can move colour *within* the palette. It cannot by itself produce colours that are not in the palette (H1/H2 first).
- Test only after H1–H4: section 7.

**H6 — capture/decode.**
- Both decoders read rgb16hex as R16 G16 B16 big-endian, /257: `s31-truth/tools/score_vp_unit.py:load` and `sim_s31_long.py:frames_of`.
- Mostly ruled out; recheck only if H1–H3 come back clean.

## 5. Systems, paths and how to drive them

### 5.1 Firmware
- Repo: `/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench`. This is an existing worktree of `/Users/spectrasynq/SpectraSynq_K1_Firmware`; work on a branch here and never create another worktree.
- Branch `integrate/fe-s31-bundle-20261124`. Local `lane/k1-fe-release` points to the same head (fast-forwarded 24 Nov; was `dbeb95cf`). Nothing is pushed: GitHub `synqing/SpectraSynq_K1_Firmware` is **public**.
- Key commits:
  - `daba2029`: merge of the release line into the S31 line.
  - `b17a783a`, `835326ca`: replay-provenance tools.
  - `f5aae42c`: mode 18 DEF-003 fix (`K1_M18_LIVE_SCROLL_V1` in `env:k1_fe`).
  - `b3bd5fba`, `4d2449d8`, `acba4ee3`: docs.
- Build:
  - S31: `touch targets/esp32s31/CMakeLists.txt && bash targets/esp32s31/build.sh <env>`. Run the touch first, or platformio.ini flag changes are missed. ESP-IDF 6.1.1 at `~/esp/esp-idf-v6.1`.
  - S3: `pio run -e k1_fe`.
- Flash, only if needed: `REPO=$PWD bash docs/forensics/runtime-evidence/20261117-s31-qualify/tools/flash_s31z.sh <env> <log>`. It checks the MAC, writes the app only and leaves settings alone. After any flash, update `docs/hardware/device-build-registry.md`.
- Commit gate: `scripts/hooks/pre-commit` runs full pytest plus `pio run -e k1_hardware`. Its `python3` needs pytest + numpy + pyserial; Homebrew 3.14 has them. Put a wrapper first on PATH:
  - `printf '#!/bin/sh\nexec /opt/homebrew/opt/python@3.14/bin/python3.14 "$@"\n' > <dir>/python3`
  - Then `PATH=<dir>:$PATH git commit …`.
  - `git cherry-pick` skips the gate, so run the tests yourself.
  - Use `/usr/bin/git` (the default `git` is a reformatting wrapper).

### 5.2 Bench unit
- S31-Zero bench, MAC `1c:29:04:d0:af:fa`, port `/dev/cu.usbmodem12401` (the name drifts; the MAC is the truth).
- Image `f5aae42c` / `k1_s31_zero_bench_trace2`.
- Microphone calibrated 24 Nov: SSL 65, `cal_source=persisted_profile`.
- Two WS2812 strips light a diffuser panel: upper strip = edge A = primary, lower strip = edge B = secondary.
- Session runner: `docs/forensics/runtime-evidence/20261117-s31-qualify/tools/sess.py --plan plan.json --out <fresh dir> [--sounds <dir>] [--no-serial]`. Plans hold commands, `play`, `mark`, `wait_for` and an optional `camera` block. Copy the plans in this folder (`unit-noshift/plan.json` is the full template: camera + trace + level).
- Render trace:
  - `:rtrace_arm=SECONDS,EVERY` (capacity 2,000 frames).
  - Then `:rtrace_status=1`, `:ap_stream=off`, `:rtrace_dump=1`, wait for `[RTRACE-END]`, `:ap_stream=on`.
  - Sending `ap_stream=off` before the dump is what made the CRC pass today; earlier dumps without it failed.
  - Decode with `s31-truth/tools/score_vp_unit.py:load`.
- Level: `[AP] … raw_i16_rms=` about once a second (the lane's measure, `s31-truth/tools/make_feed_level.py`).
- **Restore after every session that changes a persisting setting:**
  - `cd s31-truth && python3.14 tools/restore_startup.py set; … restart; … verify`. It must print `primary_all_equal: true, secondary_all_equal: true`.
  - Before each run, move the old `sessions/startup-set|startup-verify` folders aside (the tool refuses existing folders).
  - Persisting settings include `auto_color_shift`, `palette_index`, `look` and `sweet_spot_min`.

### 5.3 Camera and sound
- DJI Osmo Pocket 3 (UVC device `OsmoPocket3`) through `/Users/spectrasynq/Documents/ChatGPT/Tools/evidence/20261122-193000-claude-resume/camrec` (ffmpeg receives no frames from this camera; camrec does).
- Plan camera block: `{"device":"OsmoPocket3","recorder":<camrec>,"crop":[652,1268],"quality":0.6}`. That gives about 25 frames/s.
- In the cropped frame:
  - upper strip band rows 245–262;
  - lower strip band rows 366–382;
  - columns 112–915.
- The camera picks its own exposure, so compare colour and shape, not absolute brightness.
- Sound: `s31-truth/inputs/playback/NightDrive_070-111s.wav` (cut from the registered master). Output device is Bose Mini II SoundLink at macOS volume **50**. The volume drifted to 44 twice today, so set and read it back (`osascript -e 'set volume output volume 50'`).

### 5.4 Simulator
- esp-emu: `/Users/spectrasynq/Workspace_Management/Software/SpectraSynq-ESP-Emulator/tools/esp-emu-pin/bin/esp-emu` (set `K1_ESP_EMU`).
- Lane runner: `s31-truth/tools/sim_s31_long.py --track NightDrive --out sim/<fresh> [--only-chunk K] [--extra "cmd=v;cmd=v"] [--gain-scale x]`.
  - Each chunk is 2,000 hops, replayed from boot, and takes about 250–290 s of wall time. Chunks 4–7 cover 59–119 s.
  - Frames are `chunks/cKK/frames.npz` (A, B, hop, generation, mode, ms); time = (hop+1) × 7.5 ms.
- `--extra` and `--gain-scale` were added today. A scaled input must have its PCM sha registered under the master in `s31-truth/tools/audio_sources.json`; 0.4269 is registered.
- **`sim_s31.py` and `run_sims.py` no longer run** against the repo's `run.py` since `b17a783a`/`835326ca` (new provenance gate). Fix them or keep using `sim_s31_long.py`, and record which you did.
- Night Drive lives in `manifest-extra.json` / `tools/sources-extra.json`. Do NOT add tracks to `manifest.json`: `run_truth.py` would schedule real-unit sessions for them.
- Existing outputs:
  - `sim/night-drive-000-208s/` (whole track, default level, colour shift on; given to the face lane);
  - `sim/night-drive-noshift-ssl65-c4..c7`;
  - `sim/nd-lvl-7db-c4..c7`;
  - `sim/nd-lvl-7db-noedge-c4..c7`;
  - `sim/night-drive-shift-off-c5`, `-c10`.
- Emulator build: `bash targets/esp32s31/build.sh k1_s31_zero_bench_emu`. The build folder is shared, so record the `EMU_BUILD git=` line of every run.

### 5.5 Analysis scripts (this folder, `tools/`; written 24 Nov; absolute paths inside, adjust)
- `validate.py`: level gate, camera vs trace (C1), unit vs simulator (S1–S4), three-way picture.
- `lvl.py`: compares several simulator variants with the unit, tests channel permutations, checks colours against palettes (parses `visual/Palettes.cpp`/`.h`; palette index is 0-based in `gGradientPalettes`).
- `camload.py`, `camsim.py`: decode camera, find bands, camera vs simulator.
- `hue_onoff.py`, `pair.py`, `m18travel.py`: colour-shift on/off and mode 18 travel.
- `pairs.py`, `film.py`: the palette-pairing study.
- Lane tools: `s31-truth/tools/score.py`, `analyze.py`, `run_vp.py` (paired one-variable simulator runs), `make_feed_level.py`, `restore_startup.py`, `decode_settings.py`.

### 5.6 History
- claude-mem: one term per search, then timeline, then `get_observations`. Useful 24 Nov observations: #136125–#136140 (firmware audit), #136135 (VP fix lane), #132374/#132387 (colour shift).
- deja covers history only to 10 Nov.
- 23 Nov truth lane: `s31-truth/PREDICTIONS.md`, `results/SCORE.md`, `results/real.json`, `sim.json`, `levels.json`.
- 17 Nov S31 qualification: `docs/forensics/runtime-evidence/20261117-s31-qualify/` (cross-chip S3 vs S31 replay matched 27 of 28 cases; camera vs trace 0.92 on that rig).
- Defect DEF-003: `docs/defects/DEF-003-mode18-scroll-halts-under-latched-silence.md`.

## 6. Method (in order; stop and reassess after each)
1. **Pre-register.** Append your hypotheses and the exact pass/fail of each test to `PREDICTIONS.md` under a dated heading **before** running anything.
2. **Code reading first (no runs).** For H1, H3 and H6, map the colour path from effect output to the rtrace tap: effect → palette → edge mixer → look → incandescent → limiter/brightness → tap → emit. Note what each emulator flag changes. Write the map down.
3. **Simulator state read-back** (H1/H2). Make the simulator print its effective state after boot and after the 41 commands, and diff it against the unit's read-back. One run each.
4. **Fix the state difference.** Prefer the unit's own LittleFS image, or the correct command order, or the missing look file, in the harness. Re-run chunks c04–c07 with colour shift off and `sweet_spot_min=65`. Score with `tools/validate.py` (unit `unit-noshift/`).
5. **If colours now match but brightness does not**, work H4 then H5. For H4, quantify per-frame-stepped behaviour. For H5, see section 7.
6. **Second track** to guard against overfitting: run one lane track on the unit (camera + trace) and in the simulator, both with the corrected path. Use `s31-truth/inputs/playback/BOOM.wav` or `SolarSystem.wav`; they are in `manifest.json` and their master/PCM are registered.
7. **Downstream impact** (second-order; required):
   - (a) Do the VP-audit simulator proofs (`run_vp.py`, decisions D1–D7) still hold with the corrected simulator? Re-run their score if the state difference touches palette, edge-mixer or look behaviour.
   - (b) Re-generate the Night Drive LED values for the face-render lane if the fix changes them. Update `sim/night-drive-000-208s/HANDOVER-NIGHT-DRIVE.md` and its copy at `/Users/spectrasynq/content-production-pipeline/blender/_scratch/20261124-k1-desk-film-face/S31-LED-HANDOVER.md`.
   - (c) Say whether the 23 Nov `SCORE.md` (mode 39 brightness) is affected.
   - (d) The palette-pairing study (`../palette-pairs/`) was filmed on the real unit, so it does not depend on the simulator.

## 7. The microphone-recording question (needs the Captain)
The cleanest test of H5 is to record what the unit's own microphone hears, at the same time as its LEDs, then feed exactly that PCM to the simulator. If the simulator then matches the trace almost frame for frame, every remaining gap is acoustic.

The lane forbids microphone recordings as simulator input (provenance gate, `tools/esp_emulator/audio_provenance.py`; quarantine; the Captain rejected room audio on 21 Nov). However, `audio_sources.json` has a `k1_microphone_captures` class; read what the gate allows for it. Ask the Captain one yes/no question before using it, and keep any such run labelled as a diagnostic, never as a look judgement. He was asked this on 24 Nov and has not answered.

## 8. Hard limits
- No Wi‑Fi for anything that controls the K1; USB serial or BLE‑MIDI only.
- Pin the port by MAC. If `/dev/cu.usbmodem12401` is busy, check `lsof`; Cursor (PID 10610 this morning) sometimes holds `/dev/tty.usbmodem12401`. Do not close another app's session: wait and retry, or run camera-only (`--no-serial`).
- Restore the Captain's settings after every unit session (5.2) and prove it with `verify`.
- No flashing unless the fix needs it. If you flash, use `flash_s31z.sh`, read back the `BUILD:` line, update the registry and verify the settings.
- Firmware changes go on `integrate/fe-s31-bundle-20261124` through the commit gate. Harness or simulator-only fixes are preferred. Do not push. Do not create a worktree or clone.
- One real test per change. No planted faults, no mutation testing, no repeated full-suite runs to "prove" a check.
- Storage: working files in your own dated `_scratch` folder. Evidence goes in this folder or a sibling. State the fate of every file you made (`python3 ~/Workspace_Management/Mac-Health/storage/ssq_storage.py footprint`).

## 9. Deliverables
1. `RESULT-SIM-VS-UNIT.md` in this folder, plain English first, containing:
   - root cause(s) with file:line and evidence;
   - what you changed and in which commits;
   - the re-validation numbers against S1–S4 on both edges, both tracks;
   - the downstream-impact answers (6.7);
   - storage fates and a changelog.
2. One picture, opened on the Captain's screen: camera | unit trace | simulator, both edges, time downward, corrected simulator.
3. Updated face-lane LED values and handover, if changed.
4. Report to the Captain: a few short bullets, no jargon. State what was wrong, what is fixed, and whether the simulator can now be trusted for colour and for brightness. Questions only where he must decide.

## 10. Traps already hit (save yourself the time)
- `:prsm_exit` is "Bad command" on this image; drop it.
- At low playback volume the unit's silence flag latches (thresholds `rms_raw` 0.04 / 0.08; DEF-003), and the colour-shift drive parks on it. Check `silence=` in `[AP]` lines before reading any colour-motion result.
- Live-microphone hue histograms on the unit are not proof on their own (VP-audit handover). Pair them with a simulator run, or use the trace.
- The emulator prints `EMU_CMD` for each command but no reply. You cannot tell from its log whether a command took.
- The emulator seeds `random_float()` (xorshift 0x9E3779B9); the unit uses `esp_random()`. Anything random will differ unless it is turned off.
- The Bose speaker adds about 0.35–0.75 s delay; fit one lag per run, within ±1.5 s.
- Python: `/opt/homebrew/bin/python3.14` for the lane tools (numpy, pyserial, PIL). Homebrew 3.13 lacks pytest; the PlatformIO Python lacks numpy.

## Changelog
| Date | Author | Change |
|---|---|---|
| 2026-11-24 | agent:claude (S31 bundle session) | Created on the Captain's order. |

## Update, 24 Nov 2026 ~10:40 AWST — microphone recording now exists and is approved
- Captain, verbatim: *"I was never aware that you were able to record and keep the K1's im69d130 output. If that is so, that is approved and I personally want to hear what the mic actually hears as well"*. Section 7's question is answered: **approved**.
- New bench image `k1_s31_zero_bench_miccap` (commits `c2037d09` + the parser fix after it): `:mic_arm=SECONDS`, `:mic_status`, `:mic_dump=1` record `im69d_samples_i16` straight after the PDM read, before any gain — the exact buffer the emulator fixture fills. Decoder: `tools/mic_decode.py` (CRC-checked; writes `mic-raw.wav` for the simulator and `mic-listen.wav`, gain only, for listening).
- First recording: `unit-mic2/` — Night Drive 70-111 s, colour shift off, palette pair A (the Captain chose pair A: upper 32 Blue_Cyan_Yellow, lower 9 es_pinksplash_07; `s31-truth/settings.json` updated), mic 44.0 s CRC OK, RMS 9.74 counts (matches `[AP] raw_i16_rms` 9.72), peak 56 counts; two-edge trace 1,803 frames recorded in the same run. No camera in this run (the Pocket 3 returned 0 frames).
- So section 6 step 5 / H5 can now be run directly: feed `unit-mic2/mic-raw.wav` (12.8 kHz s16) to the simulator with the same settings and compare against `unit-mic2`'s trace. The simulator settings must now use pair A (32/9), the unit's current look.
