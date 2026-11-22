---
abstract: "FW lead receipt, 16 Nov 2026 07:47–08:10 AWST. No bench work was possible: B489 is on USB but held by another live lane (SB-MainRPL level calibration), and the Main RPL is off-limits. COURSE still names no FE chip. I independently confirmed a board defect another lane found on 15 Nov: the newest S31 Gx2 board does not connect line-in, CC sense, I2C, two buttons or the heartbeat to the S31. With CC sense missing the FE LEDs stay dark. The board is not ordered yet (due 23 Nov). Nothing flashed, no firmware changed."
---

# Receipt — FW lead, K1 FE firmware (16 Nov 2026, AWST)

Charter: `~/K1_Launch_Planning/00-Governance/team/LEAD-FW-FE-RELEASE.md`. Read first: `COURSE-2026-11-02.md` (newest entry still 12 Nov 23:26), `team/OPERATIONS.md`, the charter, `RECEIPT-FE-FW-2026-11-14.md` and its next-step prompt, `reports/DAILY-2026-11-15.md`, `lane/k1-s31-port`'s `20261115-s31-port/README.md`.

## What happened, in plain English
- **I could not test on a K1 today.** B489 (`B4:3A:45:A5:89:B4`) is plugged in, but another project's serial logger has its port open (`/dev/cu.usbmodem11401`, PID 47401, started 00:30 today, writing `~/SB-MainRPL/_scratch/20261116-level-cal/k1v2/serial.log`, last line 07:48). Last night that lane also re-flashed B489 and wrote back its settings and noise calibration (`fc169868`, `da1fc788`, `a0ac6e7e`). Flashing `k1_fe_bench_b489` would wipe that work, so I did not. The Main RPL (`B4:3A:45:A5:87:90`) is also on USB and stays untouched, as my last receipt said. I opened no port.
- **The FE chip is still not named.** COURSE has no new line since 12 Nov. So my S31 build env stays off the release lane, as planned.
- **The newest FE board has wiring gaps that would make the firmware fail.** On 15 Nov the S31 port lane reported that the Gx2 board (`K1-FE-S31-Gx2_black-gold-v6.epro2`, the newest file, 14 Nov 22:42) leaves several signals unconnected to the S31 module socket `J_S31`. I checked this with my own reader of the board file, written separately from theirs. Both readers agree on all 40 socket pads. Not connected to the S31:
  - **line-in word clock and data** (`PCM_LRCK`, `PCM_DOUT`): line-in cannot work.
  - **USB-C CC1/CC2 sense**: the firmware's power rule then sees 0 mV and allows 0 mA, so **the LEDs stay dark on every supply**. The S3 Gx board had these on GPIO 4/5.
  - **I2C**, **user buttons 1 and 2**, and the **heartbeat LED** (there is no heartbeat net at all).
  - The socket has 13 unused pads, enough for the 9 missing signals.
- **Why this matters now:** the 5-board order is due Sun 23 Nov, and the Gx2 has not been ordered (daily report, 15 Nov). The fix is on the board, not in firmware. I did not change the power rule (it is a product safety rule) and did not touch the board file.
- **There are now two S31 firmware builds.** One is mine: `fe/k1-fe-s31-env` @ `32358826`, PlatformIO with the pre-release platform, S3 pin numbers, upload blocked. The other is the S31 port lane's: `lane/k1-s31-port` @ `7842c0be`, plain ESP-IDF 6.1, with the Gx2 pin map and emulator proof. Theirs goes further, but it is built on `fcdefec5`, so it lacks 32 commits that are on the release lane, AFE2 stage 1 among them. Whichever is kept must be rebased onto `lane/k1-fe-release` before it can ship. Recommendation: keep theirs for the pin map and emulator work, retire mine once theirs is rebased, and build it with one tool for both chips if PlatformIO's S31 support becomes stable. Not done today: COURSE names no chip, and the lane belongs to another session.

## Done this session
| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | Bench census | B489 present but held by another lane; Main RPL present, off-limits; Emotiscope `DC:54:75:EA:36:14` held by its own logger (PID 17697); no S31; hub controller absent (`ssq-hub devices` refused: controller found 0 times) | USB tree and `lsof` (this receipt) |
| 2 | Gx2 socket check | Gaps confirmed; 40/40 pads agree with the S31 lane's table | `docs/forensics/runtime-evidence/20261116-fw-gx2-socket-nets/` (`README.md`, `gx2_socket_nets.py`, `gx2-socket-nets.txt`) |
| 3 | S31 route comparison | Two builds exist; recommendation above | `git merge-base`: `fcdefec5` is not an ancestor of `lane/k1-fe-release`; 32 release commits missing from `lane/k1-s31-port` |

No build was run: the release lane (`48fa7315`) has had no source change since my 14 Nov builds, so rebuilding would prove nothing new.

## Could NOT be proven (named, not claimed)
- The charter's bench items on the S3: mic CAL/RMS and line-in on B489 at the release lane; web flasher in ≤ 3 clicks. B489 was busy.
- Anything on an S31: no S31 board exists on the bench.
- That the Gx2 copper agrees with the pad nets. I read connectivity only. The S31 lane checked copper; I did not repeat it.
- Which free `J_S31` pads can read analogue voltages (CC sense needs two). The S31 lane lists GPIO42–45; not re-checked.

## Findings for the Operations Manager
1. **Gx2 board defect, before the 23 Nov order.** Line-in, CC sense, I2C, SW_USER1/2 and the heartbeat are not wired to the S31. Without CC sense the LEDs never light. This needs the Captain (he leads the board) before the order; see Needs Captain 2.
2. **COURSE decisions 1 and 2 still say ESP32-S3.** Unchanged since 13 Nov.
3. **Two S31 firmware routes** (above). Pick one when the chip is named; the chosen one rebases onto `lane/k1-fe-release`.
4. **B489 is being used by `~/SB-MainRPL`.** That project is outside this repo and has no COURSE entry I could find. If the FE bench proof on B489 still matters, the FW lead needs a slot when that lane is done with it.
5. **Still open from earlier receipts:** BLE-MIDI is not in `k1_fe` (COURSE decision 3 requires it); customer updates are blocked by the web flasher's registration rule until an FE board is registered; `wip/rpl-pins-20261110` must never merge.

## Files touched
- New: `docs/forensics/runtime-evidence/20261116-fw-gx2-socket-nets/{README.md,gx2_socket_nets.py,gx2-socket-nets.txt}` and this receipt. Committed docs-only on `lane/k1-fe-release` from a private index; the shared checkout's branch and index were not used.
- Storage. EXPIRE: `_scratch/20261116-fw-lead-gx2-pin-cross-check/` (0.7 MB, the private git index; the 303 MB board extract was a copy of a file in the Captain's Downloads and is deleted). KEEP: the evidence folder and this receipt (committed on `lane/k1-fe-release`; their copies in the shared checkout are untracked, like the 12 and 14 Nov receipts). Also `/tmp/fwl_pio.ini` (read-only copy, 0.1 MB, EXPIRE).

**Left alone:** the shared checkout stays on `lane/ab-bench-20261115` with its existing changes (`.claude/skills/claude-mem-router/SKILL.md`, `RECEIPT-FE-FW-2026-11-10.md`, `device-build-registry.md`, `tools/esp_emulator/run.py` modified; the 10, 12 Nov evidence folders and the 12 and 14 Nov receipts untracked); every stash; `lane/k1-s31-port`, its worktree `~/SpectraSynq_K1_Firmware-s31` and its evidence; the two serial loggers (PIDs 17697, 47401) and their devices; the Main RPL; the board files in `~/Downloads`; `~/K1_Launch_Planning`. Nothing pushed, nothing tagged, nothing flashed.

## Needs Captain
1. **Name the FE chip in one dated COURSE line: ESP32-S31 (Gx2) or ESP32-S3.** HW, FW, BUILD and COMPLIANCE still wait on it.
2. **Before ordering the Gx2 boards, wire these S31 signals to free `J_S31` pads, or say which features the FE drops:** line-in word clock and data, CC1 and CC2 sense (these two need analogue-capable pins; without them the LEDs never light), I2C, user buttons 1 and 2, heartbeat LED. Evidence: `docs/forensics/runtime-evidence/20261116-fw-gx2-socket-nets/README.md`.
3. **An ESP32-S31 board on the bench** (money action), if the chip is the S31.

## Ship path (what "shipped" means for this firmware)
1. **Already in source:** S3 FE release on `lane/k1-fe-release` (rc2 + show fixes + AFE2, stage 1 on). Build-only S31 envs on `fe/k1-fe-s31-env` (mine) and `lane/k1-s31-port` (S31 lane, Gx2 pins). On silicon: only bench builds on the Main RPL and B489.
2. **Remaining:**
   - (a) Captain: name the chip (Needs Captain 1) and fix or drop the Gx2 wiring gaps before the order (Needs Captain 2).
   - (b) FW lead: pick one S31 route and rebase it onto `lane/k1-fe-release`, update its pin map to the corrected board, add BLE-MIDI, update the web flasher; host gates and builds.
   - (c) Captain: an S31 board on the bench, or the first FE boards from the G4 order.
   - (d) FW lead: on that board, prove mic, line-in, LEDs, timing, BLE pairing and web flash; register its MAC; tag `fe-1.0.0-rc3`; rewrite the bring-up sheet.
3. **Who acts:** the Captain for (a) and (c); the FW lead for (b) and (d).
4. **Shipped =** an FE board running a tagged `fe-1.0.0` whose `:build` reports that tag, with the bring-up checks passing and recorded in `docs/hardware/device-build-registry.md`.

## Prompt for the next FW lead session (paste as is)
> You are the FW lead (charter `~/K1_Launch_Planning/00-Governance/team/LEAD-FW-FE-RELEASE.md`). Read `docs/handover/RECEIPT-FE-FW-2026-11-16.md` on `lane/k1-fe-release` first, then `docs/forensics/runtime-evidence/20261116-fw-gx2-socket-nets/README.md` and `lane/k1-s31-port`'s `docs/forensics/runtime-evidence/20261115-s31-port/README.md`. Work only in `git archive` exports and private-index commits; the shared checkout `~/SpectraSynq_K1_Firmware` belongs to other sessions: never checkout, stash, add or reset there.
> 1. Census without opening ports: USB tree (`ioreg -p IOUSB -l -w0`), `lsof /dev/cu.usbmodem*`, `ssq-hub devices`. Never touch the Main RPL `B4:3A:45:A5:87:90`. If B489 `B4:3A:45:A5:89:B4` is present and no other process holds its port, flash `k1_fe_bench_b489` at `lane/k1-fe-release` and capture mic CAL/RMS (and line-in if the PCM1808 is wired), then put back the build the registry's B489 row names. If its port is held, leave it.
> 2. If there is a newer Gx2 board file than `K1-FE-S31-Gx2_black-gold-v6.epro2` (sha256 `5769d794…1e452`), re-run `gx2_socket_nets.py` on it and record which gaps are closed.
> 3. If COURSE now names the S31: choose one S31 route (recommendation: `lane/k1-s31-port`), rebase it onto `lane/k1-fe-release`, set the pin map from the newest board file, and gate it: `pytest tests/` (after the builds) and `pio run -e k1_hardware` on an export; `k1_fe`, `k1_main_rpl_im69d` and the S31 build must build.
> 4. Write `docs/handover/RECEIPT-FE-FW-<date>.md` and stop.

| Date | Author | Change |
|---|---|---|
| 2026-11-16 | agent:claude (FW lead) | Created. |
