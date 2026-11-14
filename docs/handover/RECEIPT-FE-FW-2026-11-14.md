---
abstract: "FW lead receipt, 14 Nov 2026 07:47–08:20 AWST. No K1 was on USB, so no bench work was possible. The 12 Nov S31 compile probe is now a committed, reproducible build env, k1_fe_s31, on its own branch (fe/k1-fe-s31-env @ 32358826), built from the official pre-release S31 platform and blocked from upload. The S3 release lane (3dc114fc, AFE2 merged) builds clean and is unchanged. Nothing flashed."
---

# Receipt — FW lead, K1 FE firmware (14 Nov 2026, AWST)

Charter: `~/K1_Launch_Planning/00-Governance/team/LEAD-FW-FE-RELEASE.md`. Read first: `COURSE-2026-11-02.md` (changelog to 12 Nov 23:26), `team/OPERATIONS.md`, the charter, `RECEIPT-FE-FW-2026-11-12.md`, `reports/DAILY-2026-11-13.md`, the K1-FE-SHOW handover S6 at `lane/k1-fe-release` (`3dc114fc`), `K1-FE-S31W-Rebase/DIRECTIVES.md`, the 12 Nov S31 probe README.

## What happened, in plain English
- **No K1 was plugged in.** USB showed `DC:54:75:EA:36:14` (the bench hub names it `emotiscope`; my 10 Nov receipt called it the parked DualMCU lane's K1-S3 unit — the two records disagree), the Tab5 (`30:ED:A0:E0:C1:A0`, device registry), the bench hub's own controller (`98:A3:16:C8:B4:14`, hub `AGENT_GUIDE.md`) and an unidentified WCH serial adapter (`wchusbserial1a01`). Neither B489 nor the Main RPL was attached, and no S31 exists. I identified each from the USB list and the bench hub only; I opened no port.
- **The release lane moved since my last receipt, and it is already proven.** The K1-FE-SHOW lead merged AFE2 (the rebuilt audio front end) into `lane/k1-fe-release` on 12 Nov and turned AFE2 stage 1 on in `k1_fe` on the Captain's word ("Yes turn it on"). That lead built and tested it (pytest 2,082 passed; `k1_fe`, `k1_fe_bench_b489`, `k1_hardware` built; show gates passed). The two commits after that change documents only. I did not re-test it; I built it again below as part of today's change.
- **The FE firmware now has a real S31 build.** The 12 Nov probe only worked in a throwaway copy with a hand-patched library. It is now an env in the repo, `k1_fe_s31`, on a separate branch. It downloads the S31 platform from its official release, patches the LED library automatically (and refuses if the library version changes), and builds and links. It is on the upload guard's block list, whose reason forbids flashing it until a board's own pin map is in source (it still drives the S3 Gx pin numbers). The refusal itself was not exercised; the block list's precedence is covered by an existing test, and the guard tests pass (45).
- **The shipping S3 builds are unaffected.** `k1_hardware`, `k1_fe` and `k1_main_rpl_im69d` build clean with the same 2 warnings as before; the host tests pass.
- **What I chose not to do, and why.** No S31 pin map: the Captain issued new S31-Gx Gerbers this morning, so the board is still moving. No BLE-MIDI: which side pairs to which (K1 as peripheral or central) is not yet ruled. No web flasher change: the newer flashing library would also change S3 customers' flashing, and there is no board to test it on. Nothing merged into the release lane: COURSE still names the ESP32-S3.

## Why the S31 work went ahead without a COURSE line
My 12 Nov receipt said "do not start the port until COURSE names the S31". That was my own condition, not the charter's or the Captain's. It would have blocked work that is pin-independent, on a branch nobody ships, and that shortens the path once an S31 board exists. The Captain said on 12 Nov that the S31 is "not a problem until we have the hardware in hand" (K1-FE-SHOW plan §6, row S5). So I kept the work small and off the release lane: no pin map, no merge, no tag, no flasher change.

## Done this session
| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | Bench check | No K1, no S31 on USB; no port opened | USB list and `ssq-hub devices` (above) |
| 2 | `k1_fe_s31` env | branch `fe/k1-fe-s31-env` = **`32358826`** (parent `3dc114fc`), not merged | `docs/forensics/runtime-evidence/20261114-fe-s31-env/README.md` on that branch |
| 3 | S31 build | SUCCESS on PlatformIO 6.2.0 (private venv), platform `61.04.00-RC1` from the official URL. RAM 45.7 %, flash 12.0 %; `firmware.bin` 833,936 B, sha256 `82efb7315502622fe7317534956066f9d38f64525355d7ba13468a0cfe2a317e` | `build_k1_fe_s31.log` |
| 4 | Commit gate on the export | pytest exited 1: 2,078 passed / 8 skipped / 4 failed. All 4 failures come from the export, not the change: 3 need the `k1_fe` library folder that is built afterwards, 1 needs a git checkout. Re-run after the builds: 20 passed, and the git-only check is satisfied by the commit tree. `k1_hardware` SUCCESS | `pytest-full.tail.log`, `pytest-rerun.log` |
| 5 | S3 release builds at this tree | `k1_fe` 771,632 B `45ec7113…c4ce` (RAM 44.5 %); `k1_main_rpl_im69d` 736,288 B `5e7c4b46…841a`; `k1_hardware` 722,752 B `5819e74f…95cc`; 2 warnings each | `build_*.tail.log` |

The S31 image was not kept. The S3 builds that ran afterwards used the other PlatformIO version and cleared the build folder; the probe README had already named this trap. A rebuild gives a new hash because each build stamps its own time.

## Could NOT be proven (named, not claimed)
- Anything running on an S31: boot, USB serial, mic slot and order, line-in, LEDs, Core 0 timing, BLE. No S31 board is on the bench.
- Mic and line-in at the current release lane on B489 (the charter's "Done when" items for the S3). B489 was not plugged in.
- Web flasher on a real board in ≤ 3 clicks. It is still held by its own rule until an FE board is registered (10 Nov receipt, finding 3).

## Findings for the Operations Manager
1. **COURSE decisions 1 and 2 still say ESP32-S3.** The Captain's boards since 10 Nov are S31 (G01, then Gx2; new `Gerber_K1-FE-S31-Gx_2026-11-14.zip` in Downloads this morning). The 13 Nov daily report already lists this as the Captain's one signature. Until it is recorded, `k1_fe_s31` stays off the release lane.
2. **Remaining S31 firmware steps, in order:** (a) S31 board pin map, once the HW lane freezes one (`S31-GPIO.csv` sha256 `7a3918ac…`, unchanged since 11 Nov, is the G01 map and may not be Gx); (b) BLE-MIDI on arduino-esp32 4.0's `BLE` library, once the role is ruled (my recommendation stands: K1 as peripheral, as in the QC sheet and cert plan); (c) web flasher to esptool-js 0.7.1; (d) on the first S31 board: mic re-proof, then remove `K1_S31_MIC_UNPROVEN` and register the board's MAC.
3. 10 Nov findings 2 (BLE-MIDI is not in `k1_fe`: no BLE source compiled and no NimBLE string in today's `k1_fe` image; COURSE decision 3 requires it), 3 (customer updates blocked by the flasher's registration rule) and 4 (`wip/rpl-pins-20261110` must never merge) still stand.

## Files touched
- New branch `fe/k1-fe-s31-env` (two commits: `bac490f3` the env, `32358826` the tightened block reason), made from a private index without touching the shared checkout: `platformio.ini`, `scripts/platformio/k1_s31_fastled_patch.py` (new), `SPECTRASYNQ_K1_FIRMWARE/audio/i2s_audio.h`, `scripts/platformio/k1_device_identities.json` (one inserted line), guard test log, `docs/forensics/runtime-evidence/20261114-fe-s31-env/` (README and logs).
- This receipt: in the shared checkout's `docs/handover/` (untracked, as the 12 Nov one), and committed docs-only on `lane/k1-fe-release` from a private index.
- Storage. EXPIRE (my scratch): `_scratch/20261114-fw-lead-s31-env/` (the export and its build output, 921 MB), `_scratch/20261114-fw-lead-s31-env-logs/` (logs and private index, 0.9 MB). Reused, not copied: the 12 Nov probe's venv and PlatformIO folder; the S31 platform was installed a second time into that folder from the official URL (`espressif32` beside the probe's `espressif32@src-…`), EXPIRE with it. Also mine: `/tmp/pio_lane.ini`, `/tmp/s6.md` (read-only copies, 0.1 MB, EXPIRE). KEEP: the branch and the lane commit.

**Left alone:** the shared checkout stays on `mcpp/next-phase-fixes` with its existing changes (`RECEIPT-FE-FW-2026-11-10.md` and `device-build-registry.md` modified, the 10 and 12 Nov evidence folders and the 12 Nov receipt untracked); every stash, including `stash@{0}` and `stash@{3}`; all other branches and worktrees; the Emotiscope, the Tab5, the hub controller and the WCH adapter; `~/K1_Launch_Planning`. Nothing pushed, nothing tagged, nothing flashed.

## Needs Captain
1. **Name the FE chip in one dated COURSE line: ESP32-S31 (Gx2) or ESP32-S3.** The 13 Nov daily report already asks for this; the HW, FW, BUILD and COMPLIANCE lanes wait on it.
2. **An ESP32-S31 board on the bench** (S31 dev board or the first FE board) with the IM69D mic. Every S31 run-time check waits on it. Buying one is a money action.

## Ship path (what "shipped" means for this firmware)
1. **Already in source:** S3 FE release on `lane/k1-fe-release` @ `3dc114fc` (rc2 + show fixes + AFE2, stage 1 on). S31 build env on `fe/k1-fe-s31-env` @ `32358826`, build-only. On silicon: only bench builds on the Main RPL.
2. **Remaining:**
   - (a) Captain: name the chip in COURSE (Needs Captain 1).
   - (b) HW lane: freeze the S31 board pin map.
   - (c) FW lead: merge `fe/k1-fe-s31-env` into the release lane, add the S31 board pin map, BLE-MIDI and the flasher update, with host gates and S31 builds.
   - (d) Captain: an S31 board on the bench (Needs Captain 2), or the first FE boards from the G4 order.
   - (e) FW lead: run-time proof on that board (mic, line-in, LEDs, timing, BLE pairing, web flash), register its MAC, remove `K1_S31_MIC_UNPROVEN`, tag `fe-1.0.0-rc3`, rewrite the bring-up sheet for the S31 board.
3. **Who acts:** the Captain for (a) and (d), the HW lane for (b), the FW lead for (c) and (e).
4. **Shipped =** an FE board running a tagged `fe-1.0.0` whose `:build` reports that tag, with the bring-up checks passing and recorded in `docs/hardware/device-build-registry.md`.

## Prompt for the next FW lead session (paste as is)
> You are the FW lead (charter `~/K1_Launch_Planning/00-Governance/team/LEAD-FW-FE-RELEASE.md`). Read `docs/handover/RECEIPT-FE-FW-2026-11-14.md` on `lane/k1-fe-release` first, then `docs/forensics/runtime-evidence/20261114-fe-s31-env/README.md` on `fe/k1-fe-s31-env`. Work only in `git archive` exports and private-index commits; the shared checkout `~/SpectraSynq_K1_Firmware` belongs to other sessions — never checkout, stash, add or reset there. Build `k1_fe_s31` with `_scratch/20261112-fw-lead-s31-port-probe/venv` (PlatformIO 6.2.0), last or in its own export.
> 1. Run `ssq-hub devices` and the USB list (no port opened). Never flash `k1_fe_s31` as it is: it drives the S3 Gx pin numbers. If an S31 board is present, identify it by MAC; flash only after that board's own pin-map profile is in source and built, its MAC is registered, and `k1_fe_s31` is removed from `blocked_envs` for it; then capture boot, mic and LEDs. If B489 `B4:3A:45:A5:89:B4` is present, flash `k1_fe_bench_b489` at `lane/k1-fe-release` and capture mic and line-in. Never touch the Main RPL `B4:3A:45:A5:87:90`.
> 2. If COURSE now names the S31: merge `fe/k1-fe-s31-env` into the release lane (`git update-ref` with the old value), then add the S31 board pin map only if the HW lane has frozen it, and BLE-MIDI on arduino-esp32 4.0's `BLE` library only if the role is ruled. Gate: `pytest tests/` (run after the builds) and `pio run -e k1_hardware` on an export; `k1_fe`, `k1_main_rpl_im69d` and `k1_fe_s31` build.
> 3. Write `docs/handover/RECEIPT-FE-FW-<date>.md` and stop.

| Date | Author | Change |
|---|---|---|
| 2026-11-14 | agent:claude (FW lead) | Created. |
