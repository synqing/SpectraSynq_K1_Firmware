---
abstract: "Fix plan, 23 Nov 2026, for the visual-pipeline controls on the S31-Zero bench: six plain bugs and the Captain's prism decision, each proved by paired S31 simulator runs before and after, then confirmed on the unit with the two-edge render trace. Edge-mode spread and lower-edge independence are prototypes for his decision only; the palette lock is not touched."
---

# Visual-pipeline controls: fix plan

> **For agentic workers:** executed natively in this session (the Captain ordered the work; no execution-method stop). Steps use checkbox syntax.

**Goal:** make the controls the Captain reports as dead take effect, one small fix at a time, each proved by a paired simulator run that could have failed, then confirmed on the unit.

**Architecture:** every fix is a few lines in the serial handlers, the receiver or the render loop. Proof is byte-exact equality between paired runs of `k1_s31_zero_bench_emu` (`s31-truth/tools/run_vp.py`), then one trace session per test on the unit (`k1_s31_zero_bench_trace2`).

**Spec:** `HANDOVER-NEXT-AGENT.md` (§4a decisions, §5 plan), `VP-SIM-RESULTS.md` (what is already shown), `VP-CONTROL-MAP.md` (file:line), all in this folder.

## Global constraints

- Repo `/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench`, branch `lane/k1-s31-bloom-truth`. No new worktree or clone. Never merge to main.
- Build with `bash targets/esp32s31/build.sh <env>` (ESP-IDF 6.1), one build at a time; `laneA/s31_image_check.sh <env>` before trusting an image. Never PlatformIO for the S31.
- No heap in the render loop. No new time or random read in the render path.
- Flash only with `20261117-s31-qualify/tools/flash_s31z.sh`, MAC `1c:29:04:d0:af:fa`. Update the registry after every flash. Finish unit work with `restore_startup.py set`, `restart`, `verify`.
- Palette lock and boot order: do not touch (deferred by the Captain).
- Edge-mode spread (D1) and lower-edge independence (D7): simulator prototypes for pictures only; never on the flashed image until he approves.
- No planted faults; each real test once. No Wi-Fi. No rainbows. Never `start_noise_cal`. Never ask the Captain to look at LEDs.

## Proof method (applies to every task)

1. **Before** runs on the current simulator image (`firmware.bin` sha256 `82438372…`) under `vp-audit/sim/` (existing) or, for variants added by this plan, run now before any source change.
2. **After** runs go to a fresh root per image (`vp-audit/sim-fix<N>/`), because `run_vp.py` skips existing results. Every after-run's `result.json` must show the new image hash.
3. **Pass** = the stated equality holds byte for byte, and `base` on the new image is byte-identical to `base` on the old image (no working control changed), except where the task says the baseline changes by design.

## Tasks (one fix, one rebuild, one paired check each)

### Task 0: before-runs for faults with no simulator evidence yet
- [ ] Add to `run_vp.py`: `--root`, `--only`, and variants
  - `route-palette-mode-true` = `palette_mode=true` (encoders still on the lower edge from the baseline); compare with `pal`.
  - `sec-pal-off-index-10` = `secondary_palette_mode=false;secondary_palette_index=10`; compare with `sec-pal-index-10` = `secondary_palette_index=10`.
  - `sec-off` = `secondary_enabled=false`; `sec-off-edge-off` = `secondary_enabled=false;edge_enabled=false`; compare upper edges.
  - `none-base` (no settings sent at all) and `none-prism-open` = `vp_prism_off=false` on no settings.
- [ ] Run them on the old image. Expected: `route-palette-mode-true` ≠ `pal`; `sec-pal-off-index-10` ≠ `sec-pal-index-10`; `sec-off` upper = `sec-off-edge-off` upper (the fault).

### Task 1: `edge_mode=<colour>` switches the mixer on (fault 1, D2a)
- Modify `serial/serial_cmd_handlers.cpp` `edge_mode`: `config.enabled = (mode != K1_EDGE_MIXER_OFF)`, as hotkey `G` does.
- Pass: `edge-off-then-triadic` = `edge-triadic` (both edges); `base` unchanged.

### Task 2: `smart_scene=off/assist` keeps edge strength (fault 2, D2b)
- Modify `serial/serial_menu.cpp` `k1_apply_smart_scene`: off/assist still disable the mixer and set mode off, but leave `strength` as it was.
- Pass: `smart-assist-triadic` = `smart-assist-triadic-s1`; `base` unchanged.

### Task 3: `palette_mode` always means the upper edge (fault 3, D6a)
- `palette_mode` is the only typed handler that branches on `secondaryMode`; `secondary_palette_mode` exists for the lower edge. Remove the branch. Hotkey `/` keeps following the encoder target.
- Regenerate the serial golden (line 116) with `scripts/regression-harness/golden/oracle_serial_struct.py`; never hand-edit.
- Pass: `route-palette-mode-true` = `pal`; `route-palette-mode-false` changes the upper edge only; `base` unchanged.

### Task 4: `secondary_palette_index` matches `palette_index` (D6b)
- Setting the lower-edge palette also switches lower-edge palette mode on, as the upper-edge command does.
- Open for the Captain, not resolved here: shown fault 11 (choosing a palette on a palette-off upper edge switches palette on) is the same behaviour; the brief says match it.
- Pass: `sec-pal-off-index-10` = `sec-pal-index-10`; `base` unchanged; golden line 119 regenerated.

### Task 5: hotkey `P` (mood down) is no longer swallowed (D5, half)
- Modify `audio/k1_prsm_rx.cpp` `k1_prsm_rx_burst_end` path: a lone held `P`, outside a binary session and outside a command line, is released as a hotkey once the line has been quiet for `K1_PRSM_RX_EXIT_GUARD_MS`. Keep exactly two `k1_serial_rx_act` calls in `check_serial`. The non-text lock-out is intended and stays.
- Host cases in `tests/k1_prsm_rx_host.cpp`: lone `P` then quiet ≥ guard → one hotkey `P`; lone `P` with no quiet → none; `P` in a binary session → none. Existing loss cases must still report 0 hotkeys.
- Pass: `pytest tests/test_k1_prsm_rx_native.py`; unit: `P` echoes a mood change (Task 8).

### Task 6: the upper-edge pass runs without the lower edge (D12)
- Modify `SPECTRASYNQ_K1_FIRMWARE.ino`: compute the hook-scaled edge config (`k1_visual_hooks_apply_edge_config`) once, outside the secondary block, and run `k1_edgemixer_apply_primary` after that block whether or not the lower edge is enabled. With the lower edge on, the operations and their order are unchanged.
- Pass: `sec-off` upper ≠ `sec-off-edge-off` upper; `base` unchanged (byte-identical).

### Task 7: prism follows the saved prism count (D4, the Captain's decision)
- `VP_FIX_PRISM_DEFAULT_OFF` defaults to `false` (`system/globals.h:669`); compiled prism counts default to 0 (`CONFIG_DEFAULTS.PRISM_COUNT`, `system/globals_config.cpp:90`; `SECONDARY_PRISM_COUNT`, `globals.h:1236`). `vp_profile=candidate` stays an explicit diagnostic that still sets the block.
- Baseline changes by design (the Captain's settings send `prism_count=3`).
- Pass: new `base` = old `prism-gate-open` (byte-identical); new `prism-5` ≠ new `base`; new `none-base` = old `none-base` (no settings → no prism).
- Second-order risk to report: any unit whose CONFIG blob holds the old compiled default 1.0 will now show prism. Only the S31 bench gets this image.

### Task 8: full set on the final image, then the unit
- [ ] Rebuild `k1_s31_zero_bench_emu`, run every variant once into the final root, score. Every pass above holds on the final image; every "works as intended" control in `VP-SIM-RESULTS.md` still changes its edge.
- [ ] `pytest` (host suite) once.
- [ ] Build `k1_s31_zero_bench_trace2`, image check, flash, read back `:build`. One `sess.py` session per test with `:rtrace_arm` / `:rtrace_dump`: edge_mode re-enable, smart scene, palette routing, secondary palette index, `P` hotkey, prism with the startup settings. Score from the trace.
- [ ] `restore_startup.py set`, `restart`, `verify`. Registry row. Commit on the branch.

### Task 9: pictures for the Captain's open decisions (simulator only)
- D1 edge-mode spread and D7 lower-edge independence: before/after strips from simulator prototypes kept off the flashed image. Note on the D7 picture: the proposal does not cover the shown lower-edge mood faults.
- D3 palette lock: re-run the restart readback on the fixed unit and present it.

## Review focus

1. A setter sent while the effects queue is armed is undone when the preset lands (D10): not in this plan's fix list; untested.
2. `edge_mode` sent with strength 0 still gives no light; the echo's `EDGE_EFFECTIVE_*` line must say why.
3. A prepared-show stream cut to a lone `P` followed by 200 ms quiet now lowers mood one step (accepted cost of Task 5).
4. `secondary_control=true` plus `/` hotkey still toggles the lower edge (unchanged by Task 3).
5. Units other than the S31 bench whose saved CONFIG holds prism 1.0 (Task 7).

## Changelog

| Date | Author | Change |
|---|---|---|
| 2026-11-23 | agent:claude (VP fix lane) | Created from HANDOVER §4a and §5 and the session brief. |
