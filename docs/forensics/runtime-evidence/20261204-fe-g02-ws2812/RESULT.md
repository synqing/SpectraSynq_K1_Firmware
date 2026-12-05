---
abstract: "K1 firmware's own LED output running on the hand-built K1-FE-S31-Gx REV G02 board (S31-Zero 1c:29:04:d0:af:fa), two WS2812 strips 160+160 on GPIO22/25, 800 mA cap. Boot, 10-min idle and 10-min load-at-cap runs pass; lane routing proven in the firmware's output buffers. Not proven: what the strips physically show (no camera), output-enable blanking, pads B."
---

# FE G02 WS2812 lane: result, 4 Dec 2026

## What runs
- Image `k1_fe_s31_ws2812` (NON-SHIPPABLE), built by `targets/esp32s31/build.sh` from `b2d50b35` plus uncommitted changes on branch `lane/fe-g02-ws2812-20261204`. sha256 `ca9b27a9776241ec7389ca2674b8fa9c0b2d23f8eb6124ba3aea094e8cd2b086`, 1,052,864 B, epoch `1796329771`. Flashed 04:32 AWST through the board's USB-C with `tools/flash_fe_g02.sh` (MAC read back, hash verified): `flash-1.log`.
- Boot line: `[FELED] ws2812 x2 primary_gpio=22 secondary_gpio=25 count=160+160 cap_ma=800 (saved=2500 build_max=800) order=GRB`. No new LED driver: the firmware's normal FastLED output.
- Stored settings were not erased; they come from the module's previous use (primary mode 3 GDFT, secondary mode 18 Waveform Tempo).

## Evidence (all by instrument)
| Run | Folder | Result |
|---|---|---|
| Boot | `sessions/s01-boot` | Boots, power-good 1. |
| 10-min idle | `sessions/s03-boot-10min` | 656 s after a watchdog restart: no restart, power-good 1 on all 11 status reads, USB never dropped. |
| What the firmware sends, quiet room | `sessions/s04-rtrace-quiet` | 741 frames, both strips, CRC matches. Top strip near-dark (spectrum effect, no sound: peak level 1); bottom strip animated every frame, all 160 px, peak 90. |
| Lane identity | `sessions/s07-lane-paint` (`lane_colours.txt`) | Paint top only, red 64: top buffer (GPIO22) = (64,0,0) on all 160 px in every frame. Paint bottom only, blue 64: bottom buffer (GPIO25) = (0,0,64) on all 160 px, top dark. Paint is memory only and was switched off after. |
| 10-min load at the cap | `sessions/s08-load-10min` | Top painted red 64 (memory only), bottom animated. 599 s of capture, 1,197 frames: every frame's power model (962–1,347 mA) is above the 800 mA cap, so FastLED's limiter was scaling the output down to its 800 mA model for the whole run (FastLED's global brightness is never lowered on this path, so the model is not overstated). Power-good 1 on all 13 status reads, USB never dropped, frame timestamps rise without a break (100-frame steps 493–571 ms, about 200 frames a second, no stall), so no restart. No near-white pixel in any capture. Paint off at the end. **Caveat: where the strips take their 5 V (this board's pad or the spare K1) is not confirmed, so this run shows the board's power-good held while its firmware drove the cap; it does not show this board's supply carried the strip current.** |

Scorer: `tools/score_rtrace_dual.py` (CRC check, lit share, frame changes, near-white, FastLED power model). Dumps sometimes lose a frame to an interleaved audio status line or dropped USB bytes; the CRC catches it and the frame is skipped (s04 repaired to a full match; s07 dump 1 lost 7 of 200, s08 lost 1 of 1,198).

## What the evidence does and does not prove
- The trace is the final bytes the firmware hands FastLED for each strip, before FastLED's own power scaling. It proves the firmware drives two independent 160-px lanes into the right pins at the right colours. It does not see the wire or the LEDs.
- The 800 mA figure is FastLED's model, not a current measurement. No meter on the bench.

## Not proven yet (ship path)
1. **Strips physically show what the firmware sends, full length, both lanes.** Already: firmware buffers proven (above); the Captain saw both strips fully lit with the earlier bring-up sender. Remaining: a camera on the Mac pointed at the strips while `:paint` red/blue runs (agent runs it). Who: Captain connects a camera once; agent does the rest. Done = camera frames scored per lane.
2. **Output enables blank a lane.** Firmware has `fe_oe`. Remaining: camera as in 1, then `fe_oe` low per edge with paint on. Agent.
3. **Pads B (LED1 GPIO23, LED3 GPIO24).** Not wired. Captain wires them if wanted; agent then repeats the lane-paint run.
4. **Strip power source.** Captain says whether the strips' 5 V comes from this board's pads or the spare K1; if from the spare K1, the load run is repeated with the board supplying them.
5. **Load above 0.9 A.** Waits on the Captain's DEF-004 ruling and a supply other than the Mac's USB port.
6. **Commit.** The firmware edits share files with another lane's uncommitted work; nothing is committed. Done = this lane's hunks committed on `lane/fe-g02-ws2812-20261204` once separated.

Registry updated: `docs/hardware/device-build-registry.md` (device row, deployed state, changelog). Bring-up pin map marks updated: `K1-FE-S31-Gx-Bringup/report/pinmap.h` (LED0, LED2, both enables now PARTLY).

## Physical controls (22:33 AWST image, sha256 `eda4be89…2071`)
Plan approved by the Captain (order mode → palette → brightness): buttons 1 / 2 / 3 pick top / both / bottom edge, press again steps the setting, thumb push picks sensitivity, nudge = previous / next, pick ends 5 s after the last input, nothing picked = previous / next show, buttons 1 + 3 held 8 s = factory reset.
- Code: `system/k1_fe_controls_state.h` (render-side marker), `system/k1_fe_controls_engine.h` (main-loop engine), hooks in `k1_fe_board.cpp`, `led_utilities.h`, `serial_typed_cmd_table.def` (`fe_ctrl`), `scripts/regression-harness/k1_serial_safety.py` (pytest 15/15).
- `controls-build/run1-every-control`: every press and nudge injected through the real debounce path; the engine's log gives the expected value each time (top 3→7→3, palette 40→41→40, brightness 1.00→0.80→1.00, same for bottom and both, sensitivity 2.40→3.39→2.40, pick ended at 5 s, show nudge with no shows saved → cue).
- `controls-build/run1-dump2` + `run1-marker-timeline.txt`: render trace 1,273 frames, CRC match. The marker appears only on the picked edge(s), in the picked setting's shape, from the press to 5 s after the last input; no near-white pixel.
- `controls-build/run2-all-modes`: every enabled mode (29) stepped on each edge with the thumb switch, wrapping back to the start; no restart, USB never dropped. Settings restored afterwards.
- Not proven: a person pressing the real buttons and thumb switch on this firmware (pins proven at bring-up); shows (none saved, so a nudge with nothing picked only cues); the factory-reset hold (not fired); what the marker looks like on the strips (no camera).

## Reviewed controls (5 Dec 2026, image sha256 `a33b0692…b684`)
Middle button became colour modes (edge colours → auto colour → auto-pilot); no pick timeout (double press ends a pick); mode steps instant through the command-channel scene. An independent review found 15 problems; the 10 in the controls code are fixed (timer wrap at 24.9 days, auto-pilot fighting and wiping edge colours, show-check flash stall, forced bottom enable, needless save, auto-pilot misread, half-applied updates, reset loop at power-up, marker length).
- `controls-build/run5-side-effects` + `tools/controls_side_effect_test.py`: 39/39 actions change only their own setting; end state equals start state. (Turning auto-pilot on refreshes the director's stale record of the shown mode; the test compares the mode actually shown.)
- `controls-build/run5-dump` + `run5-marker-timeline.txt`: 1,099 frames, CRC match, no near-white; the marker matches every pick, stays with no timeout, ends on the double press; a top-edge mode step brightens straight into the new mode with no dim.
- Left as existing behaviour, not changed: bottom edge / edge colours / auto-pilot are not saved across a restart; factory reset keeps saved shows and look; show steps dip 0.12 s; the first palette nudge turns palette colours on.

## Exit, indicators and power fit (5 Dec 2026 ~04:09, image sha256 `06d8e165…1f89`)
- **Exit.** The Captain's real presses (`controls-build/run6-real-presses-b`, `run6-listen`; `tools/press_timing.py`): 47 presses in 44 s, the old double press ended a pick zero times. His exit try (B2, B2) was 0.405 s press-down to press-down; his deliberate quick steps (B3, B3) were 0.383 and 0.420 s, so no time window can separate them. He also pressed the thumb push as "OK" after adjusting, and it threw him into sensitivity. **Source:** Captain, ~03:50 (+08), answering the exit question on `docs/forensics/runtime-evidence/20261204-fe-g02-ws2812/controls-build/pictures/exit-fix-options.png` with "A: push = OK (Recommended)": **thumb push = OK/done** from any pick; with nothing picked, push picks sensitivity. Double presses removed.
- **Indicators.** The 2–3 LED amber end ticks are replaced. **Source:** Captain, ~03:54 (+08), "Build proposed (Recommended)" on `docs/forensics/runtime-evidence/20261204-fe-g02-ws2812/controls-build/pictures/indicators.png` (agent's design, drawn from a real run5 frame): mode = cyan block at the mode's place among the enabled modes, palette = the real palette table across the edge, brightness = gold bar from the centre, colour modes = violet boxes, sensitivity = teal bar.
- **Wobble** (Captain: "why the fuck does the overlay cause the entire top and bottom rendered output to wobble?"). Root cause from the render trace (`run9-dump`): the indicators as first drawn modelled 1.5–2.5 A against the 800 mA cap shared by both strips; FastLED kept the cap by scaling every LED of both strips to 26–50 %, by an amount that followed the music. Fix (**Authority:** agent decision; **Captain ratification: OPEN**): the overlay fits the frame under the cap itself while a pick is up (indicator gets a fixed half of the colour budget, so it never pulses; the rest of the frame is scaled into what is left). `run10-dump`: 993 frames, CRC match, no near-white; 0 frames over the cap while a pick is up except 2 at pick changes (before: every indicator frame). Indicators are now dimmer than the picture (palette band and bars peak at about 20–35 of 255).
- `run10-side-effects`: 42/42 actions change only their own setting, end = start, including push ending each pick and two B3 presses 0.40 s apart each stepping.
- Captain's settings restored afterwards (`run10-restore`).
- **Push exit proven with the Captain's own presses** (5 Dec ~08:04, logged by the line-in lane's run; copy `controls-build/run12-real-exit-from-linein/serial.log`): 65 real presses; all 15 pushes made with a pick up ended it ("press push -> done"), every press did exactly one thing (no double reading, no bounce: shortest hold 113 ms), push with nothing picked picked sensitivity each time (4/4). With nothing picked, the cap still trims the show on loud frames (89 of 187 frames at his settings): existing behaviour, not the indicators.

## Merged engine check (6 Dec 2026)
- The BLE-MIDI receiver lane merged its apply_* setters (range-guarded) into `k1_fe_controls_engine.h` (commit 45969c9a) and ran `tools/controls_side_effect_test.py` on the G02 with the merged standard image (c11, ELF 76ab5b4d…2d2850): `controls-build/run13-merged-c11-from-ble-lane` (log copied from that lane's bench folder).
- Result 42/42, end state = start state, after one test fix: with nothing picked, a thumb nudge now LOADS a saved show (the Captain saved 3 shows through the Tab5), so step 40 accepts per-edge changes when the engine logs `nudge … show=… commit=1`. Before the fix the same log read 41/42.

## Changelog
| Date | Author | Change |
|---|---|---|
| 2026-12-04 | agent:claude | Created: lane result after s04, s07, s08. |
| 2026-12-04 | agent:claude | Added the physical-controls build and its evidence. |
| 2026-12-05 | agent:claude | Added the reviewed controls image and its side-effect test. |
| 2026-12-05 | agent:claude | Push = OK exit (Captain pick A), new indicators, indicator power fit; real-press timing evidence. |
| 2026-12-06 | agent:claude | Merged-engine side-effect run (42/42) and the saved-show step fix. |
