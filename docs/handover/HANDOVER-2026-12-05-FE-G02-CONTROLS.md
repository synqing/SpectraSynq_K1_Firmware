---
abstract: "Handover for the K1-FE-S31-Gx REV G02 physical controls (3 buttons + thumb switch). Controls engine built, reviewed, flashed and passing an injected side-effect test, but the Captain pressed the real controls and reports the menu is buggy, especially how a pick exits. Next agent: trace the menu state machine with real presses, fix exit, prove with the Captain's own presses."
---

# Handover: G02 physical controls (5 Dec 2026, ~03:10 AWST)

## 0. Update 5 Dec ~04:20 (supersedes the open problem in sections 1, 3 and 4)
- Exit fixed and flashed: thumb push = OK/done (Captain's pick A after his real press timings showed no double-press window can work). Double presses removed.
- Indicators replaced (Captain approved the picture) and power-fitted after he saw both edges wobble (FastLED's shared 800 mA cap was scaling both strips). Image `06d8e165…1f89`.
- Evidence and details: `RESULT.md`, section "Exit, indicators and power fit".
- Done ~08:05: push exit proven with the Captain's own presses (15/15 pushes ended the pick, 65 presses, none misread; `controls-build/run12-real-exit-from-linein`). Settings restored after.
- **Source:** Captain, 5 Dec 08:24 (+08): "1. Keep it (for now)" (auto-pilot = the existing Smart Director, stays on Button 2; the name was the agent's) and "2. Keep the current level" (power-fitted indicator brightness, share 50 %).
- **Source:** Captain, 5 Dec 08:39 (+08), on the BLE-MIDI lane (-a8) moving its engine setters (apply_*) into the shared tree: "The continual approval for the session's code to move into the shared code is that it passes its internal test run and audit." Controls-lane condition passed to -a8: after the merge, `tools/controls_side_effect_test.py` still passes 42/42 on the G02.
- Committed 6 Dec 2026 on `lane/fe-g02-ws2812-20261204` (controls + G02 WS2812 lane hunks only; message lists what was verified). The BLE receiver lane later merged its apply_* setters into the engine in the shared tree, uncommitted at the time.
- Still open: (3) the five firmware behaviours in section 6; (4) the 42-check side-effect run on the merged engine (needs the standard image on the G02; the Captain is keeping the Tab5 lane's c8 image on it for now).

## 1. Where things stand (plain English)
- The K1 firmware's own LED output runs both strips on the hand-built G02 board (proven 4 Dec; `RESULT.md` in the evidence folder).
- Physical controls are written, independently reviewed (15 findings, 10 fixed in the controls code), flashed, and pass a scripted test in which every action changes only its own setting (39/39) plus a render-trace check.
- **The Captain then pressed the real controls and says the menu is "buggy as fuck", especially how it exits.** That is the open problem. All proof so far used injected presses (`:fe_ctrl=b1` etc.), which press-and-release in 60 ms on an exact schedule; real thumbs do not.
- Nothing is committed.

## 2. Captain's rules for these controls (binding; also in auto-memory `k1-hmi-no-hold-gestures.md`)
1. Single press and double press only. Press-and-hold ONLY for resets. No hold-to-repeat.
2. The thumb switch is THE browser: nudge one way = next, other way = previous, for every list. Every list must have a "previous".
3. The two independent edges are the product's headline. Each edge gets its full set (mode, palette, brightness). No pointless "both edges / global" button.
4. Middle button = feature modes (edge colours, auto colour shift, auto-pilot), not "both".
5. **No timeout while the user may still be deciding** ("A CRIMINAL FAILURE"). A pick must stay visible on the light until the user changes or ends it.
6. Approved order per edge: MODE → PALETTE → BRIGHTNESS.
7. Reporting: plain English, short; pictures for anything visual (render to PNG and `open` it; a claude.ai artefact link did not load for him once).

## 3. The menu as implemented (trace this first)
Code: `SPECTRASYNQ_K1_FIRMWARE/system/k1_fe_controls_engine.h` (main loop, `k1fc::poll()` from `k1_fe_s31_controls_poll` in `system/k1_fe_board.cpp`), marker in `system/k1_fe_controls_state.h` (render task, drawn in `visual/led_utilities.h` show_leds before the trace tap).

- Inputs: B1 GPIO50 (top edge), B2 GPIO49 (colour modes), B3 GPIO14 (bottom edge), thumb left GPIO8, push GPIO15, right GPIO13. Active low, 20 ms debounce, act on press-DOWN.
- B1/B3: if that edge is already picked → next setting (mode→palette→brightness→mode); else pick it at MODE.
- B2: same, settings edge-colours → auto-colour → auto-pilot.
- Push: picks sensitivity.
- Nudge: with a pick → previous/next of that setting; with no pick → previous/next show (slot pairs; none saved, so only a 0.6 s cue).
- **Exit: only a double press = the SAME control pressed again within 300 ms of the previous press-DOWN** (`kDoubleMs`, `last_press_ms` set at press-down). The first press of the pair has already advanced the setting. No other way out; no timeout.

### Prime suspects for "buggy, does not exit cleanly" (unverified — verify with real presses)
1. **The 300 ms window is press-down to press-down.** A real double press (press ~100–200 ms, gap ~100–200 ms) often exceeds it, so the "exit" is read as two single presses: the setting just cycles two steps and the pick never ends. Android measures 300 ms from first RELEASE to second press (research note `research_notes/Swarm/double_press_hci.md`).
2. **A failed exit cycles the setting**, so the user lands somewhere unexpected and keeps nudging the wrong thing.
3. **No discoverable way out** except that double press; the thumb switch can never reach shows while anything is picked.
4. Push both picks sensitivity and (double) ends; a slow double push re-picks sensitivity.
5. Third press after a successful double starts a fresh pick (`last_press_in = -1`), which can look like the exit "didn't take".
6. Switch bounce on real buttons was never measured (Alps lever datasheet gives no bounce figure; 20 ms debounce is an assumption).

## 4. What the next agent should do
1. Read this file, `docs/forensics/runtime-evidence/20261204-fe-g02-ws2812/RESULT.md`, the review list in §6, and the engine.
2. Get the board (see §5), start a logger, and have the Captain press each control and attempt exits while logging. The engine prints `[FECTRL] <input>=0/1 gpio=N` on every edge change with host timestamps (`tools/longrun.py`), so real press lengths and gaps can be measured. That measurement is the evidence for the fix.
3. Draw the menu as a state diagram (picture, opened on his screen) with every transition including exit, before changing code. Propose a clean exit to the Captain if it changes behaviour (candidates: measure the double window from release; an explicit end stop in each cycle; the push as "done"). Do not reintroduce a timeout.
4. Fix, rebuild, flash, re-run `tools/controls_side_effect_test.py` (update its double-press step), and prove the exit with the Captain's real presses, not only injected ones.

## 5. Board, build, flash, coordination
- Board: K1-FE-S31-Gx REV G02, ESP32-S31-Zero, MAC `1c:29:04:d0:af:fa`, port `/dev/cu.usbmodem1101` (find by MAC; the spare K1's controller `f0:f5:bd:75:a7:f8` must never be touched).
- Build: `bash targets/esp32s31/build.sh k1_fe_s31_ws2812` (from repo root). Flash ONLY with `docs/forensics/runtime-evidence/20261204-fe-g02-ws2812/tools/flash_fe_g02.sh k1_fe_s31_ws2812 <log>`.
- **The board is shared with the line-in session `spectrasynq-k1-firmware-s31-bench-2a`** (handover `docs/handover/HANDOVER-2026-12-05-LINE-IN-FRONT-END.md`). As of this writing it holds the board for ~15 min (flash + runs). Message it (SendMessage) before using the port; it messages back with the sha when free. Build from the tree as-is so its line-in defaults stay (`:fe_status` shows `[FELINECFG] fullres=1 afe=1 sil=1 … k=120.0000 nf=0.50`).
- Resident image as last reported: `38b10bbb…efef3` (my reviewed controls `a33b0692` + line-in change); the line-in session is flashing a newer one now.
- Captain's settings to restore after tests: top mode 8, palette 2, brightness 0.80, auto colour both on; bottom mode 18, palette 40, brightness 1.00; sensitivity 2.40; edge colours split (enabled); auto-pilot off. A restart via `longrun.py --restart-at 1` reloads edge colours from the saved show.
- Registry: `docs/hardware/device-build-registry.md` (deployed-state row + changelog on every flash).

## 6. Review findings (independent review, 5 Dec) and status
Fixed in the controls code: timer wrap after 24.9 days; auto-pilot snapping the top edge on non-mode nudges; auto-pilot wiping edge colours (now uses `k1_smart_director_set_config`, not `scene.smart`); show-check flash stall (once per boot); forced bottom-edge enable; needless save on bottom mode; auto-pilot misread; half-applied multi-field updates; factory-reset loop at power-up; marker length.
**Not changed (existing firmware behaviour the buttons now reach; Captain to decide):**
1. Bottom edge, edge colours and auto-pilot are not saved across a restart (only the top edge's CONFIG is). Blocks "done".
2. Factory reset keeps saved shows and look (`K1_MIC_PDM_RX_ANY_V1` path in `persistence/bridge_fs.h`).
3. Show steps dip 0.12 s through black (effect queue DIP).
4. First palette nudge turns palette colours on (same as the app).
5. Serial prints in the main loop (measured ≤1.2 ms with the port closed; ok).

## 7. Evidence and tools
Folder `docs/forensics/runtime-evidence/20261204-fe-g02-ws2812/`:
- `controls-build/run5-side-effects` + `tools/controls_side_effect_test.py` (39/39, end state = start).
- `controls-build/run5-dump`, `run5-marker-timeline.txt` (1,099 frames, CRC match, marker per pick, instant mode step).
- Stall investigation: `stall-A-port-open`, `stall-B*` (input cost ≤1.2 ms, port closed), run1 dumps (old 0.3 s top-edge fade).
- Tools: `tools/longrun.py` (logger, MAC-pinned, `--cmd T=:x`), `tools/score_rtrace_dual.py`, `tools/flash_fe_g02.sh`.
- Harness commands (bench image only): `:fe_ctrl=b1|b2|b3|push|left|right|status|state|cost_reset|later`.
- Design pictures: `_scratch/20261204-k1-fe-physical-controls-mapping-research/page/K1-colour-modes-controls.png` (current plan); swarm report `reports/K1 dual edge controls swarm.md`.

## 8. Files changed by this lane (uncommitted; shared tree also holds the line-in session's work)
New: `system/k1_fe_controls_engine.h`, `system/k1_fe_controls_state.h`. Hooks: `system/k1_fe_board.cpp` (include, `k1fc::poll`, `k1fc::dispatch`), `visual/led_utilities.h` (include + overlay call), `serial/serial_typed_cmd_table.def` (`fe_ctrl`, CMD_PERSISTS), `scripts/regression-harness/k1_serial_safety.py` (`fe_ctrl`; p/params/params_reset classified), `tests/test_serial_cmd_persist_flags_static.py` (HAND_VERIFIED `fe_ctrl`). Host tests: those two files 20/20.

## Changelog
| Date | Author | Change |
|---|---|---|
| 2026-12-05 | agent:claude (FE G02 controls lane) | Created at the Captain's request (context nearly full). |
