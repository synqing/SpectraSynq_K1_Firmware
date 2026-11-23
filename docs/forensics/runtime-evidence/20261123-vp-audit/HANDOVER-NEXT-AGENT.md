---
abstract: "Handover and execution brief, 23 Nov 2026: visual-pipeline control audit on the S31-Zero bench (k1_s31_zero_bench_trace2). The code audit is done and nothing is fixed. Next: prove each defect on the board with the two-edge render trace, then fix, build, flash and re-capture. Starts with the skills to load; ends with known pitfalls."
---

# Visual-pipeline controls: handover brief for the next agent

## Update, 24 Nov 2026 02:4x AWST: all decisions done; read `RESULT.md` first

D1, D3 and D7 are decided and built in (`91c8e4b0`, `e91e44f0`); the unit runs `e91e44f0` with the Captain's locked-in settings (`s31-truth/settings.json` schema 2 and `sessions/settings-snapshot-locked-20261124-*`). Restore and verify against those, never the 23 Nov list. Still open: D10 (queued presets undoing commands), D11 (smart-director autonomy), the S3 port (needs the Captain's go; include a one-time reset of saved prism 1.0 from old firmware). Cursor's serial monitor may hold the unit's port (`lsof -n | grep usbmodem`); do not close another app's session.

## Update, 24 Nov 2026 (VP fix lane): seven fixes done

The plain bugs and the prism decision are fixed (commit `d776ea8d`), proved by paired simulator runs and confirmed on the S31-Zero unit, which now runs that image; the Captain's saved files are byte-identical to handover. Plan: `FIX-PLAN.md`. Result, open decisions and ship path: `RESULT.md`. Decision pictures: https://claude.ai/artifact/DjgzVsraEuYp85ECKgvufJ. Prototypes for D1 and D7 (simulator only): branch `wip/vp-proto-20261123`. Not done: D10, D11, the D1/D7/D3 decisions (waiting for the Captain). Pitfall found: `targets/esp32s31/build.sh` does not pick up a `platformio.ini` flag change until CMake reconfigures (touch `targets/esp32s31/CMakeLists.txt`). Opening the port did not restart the chip in these sessions.

## Update, 23 Nov 2026 (orchestrating session): read this before the plan below

Paired simulator runs already tested most of the audit's claims. Read `VP-SIM-RESULTS.md` in this folder first.
- **Do not prove defects on the unit with live-microphone hue histograms.** Use the paired S31 simulator runs:
  `/Volumes/SCPP-Blender/bench/video_phase/k1_face_engine/s31-truth/tools/run_vp.py` (one setting changed per run,
  byte-exact, set `K1_ESP_EMU` to the pinned esp-emu). Confirm on the unit only what the simulator cannot show.
- **Shown in the simulator:** D2 (both halves), D4, D6 (routing), lower-edge mood/chroma/saturation dead, upper-edge
  mood leaking into the lower edge, chroma and saturation dead in Bloom Response.
- **D1 measured on boot palette 40 too:** no two edge modes give identical light, but some pairs are close (triadic/tetradic differ by a mean 0.14 of 255 on the lower edge; veil differs most). Read §4a's D1 recommendation against these numbers (`VP-SIM-RESULTS.md`), and test any D1 change with the same paired runs (`run_vp.py`, groups `edge-*`, `pal-edge-*`, `p40-edge-*`).
- **Not reproduced:** D1 on the Captain's palettes 42/36 (all six edge modes differ from each other, palette on and
  off); D9's "Bloom ignores mood" (mood changes every frame).
- **D3 settled on the unit for the lower edge:** after a restart it kept palette 36, not the lock's 40. The saved
  show file wins.
- **`:show_state` answers "Bad command" on this image** although it is in the command table. Use
  `:secondary_status`; there is no readback of the upper edge's palette mode.
- **The unit holds the Captain's saved settings** (snapshot and restore record:
  `k1_face_engine/s31-truth/settings.json`, `results/startup-verify.json`). Any unit test changes them: finish with
  `s31-truth/tools/restore_startup.py set`, `restart`, `verify`.
- Picture page of every paired run: `k1_face_engine/s31-truth/vp-audit/page/index.html`.

## 1. Load these first, in this order

Load every skill the Captain named for this lane. Each line says what the skill is for here.

| # | Invoke | Why |
|---|---|---|
| 1 | `/context-stack` | Loads global rules, the repo's `AGENTS.md` / `CLAUDE.md` / `AGENT_OS.md`, `.claude/CLAUDE.md`, `progress.md`, `docs/spec-index.md` and the registry, in that order, before acting. |
| 2 | `/firmware-c-cpp` | Master router for K1 C/C++ work. It sends you to the ESP32 references and the repo `AGENTS.md`. |
| 3 | `/firmware-profiling` | Needed when a fix touches the render loop or the per-pixel edge code: measure frame time before and after. |
| 4 | `/superpowers:writing-plans` | Write the fix plan as a file before editing code. Keep every task in section 5 in full; plans are never compressed (Captain's mandate). |
| 5 | `/thinking-red-team` | Attack each fix before flashing: what else reads this variable? What does the restart order do to it? |
| 6 | `/thinking-second-order` | Several "fixes" change shipping behaviour, for example lifting the palette lock or unblocking prism. Think through what each one causes downstream. |
| 7 | `/thinking-map-territory` | The audit is a map. The board is the territory. Every finding stays "code says" until a trace confirms it. |
| 8 | `/context-engineering-router` | Only if you split work across subagents, or the session starts losing context. |
| 9 | `/workflows` | **Not in the skill list under this name.** The closest are `spectrasynq-workflow` (start or resume governed engineering work) and `workflow-authoring` (Workflow tool scripts only). Use `spectrasynq-workflow`. Do not guess another name. |

Also required by repo and global rules for this kind of work:
- `bench-hub`: before any flash, monitor or port use on the S31.
- `instrument-not-captain-eyes`: score the LED capture. Never ask the Captain to look at the plate.
- `k1-firmware-change-gate`: before editing firmware.
- `k1-colour-truth`: palette and colour investigation.
- `k1-measurement-discipline`: before any capture or A/B verdict.
- `sensorybridge-doctrine`: repo `.claude/CLAUDE.md` requires it for visual-pipeline changes.
- `esp32-render-path-safety`: no heap use in the render loop.
- `systematic-debugging`: root cause before fixing.
- `ship-path-required`, `plain-english-work-summaries`, `no-reapprove-already-given`: reporting rules.

Tools:
- Bash with `/usr/bin/git` and `/usr/bin/grep`.
- Read and Edit for source.
- The context-mode tools for large outputs.
- `deja` `context_search` for past sessions (history up to 10 Nov 2026 only).
- No browser or Wi-Fi tooling: Wi-Fi is banned for K1 control. BLE-MIDI or USB serial only.

## 2. Objective

The Captain reports that several visual-pipeline controls do not load or take effect:
- edge spatial;
- edge on/off;
- the EdgeMixer colour modes: analogous, complementary, split, veil, triadic, tetradic;
- palette mode on/off;
- prism count;
- each light-show mode's master controls: photons, chroma, mood, saturation, square_iter (contrast), mirror, reverse, base coat.

He suspects the cause is the order in which these settings are stored, overridden and read.

The job:
1. Prove each defect on the S31 bench using the two-edge render trace.
2. Fix the confirmed ones without breaking anything else.
3. Build, flash to the S31 bench, and confirm each fix with a new trace.
4. Report in plain English with the ship path.

## 3. Where things stand

**Status:**
- Done: a read-only code audit.
- Not done: no fix, no build, no flash, no device test from this lane.
- Audit report: `docs/forensics/runtime-evidence/20261123-vp-audit/VP-CONTROL-MAP.md`, in this folder. Read it in full. It holds the per-control map, the render-path diagram, the boot order, the defect list with file:line, and one proposed device test per defect.
- Both files in this folder are uncommitted.

**Source and target:**
- Repo: `/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench`. This is a git worktree that already exists. Work on a branch inside it; never create another worktree or clone.
- Branch: `lane/k1-s31-bloom-truth`, HEAD `ea876e89`. The firmware content is merge `c011fe26`, unchanged to HEAD (checked).
- Env: `k1_s31_zero_bench_trace2`. It extends `k1_s31_zero_bench_ws2812`, then `k1_fe_bench_b489`, `k1_fe`, `k1_main_rpl_im69d` and `k1_hardware`.
- **The S31 is built by `targets/esp32s31/build.sh <env>` (ESP-IDF 6.1), never PlatformIO.** Resolved flags are in `targets/esp32s31/build/k1_s31_zero_bench_trace2/k1_profile.cmake`.
- Board: S31-Zero bench, MAC `1c:29:04:d0:af:fa`. The port name drifts (`/dev/cu.usbmodem12401` or `112401`); the MAC is the truth.
- Flash script: `docs/forensics/runtime-evidence/20261117-s31-qualify/tools/flash_s31z.sh` (esptool `--no-stub`, `--after watchdog-reset`).
- Registry rows: `docs/hardware/device-build-registry.md:34` and `:222`. Update the deployed-state row after every flash.

**Code facts that steer the work** (detail and line numbers are in the audit):
- Compiled in:
  - `K1_EDGE_PALETTE_HONOUR_V1`: the edge mixer shifts palette position, not hue, while palette mode is on.
  - `K1_FE_BLOOM_PITCH_PULSE`: the FE Bloom motion path.
  - The single-wire 8-bit output path.
- Not compiled:
  - `K1_STM`, `K1_EFFECT_FRAMEWORK_V1`, Lever-2/WS2816, `K1_TUNABLE_REGISTRY_V1` (no `:tune`), and all `network/` code.
  - The control facade is compiled but nothing calls it.
  - Encoders are off.
- Boot order:
  1. `load_config()`.
  2. The palette lock: palette 40, palette mode on for both edges (`bridge_fs.h:443`).
  3. `k1_show_state_load()` (`bridge_fs.h:737`), which rewrites all 15 fields per edge plus the edge settings and the secondary-enable flag. The saved show therefore wins over the lock.
- What survives a restart:
  - Primary settings: the CONFIG save, except palette index and mode, which the lock and the show file overwrite.
  - Secondary and edge settings: `save_show` only.
  - `secondary_control`, the `VP_FIX_*` flags and the smart director: never saved.

## 4. Ranked defects to prove, then fix

Numbering matches the audit's §4.
1. **D1.** Edge colour modes collapse while palette mode is on, and palette mode is forced on at boot (`k1_edgemixer.cpp:965-1040`, `:1134-1145`, `:1192-1200`).
2. **D2.** `edge_mode=<colour>` does not re-enable the mixer (`serial_cmd_handlers.cpp:1168-1182`; the `G` hotkey at `serial_menu.cpp:344` does). `smart_scene=off/assist` sets strength to 0 (`serial_menu.cpp:1081`, `:1094`).
3. **D3.** The saved show overrides the boot palette lock. Edge and secondary settings are RAM-only unless `save_show` is run.
4. **D4.** Prism is blocked by `VP_FIX_PRISM_DEFAULT_OFF` (`globals.h:669`). It defaults to true, is never saved, and is checked at `.ino:599`, `:1812`, `:1875` and `light_mode_bloom.cpp:47`.
5. **D5.** The prepared-show receiver swallows the hotkey `P` (`k1_prsm.cpp:123-130`). A non-text byte, or `P`,`R`,x typed within 200 ms, locks out every command until `:prsm_exit` (`k1_prsm_rx.cpp:158-176`).
6. **D6.** Palette commands route unevenly:
   - `palette_mode` goes to the secondary edge when `secondaryMode` is on (`serial_cmd_handlers.cpp:161-181`).
   - `palette_index` forces primary palette on (`:183-195`).
   - `secondary_palette_index` does not turn secondary palette on (`:1667`).
7. **D7.** The lower edge is not fully independent:
   - `SQUARE_ITER` has no secondary value (`render_params.cpp:42-58`).
   - `chroma_val` and `chromatic_mode` come from `CONFIG.CHROMA` only (`knobs.h:58-64`).
   - Secondary prism uses the primary saturation (`.ino:1880`).
   - Secondary base coat is off while `VP_FIX_SECONDARY_CLEAN` is set (`led_utilities.h:3344`).
8. **D8.** `palette_chroma_colour_with_offset` ignores its `chroma` argument (`lightshow_modes.h:408`).
9. **D9.** On FE motion, Bloom ignores mood, saturation, chroma and prism. Turning mirror off swaps the renderer instead of un-mirroring (`light_mode_bloom.cpp:27-57`, `:175`).
10. **D10.** When a queued preset lands, all 15 fields are rewritten from the queue-time copy (`k1_effect_queue.cpp:206-210`, `:294`).
11. **D11.** Under smart-director autonomy, the primary edge mixer checks `CONFIG.PALETTE_MODE_ENABLED` instead of what the effect rendered with.
12. **D12.** The primary edge pass only runs when the secondary edge is enabled (`.ino:1837` encloses `:1925-1931`).

## 4a. Captain's decisions, 23 Nov 2026 (binding; quoted where he gave words)

**D1: edge colour modes under a palette.**

Captain: "the whole objective of hue rotation and all 'automatic' colour shifting functions is to produce a high level of visual novelty such that the K1's visual output never becomes stale or predictable." He asked for the auditing agent's recommendation.

Two rules collide here. Bring this to him:
- The frozen colour contract (Captain, 19 Aug 2026; `director/k1_edgemixer.h:6-17`): the EdgeMixer must not invent hues outside the palette while a palette owns the colour.
- His novelty goal above.

The recommendation is a **PROPOSAL, NOT APPROVED**. It keeps the contract and makes the modes give real novelty:
1. **Find the pixel's true place in the palette.**
   - Replace the coarse hue-to-palette-position table: on palette 40 it fills only 12 of 64 bins (`k1_palette_edge_bridge.cpp:57-121`).
   - Use instead a nearest-colour search over the palette after brightness is normalised (128 samples). That gives each pixel its true palette position.
2. **Make each mode a fixed, distinct distance along the palette.**
   - Complementary is 0.5 of the palette, triadic 1/3, tetradic 1/4, split 5/12, and analogous is the spread as a fraction.
   - Apply these as edge-to-edge gaps, so SPLIT does not halve them into look-alikes.
3. **Keep the relation moving.**
   - Drift the palette offset slowly with the existing auto colour-shift phase. Small steps on strong beats are optional.
   - This keeps the two edges' relationship changing over time rather than fixed.

If he wants true hue rotation that is allowed to leave the palette, he must lift or amend the 19 Aug contract himself. Show both options as before/after LED captures, scored from the trace.

**D3: boot palette lock against the saved show.**

Captain: this "will depend entirely on the outcome of the identified and resolved ranked defects." Do not change the lock or the boot order first.
1. Fix and prove the plain bugs (D2, D5, D6, D10, D12) and the decided items below.
2. Re-run the D3 restart test.
3. Then present the lock question again, with that evidence.

**D4: prism.**

Captain: "Negative. PRISM mode does not stay on by default, however, the startup configuration just so happens to use it."
- Prism must be off in the compiled defaults.
- A prism count that the Captain saved (in the CONFIG blob or the show file) must take effect at startup.
- What blocks it is `VP_FIX_PRISM_DEFAULT_OFF = true` (`globals.h:669`), which silently overrides any saved prism count.

Implementation direction:
1. Read the Captain's as-found settings snapshot first to see the saved prism values: `k1_face_engine/s31-truth/sessions/settings-snapshot-asfound-littlefs.bin`, named in registry row 222. Also read the live `:show_state` and `:dump`.
2. Stop the flag from overriding a user-set prism count.
3. Make "off by default" come from the compiled prism count, not from a hidden switch. `CONFIG_DEFAULTS.PRISM_COUNT` is 1.0 at `system/globals_config.cpp:90`, and `SECONDARY_PRISM_COUNT` is 1.0 at `globals.h:1236`.
4. Check the Bloom FE canvas path (`light_mode_bloom.cpp:47`) and the queue crossfade (`.ino:599`) too.
5. Prove it: restart the board with the startup configuration and capture the trace. Prism must be visible. Then confirm that a device with no saved settings shows no prism.

**D7: lower-edge independence.**

The Captain asked for a recommendation. Independent dual-edge effects are a core product claim (`CLAUDE.md`, "Dual-channel independent effects").

Recommendation (**PROPOSAL, NOT APPROVED**): make the lower edge independent for:
- **Contrast:** add a secondary `square_iter` and override it in `build_secondary_render_params`.
- **Chroma:** compute the force-hue state per channel from `rp->CHROMA`, not from the global `chroma_val` / `chromatic_mode` that `knobs.h:58-64` derives from the primary.
- **Prism saturation:** pass `SECONDARY_SATURATION` at `.ino:1880`.

Persist the new field in the show file with a version bump. Version 1 files must still load, with the new field defaulting to the primary's value.

Bring the secondary base coat (blocked by `VP_FIX_SECONDARY_CLEAN`) to him as its own question. Do not change it unasked.

## 5. Execution plan

Each step's acceptance is a trace result, not a compile.

**Step A. Orient and identify the board.**
1. Run the section 1 skills.
2. Read `VP-CONTROL-MAP.md` and registry rows 34 and 222.
3. Run `bench-hub` and match the MAC before any port use. Opening the port resets this chip, and RAM-only settings are lost.
4. Read back `:build`; expect `git=8fe4fd35 epoch=1795389791`.
5. Read the starting state: the `VPS` status line, `:secondary_status`, an edge echo (`:edge_strength=<current>` prints the full edge status) and `:show_state`. Save it all to a dated scratch folder from `ssq_storage.py scratch "<task>"`.

**Step B. Prove each defect, before changing any code.**
- Keep one serial session open for the whole run.
- Use the tests in the audit's §4. Arm with `:rtrace_arm=<seconds>[,<every_n>]` and read with `:rtrace_dump`. The dump holds both edges' final 8-bit bytes before `FastLED.show()`; capacity is 2,000 frames.
- Use one fixed music track and A/B/A ordering.
- Score with invariants: a 24-bucket hue histogram per edge, left/right symmetry about LED 79/80, the dark-pixel floor, and the hue gap between the two edges. The mic is live, so frames never repeat exactly.
- D3 needs a restart, with and without `save_show`. It settles whether the lock or the saved show wins on this unit.
- Do not run `start_noise_cal`.
- Record CONFIRMED, NOT REPRODUCED or BLOCKED per defect, with the capture file path.

**Step C. Fix plan.** Write it with `/superpowers:writing-plans`. The Captain's decisions in §4a govern it:
- **D4 is decided.** Make the saved prism count work at startup. Prism stays off in the compiled defaults.
- **D1 and D7 are recommendations awaiting his sign-off.** Show each as before/after LED captures. Build them only after he approves.
- **D3 waits** until the other fixes are proven.

Plain bugs need no sign-off; fix them directly:
- D2: `edge_mode` should set `enabled = (mode != off)`, like the `G` hotkey.
- D6: make `secondary_palette_index` match the primary.
- D5: stop swallowing `P`, for example by only starting frame scanning at `PRSM` with a timing guard. Check the host tests that drive `k1_prsm_rx.cpp` first.
- D12: move the primary edge pass out of the secondary-only block.

**Step D. Implement, build, flash and confirm.**
1. Make one fix at a time, small diffs, no heap use in the render path.
2. Build with `targets/esp32s31/build.sh k1_s31_zero_bench_trace2`.
3. Repo `pytest` where it applies.
4. Flash with `flash_s31z.sh` after matching the MAC.
5. Read back `:build`.
6. Re-run that defect's trace test once, plus a no-regression trace of the edge-off baseline.
7. Update the registry row.
8. Commit on a branch inside this worktree after the gate passes.

**Step E. Report to the Captain.** Plain English: what is fixed and proved by trace, what is left, and the ship path (on silicon, remaining numbered steps, who acts, what flash means shipped).

## 6. Known pitfalls

**Wrong-target risks**
- **Wrong build system.** The S31 image comes from `targets/esp32s31/build.sh`. A PlatformIO build of the same env is not the flashed artefact. Never flash `k1_fe` or any S3 env to the S31.
- **Wrong board or port.** Port names drift. Match the MAC `1c:29:04:d0:af:fa`; never switch ports on your own or touch other boards.
- **The board doesn't start after flashing.** After an RTS reset the app may not start; use `--after watchdog-reset`. Use `--no-stub`.

**Settings that vanish or get overridden**
- **Opening the port resets the chip.** RAM-only settings disappear: edge, secondary, `VP_FIX`, `secondary_control`. Set them and capture in the same session, or `save_show` first.
- **The receiver locks.** Never send binary bytes. Avoid typing hotkeys `P` then `R`. If you see `PRSM_SESSION: locked`, wait more than 200 ms, then send `:prsm_exit`.
- **Palette state at boot is decided by the saved show, not the lock.** Read the state back after every restart before trusting a test.
- **The effects queue.** If queue mode (`U`) is on, or a transition is running, serial setters can be undone when the queued preset lands. Turn queue mode off for tests.

**Reading the code correctly**
- **Edge echo against reality.** `EDGE_MODE` can show a colour mode while `EDGE_EFFECTIVE_*` says `off` (mixer disabled or strength 0) or `blocked:vocab_cold`. Trust the effective line and the trace.
- **The facade is dead code here.** Its `primary.*`, `edge.*` and `secondary.enabled` handlers cannot be reached on this image. Do not "fix" through them or test through them.
- **No `:tune` on this image** (`K1_TUNABLE_REGISTRY_V1` is not defined). Base-coat intensity is set only with hotkeys `l` / `L`.
- **Comments in the code are wrong in places.** `render_params.h` says the secondary edge reads the primary palette; the helpers actually read the secondary globals directly. Read the code, not the comment.

**Measuring correctly**
- **Live mic.** Byte-for-byte A/B comparisons are meaningless. Use the invariants in Step B and A/B/A ordering.
- **Your own method first.** If a test shows no effect, check the tap, the session state and the boot state before blaming the firmware.

**Captain's standing rules**
- No planted-fault or mutation testing, and no repeated full-suite reruns. One real test per change. Batch anything the Captain must run into one script.
- Never auto-fire `start_noise_cal`. Never ask the Captain to look at the LEDs.
- Never re-ask for approval already given. Don't stop to send status-only messages.

**Shell traps on this Mac**
- `git` is a wrapper: use `/usr/bin/git`.
- `grep` is ripgrep: use `/usr/bin/grep` for `-P` / `--include`.
- `curl` and foreground `sleep` are blocked.
- Use `/opt/homebrew/opt/python@3.13/bin/python3.13`.
- No new top-level folders. Scratch goes through `ssq_storage.py scratch`.

**Scope**
- No Wi-Fi paths for K1 control.
- Do not touch parked lanes.
- Change only what is needed to fix these controls.

## Changelog

| Date | Author | Change |
|---|---|---|
| 2026-11-23 | agent:claude (VP audit) | Created at the Captain's request when the session's context ran low. |
| 2026-11-23 | agent:claude (VP audit) | Added §4a, the Captain's decisions: D4 decided (saved prism honoured, compiled defaults off); D3 deferred until the other fixes are proven; D1 and D7 recommendations marked PROPOSAL, NOT APPROVED. Step C updated to match. |
