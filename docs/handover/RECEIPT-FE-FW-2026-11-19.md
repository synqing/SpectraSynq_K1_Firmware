---
abstract: "FW lead receipt, 19 Nov 2026 AWST. No K1 is on USB, so no bench work. The newest Gx2 board file (18 Nov 22:25, 'r01') is wired exactly like the 14 Nov v6: none of the nine S31 socket gaps is closed, so on that board line-in would not work and the LEDs would stay dark. The 5-board order is due Sun 23 Nov. New: the FE's BLE-MIDI control (COURSE decision 3) now exists as a build-only candidate, env k1_fe_ble on branch fe/k1-fe-ble-midi @ 09a887ff. It builds and its tests pass. It is not on the release lane and has never run on a K1."
---

# Receipt — FW lead, K1 FE firmware (19 Nov 2026, AWST)

Charter: `~/K1_Launch_Planning/00-Governance/team/LEAD-FW-FE-RELEASE.md`. Read first: `COURSE-2026-11-02.md` (newest entry still 12 Nov 23:26), `team/OPERATIONS.md`, the charter, `RECEIPT-FE-FW-2026-11-16.md` and its next-step prompt.

## What happened, in plain English
- **No K1 to test on.** No `/dev/cu.usbmodem*` port exists. The USB tree shows only an iPhone, and the bench hub controller is absent (`ssq-hub devices`: found 0 times). I opened no port and flashed nothing.
- **The FE chip is still not named.** COURSE has no new line since 12 Nov.
- **The new Gx2 board file does not fix the wiring gaps.** A new file appeared on 18 Nov 22:25 (`~/Downloads/K1-FE-S31-Gx2.epro2`). I compared it with the 14 Nov v6 file pad by pad: the same 528 pads, the same 91 nets, 0 differences. It is a smaller re-export of the same design, not a rewired board. So these still do not reach the S31 socket `J_S31`: line-in word clock and data, CC1/CC2 sense, I2C, user buttons 1 and 2, and the heartbeat LED. Without CC sense the firmware allows 0 mA, so **the LEDs stay dark on every supply**, and line-in cannot run. Evidence: `docs/forensics/runtime-evidence/20261119-fw-gx2-r01-recheck/README.md`.
- **The Captain may not have seen this.** The last daily report is from 16 Nov; there is none for 17, 18 or 19 Nov in `00-Governance/reports/`. The order is due Sun 23 Nov, 4 days away. I found no newer FE Gerbers.
- **BLE-MIDI control now exists as a candidate build.** COURSE decision 3 requires BLE-MIDI control, and `k1_fe` had none (open since 10 Nov). It had waited only on "which side pairs to which", a hold my own earlier sessions set. I built it the way my 12 Nov receipt recommended: the K1 is the BLE-MIDI device and a phone, tablet or Mac connects to it. That matches QC sheet step 9 and the cert plan. It is a new, separate env, `k1_fe_ble`, so `k1_fe` itself is unchanged. If the role is ruled the other way, nothing on the release lane has to be undone.

## BLE-MIDI candidate: what it does
- **Branch** `fe/k1-fe-ble-midi`, commit `09a887ff`, parent `0b64e346` (the release lane at the start of this session). Not merged and not tagged.
- **Env `k1_fe_ble`** = `k1_fe` + the BLE-MIDI peripheral. It advertises as **"SpectraSynq K1"** with the standard BLE-MIDI service (`03B80E5A-…C700`). Each write goes through the existing 71-control decoder. It is queued in the Bluetooth callback and applied on the main loop through the existing `k1_control_apply`. Mode changes are sent back to the phone as CC 0x20/0x21. The new serial command `:ble_midi` prints link state and counters. The start-up line `[ble_midi] begin name=SpectraSynq K1 role=peripheral host_core=N` reports which core the Bluetooth host runs on.
- **Core 0 protection, partly.** The Bluetooth host task is pinned to Core 1 (`CONFIG_BT_NIMBLE_PINNED_TO_CORE=1`); NimBLE's default would put it on Core 0 with the audio. The framework's `sdkconfig.h` does not define that setting, so ours applies. But the same `sdkconfig.h` pins the **radio controller to Core 0** (`CONFIG_BT_CTRL_PINNED_TO_CORE 0`) in the prebuilt SDK, and this env cannot move it. That is the main timing risk to measure.
- **Source.** Ported from the 7 Sep iPhone probe in `stash@{3}` (read with `git show`, never applied). Changed: log prefix `[ble_iphone]` → `[ble_midi]`, the probe env name removed, the core pin added.
- **Kept off the shipping images.** The radio guard now also forbids the peripheral's flags, source and strings. It reports **`K1_RADIO_ISOLATION: PROVEN`** on this session's `k1_hardware`, `k1_fe` and `k1_main_rpl_im69d` builds. The env is in `blocked_envs` in `k1_device_identities.json`, so it cannot be uploaded.

| Check (clean `git archive` export of the candidate; commit verified byte-identical to it) | Result |
|---|---|
| `pio run -e k1_fe_ble` | exit 0; `firmware.bin` 1,030,976 B, sha256 `adfee8f18005f7935d61c445dc17178a47ef78b7067581ade0789427c0af4c7e`; image contains "SpectraSynq K1", the MIDI service UUID and the `[ble_midi] begin` line |
| `pio run -e k1_fe` | exit 0; 772,112 B, sha256 `565edbaf5365edbd97ae7872308945ee155f7eb5c2c7aa89c8e61cf5d466be8b`; radio guard PROVEN |
| `pio run -e k1_main_rpl_im69d` | exit 0; 736,736 B, sha256 `11f6e26983a172e95ff54254398d929bcf84b6103a59a050a6b62f157000393b`; radio guard PROVEN |
| `pio run -e k1_hardware` (commit gate build) | exit 0; radio guard PROVEN |
| Re-run after all builds and the register fix: every test file that reads build outputs, the serial-safety register, the radio guard or the identity manifest (32 files) | 385 passed, 1 skipped (`test_k1_av_regression_static.py:528`: audio fixture not committed); `_scratch/20261119-fw-lead-ble-midi/pytest-targeted.log` |
| `pytest tests/` (Python 3.14, after a first run surfaced 3 failures of mine) | first run: 2,083 passed, 6 failed, 9 skipped. 3 were mine (serial-safety register did not list `ble_midi`, pinned table hash): fixed; those files now pass (29/29 with the new tests). The other 3 fail identically on an untouched export of the release lane: the export has no `.git` (`k1_bootloop_guard.h tracked=False`), and two tests shell out to the plain `python3`, which has no `yaml` (the same codegen script passes under Python 3.14). |
| New tests | `tests/test_k1_fe_ble_midi_static.py` (7: radio stays out of `k1_hardware`/`k1_fe`/`k1_main_rpl_im69d`, env composition, upload block, standard UUIDs, write callback only queues, hooks gated, guard tokens); `test_peripheral_central_packet_two_ccs` in the decoder test (real decoder on a phone-style packet) |

Logs: `_scratch/20261119-fw-lead-ble-midi/{build-*.log,pytest-full.log}`.

## Could NOT be proven (named, not claimed)
- **Anything about the BLE candidate at run time:** that a phone pairs and controls the K1; which core the Bluetooth host really runs on (the start-up line will show it); and above all **Core 0 audio timing with the radio on**. Earlier BLE envs carried that warning, and project rules do not accept a build as timing evidence. No K1 was on USB.
- The charter's S3 bench items: mic CAL/RMS and line-in on B489 at the release lane; web flasher in ≤ 3 clicks. No K1 on USB.
- Anything on an S31: no S31 board on the bench.
- Gx2 copper. I compared connectivity only; r01's `FILL` and `TEARDROP` records changed, so copper may differ in detail.

## Findings for the Operations Manager
1. **Gx2 board gaps, order due 23 Nov.** The 18 Nov file is the same design as v6, and all nine gaps remain. No daily report since 16 Nov, so make sure the Captain sees Needs Captain 1 before the order.
2. **BLE role.** `k1_fe_ble` assumes the K1 is the BLE-MIDI device (peripheral). Please record the role in COURSE, or tell me it is the other way. Merging into `lane/k1-fe-release` waits for that ruling and for a bench timing run.
3. **COURSE decisions 1 and 2 still say ESP32-S3.** Unchanged since 13 Nov. Two S31 firmware routes still exist (`fe/k1-fe-s31-env`, `lane/k1-s31-port`); see my 16 Nov receipt.
4. **Bare `pytest` printed "No tests collected"** in the export, while `python3.11 -m pytest` collected the same files (cause not established). Use `/opt/homebrew/opt/python@3.14/bin/python3.14 -m pytest`, the interpreter that has both `pytest` and `pyserial`. The plain `python3` lacks `yaml`, which fails two tests on every branch.
5. **Still open from earlier receipts:** customer updates are blocked by the web flasher's registration rule until an FE board is registered; `wip/rpl-pins-20261110` must never merge.

## Files touched
- **Release lane `lane/k1-fe-release`** (docs only, private-index commits; the shared checkout's branch and index were not used): `docs/forensics/runtime-evidence/20261119-fw-gx2-r01-recheck/{README.md,compare_boards.py,gx2-r01-socket-nets.txt,v6-vs-r01.txt}` and this receipt (`0b64e346`, then this final version).
- **Candidate `fe/k1-fe-ble-midi` @ `09a887ff`** (11 files): new `SPECTRASYNQ_K1_FIRMWARE/network/k1_ble_midi_peripheral.{h,cpp}`, `tests/test_k1_fe_ble_midi_static.py`; changed `SPECTRASYNQ_K1_FIRMWARE.ino` (gated begin/poll), `serial/serial_cmd_table.def` and `serial/serial_menu.h` (gated `:ble_midi`), `platformio.ini` (new env only), `scripts/ble_midi/guard_k1_radio_isolation.py`, `scripts/platformio/k1_device_identities.json` (blocked env), `scripts/regression-harness/k1_serial_safety.py` (`ble_midi` classified like `dial_status`; table hash), `tests/test_ble_midi_firmware_decoder.py`.
- **Storage.** EXPIRE: `_scratch/20261119-fw-lead-ble-midi/` (1,159 MB: build tree, its `.pio` builds and logs) and `_scratch/20261119-fw-lead-gx2-18nov-recheck/` (0.7 MB). Removed: the two board extracts (32 MB and 318 MB copies of files in Downloads) and two git exports. KEEP: the evidence folder and this receipt, committed on `lane/k1-fe-release`. In the shared checkout they show as untracked, like the 12, 14 and 16 Nov receipts. `~/Downloads/K1-FE-S31-Gx2.epro2` is the Captain's file; I only read it.

**Left alone:** the shared checkout stays on `lane/ab-bench-20261115` with its existing changes (`.claude/skills/claude-mem-router/SKILL.md`, `RECEIPT-FE-FW-2026-11-10.md`, `device-build-registry.md`, `tools/esp_emulator/run.py` modified; the 10, 12, 16 Nov evidence folders and the 12, 14, 16 Nov receipts untracked). Also untouched: every stash (`stash@{3}` only read), `lane/k1-s31-port` and its worktree, `fe/k1-fe-s31-env`, the board files in `~/Downloads`, and `~/K1_Launch_Planning`. Nothing pushed, tagged or flashed.

## Needs Captain
1. **Before ordering the Gx2 boards, wire these S31 signals to free `J_S31` pads, or say which features the FE drops:** line-in word clock and data, CC1 and CC2 sense (analogue-capable pins; without them the LEDs never light), I2C, user buttons 1 and 2, heartbeat LED. 13 socket pads are free. The 18 Nov file still has all nine gaps. Evidence: `docs/forensics/runtime-evidence/20261119-fw-gx2-r01-recheck/README.md`.
2. **Name the FE chip in one dated COURSE line: ESP32-S31 (Gx2) or ESP32-S3.**
3. **Plug a K1 into the Mac** (B489 or the Main RPL) for one FW-lead slot, so the BLE candidate's audio timing and phone pairing can be tested.
4. **An ESP32-S31 board on the bench** (money action), if the chip is the S31.

## Ship path (what "shipped" means for this firmware)
1. **Already in source:** S3 FE release on `lane/k1-fe-release` (rc2 + show fixes + AFE2 stage 1). BLE-MIDI candidate `k1_fe_ble` on `fe/k1-fe-ble-midi` (build-only). S31 build envs on two branches. On silicon: only bench builds on the Main RPL and B489.
2. **Remaining:**
   - (a) Captain: fix or drop the Gx2 wiring gaps before the 23 Nov order; name the chip.
   - (b) FW lead, as soon as a K1 is on USB: flash a bench build of `k1_fe_ble`, check `host_core=1`, pair a phone. Then compare radio on against radio off at the same commit: mic CAL line and RMS, and Core 0 audio timing measured with the MabuTrace trace-dev build (project rules: counters cannot close a timing claim), with the link idle and busy. Production has stayed radio-free until this 2.4 GHz A/B clears.
   - (b2) Operations Manager: record the go for a radio in the shipping image (and the BLE role) in COURSE, on that evidence. Then the FW lead merges into `lane/k1-fe-release` and turns BLE on in `k1_fe` itself.
   - (c) FW lead: pick one S31 route, rebase it onto the release lane, set the pin map from the corrected board, port the BLE peripheral to the S31 BLE library (the 12 Nov compile test showed it builds), update the web flasher.
   - (d) Captain: an S31 board on the bench, or the first FE boards from the G4 order.
   - (e) FW lead: on that board, prove mic, line-in, LEDs, timing, BLE pairing and web flash; register its MAC; tag `fe-1.0.0-rc3`; rewrite the bring-up sheet.
3. **Who acts:** the Captain for (a) and (d); the Operations Manager for (b2); the FW lead for (b), (c) and (e).
4. **Shipped =** an FE board running a tagged `fe-1.0.0` whose `:build` reports that tag, with BLE-MIDI pairing and the bring-up checks passing and recorded in `docs/hardware/device-build-registry.md`.

## Prompt for the next FW lead session (paste as is)
> You are the FW lead (charter `~/K1_Launch_Planning/00-Governance/team/LEAD-FW-FE-RELEASE.md`). Read `docs/handover/RECEIPT-FE-FW-2026-11-19.md` on `lane/k1-fe-release` first. Work only in `git archive` exports and private-index commits; the shared checkout `~/SpectraSynq_K1_Firmware` belongs to other sessions: never checkout, stash, add or reset there. Run pytest as `/opt/homebrew/opt/python@3.14/bin/python3.14 -m pytest tests/`; three failures (bootloop "tracked", palette-resolver rtrace, ws registry codegen) are setup problems that also fail on the untouched release lane.
> 1. Census without opening ports: `ls /dev/cu.usbmodem*`, `lsof` on each, `ioreg -p IOUSB -l -w0`, `ssq-hub devices`. Use a K1 only if no other process holds its port; check its MAC against `docs/hardware/device-build-registry.md` before any flash.
> 2. If a K1 is free: make a bench variant of `k1_fe_ble` for that unit's pin map (as `k1_fe_bench_b489` does for `k1_fe`), flash it, capture the `[ble_midi] begin … host_core=` line, pair a phone or Mac as the BLE-MIDI central, change mode and brightness, and capture `:ble_midi`. Then compare radio on against radio off at the same commit: mic CAL line and RMS, and Core 0 audio timing from the MabuTrace trace-dev build (counters cannot close a timing claim), with the link idle and busy. The radio controller is pinned to Core 0 by the SDK; that is the risk being measured. Evidence goes in `docs/forensics/runtime-evidence/<date>-fe-ble/`. Put back the build the registry names for that unit, and update the registry.
> 3. If COURSE now records the BLE role or the chip, act on it (merge `fe/k1-fe-ble-midi` into `lane/k1-fe-release` only after step 2 passes and the Operations Manager has recorded the radio-in-production go; S31 route as in the 16 Nov receipt).
> 4. If there is a newer Gx2 board file than `K1-FE-S31-Gx2.epro2` (sha256 `074bb4da…d818432`), re-run both scripts in `docs/forensics/runtime-evidence/20261119-fw-gx2-r01-recheck/` and record which gaps are closed.
> 5. Write `docs/handover/RECEIPT-FE-FW-<date>.md` and stop.

| Date | Author | Change |
|---|---|---|
| 2026-11-19 | agent:claude (FW lead) | Created (first write: board re-check). |
| 2026-11-19 | agent:claude (FW lead) | Final: BLE-MIDI candidate, checks, could-not-prove, files, ship path, next prompt. |
