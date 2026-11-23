---
abstract: "FW lead receipt, 23 Nov 2026 AWST. Order day for the 5 FE boards. The board file on this Mac is still the 21 Nov 02:09 one (sha256 46d6d844…2fa96b), so all nine S31 socket gaps remain; this receipt proposes a free socket pad for each. No S3 K1 is on USB. The one Espressif unit attached is another lane's S31-Zero bench; I did not touch it. New: the two bench builds for the Bluetooth radio on/off test on B489 are finished and committed on fe/k1-fe-ble-midi @ 790f269f. Both are build-only, and the test is ready for the next session that has B489. Also recorded: the 21 Nov session's unreported merge bc2b3424."
---

# Receipt — FW lead, K1 FE firmware (23 Nov 2026, AWST)

Charter: `~/K1_Launch_Planning/00-Governance/team/LEAD-FW-FE-RELEASE.md`. Read first: `COURSE-2026-11-02.md` (newest entry still 12 Nov 23:26), `team/OPERATIONS.md`, the charter (unchanged since 10 Nov), `RECEIPT-FE-FW-2026-11-19.md` and `-11-21.md`, `reports/DAILY-2026-11-22.md`. The first write was committed at 07:53 (`c1dcba12`); this is the final version.

## What happened, in plain English
- **The board file on this Mac has not changed, so the order problem stands.** `~/Downloads/K1-FE-S31-Gx2.epro2` still has sha256 `46d6d844a7e97faa2160ec14810ebebdb916a511c743bccba229b5a65f2fa96b`, the same file I checked on 21 Nov (`docs/forensics/runtime-evidence/20261121-fw-gx2-r02-recheck/README.md`). I found no newer `.epro2` or `.kicad_pcb` since 21 Nov 08:00, searching up to three folder levels under `~/Downloads`, `~/Workspace_Management/Software/K1-FE-Board` and `~/Workspace_Management/Software`. I did not check the online EasyEDA project. I did not re-run the comparison because the bytes are identical. This time the Needs Captain item names a free socket pad for each missing signal, so it can be acted on directly.
- **No S3 K1 to test on.** I listed `/dev` without the sandbox and read the USB tree with `ioreg -p IOUSB`; the sandboxed `/dev` listing comes back empty. One Espressif unit is attached: USB serial `1C:29:04:D0:AF:FA` on `/dev/cu.usbmodem12401`. The device registry names that MAC the **S31-Zero bench**, a bare ESP32-S31-Zero that takes only its own S31 bench build. Its lane (`lane/k1-s31-bloom-truth`) committed at 07:11 and 07:25 today with a camera attached, and opening its port resets the chip. I left it alone. The bench hub controller is absent (`ssq-hub devices`: found 0).
- **Correction to my 19 Nov receipt.** Its Needs Captain item 4 ("an ESP32-S31 board on the bench") was wrong. An S31-Zero has been on the bench since 17 Nov (registry rows for MAC `1c:29:04:d0:af:fa`).
- **The Bluetooth radio test is now ready to run.** The 21 Nov session died at 08:30 from a network error while building two bench envs. It left them uncommitted in its scratch tree, and its receipt never mentioned them. I checked, built, tested and committed them. They use the same pins B489 is wired for today, matching the registry row for its deployed `f4faf8a9` `k1_fe_bench_b489` image. LEDs are on GPIO4/5: the radio-on ELF has `ClocklessController` on pins 4 and 5 only. The mic is on CLK14/DATA13: the `K1_BENCH_REFERENCE_PINMAP` pin block in `constants.h` is identical at both commits. I did not check the LED count separately. When B489 is next on USB, the radio on/off comparison needs no more code and no rebuild. All four images, radio on and radio off, are built with the correct stamp and kept (below).
- **Recorded late: the 21 Nov session's merge.** It merged the release lane (colour-shift port) into the Bluetooth candidate as `bc2b3424` on `fe/k1-fe-ble-midi`. On an export of that tree, `k1_fe_ble`, `k1_fe`, `k1_main_rpl_im69d` and `k1_hardware` all built (exit 0). The radio guard read PROVEN on the three radio-free builds, and `pytest tests/` gave 2,087 passed, 3 failed (the known setup failures) and 9 skipped. Logs: `_scratch/20261121-fw-lead-20261121/`.

## Bluetooth bench envs: what was committed
**Branch** `fe/k1-fe-ble-midi`, commit **`790f269f`**, parent `bc2b3424`. It was made with a private index; the shared checkout's branch and index were not used. Not merged and not tagged.

| Env | = control | + only this | Upload |
|---|---|---|---|
| `k1_fe_ble_bench_b489` | `k1_fe_bench_b489` (radio off) | `network/k1_ble_midi_peripheral.cpp`, `network/k1_ble_midi_decoder.cpp`, `-DK1_BLE_MIDI_PERIPHERAL`, `-DCONFIG_BT_NIMBLE_PINNED_TO_CORE=1`, `h2zero/NimBLE-Arduino@^2.5.0` | B489A500 only |
| `k1_fe_ble_bench_b489_trace_dev` | `k1_fe_bench_b489_trace_dev` (radio off, MabuTrace) | the same five items | B489A500 only |

Both envs are NON-SHIPPABLE. The "only this" column is the resolved `pio project config` output, not just the source text. Each env was compared with its control on `build_src_filter`, `build_flags`, `lib_deps`, `board`, `build_unflags`, `extra_scripts`, partitions and upload port, and nothing else differed. The new test `test_b489_bench_proof_envs_differ_from_their_controls_only_by_the_radio` pins the same rule in source.

| Check (the tree of `790f269f`, verified identical apart from generated test output) | Result |
|---|---|
| `pio run -e k1_fe_ble_bench_b489` | exit 0; 1,023,968 B, sha256 `5dac3640dc89c964a57cbfc16d7830f355fc80696fdd483d80186a9e472cfd98`; contains the `[ble_midi] begin` line |
| `pio run -e k1_fe_ble_bench_b489_trace_dev` | exit 0; 1,033,760 B, sha256 `f08f6c9760dbdd5ae0b0ad5bb2ebdbd580f04c696afaeb91e7bad2f56195ea77`; contains `[ble_midi] begin` and MabuTrace (the 21 Nov run of this build was cut off and had never finished) |
| `pio run -e k1_hardware` (commit-gate build) | exit 0; 723,200 B; radio guard `K1_RADIO_ISOLATION: PROVEN` |
| `pytest tests/` (Python 3.14) | 2,088 passed, 3 failed, 9 skipped. The 3 are the known export/setup failures that also fail on the release lane: bootloop header "tracked" (no `.git` in an export), palette-resolver rtrace, and ws registry codegen (plain `python3` lacks `yaml`). The two changed test files: 27/27 passed. |

**Do not flash the two binaries in the table above.** Their build stamp reads `git=fc169868`, the shared checkout's HEAD, because the export sat inside the repo.

**Flash-ready, correctly stamped images (built later this session).** I exported `790f269f` with its own git directory, borrowing objects from the main repo: HEAD = `790f269f`, `git status --porcelain` empty. From that export I built all four images the comparison needs. Each log shows `[k1-build-provenance] … git=790f269f`, and each binary contains the string `790f269f` and not `fc169868`.

| Image (`_scratch/20261123-fw-lead-23-nov-fe-release/images/<env>/`, with `bootloader.bin` and `partitions.bin`) | Size | sha256 | Radio code | LED pins |
|---|---|---|---|---|
| `k1_fe_ble_bench_b489` (radio on) | 1,023,968 B | `b7e225c33d369cead12be58d1684deaa2dbd696f00ad95913a7a8fbcdceb5f3f` | `[ble_midi] begin` present, 239 NimBLE symbols | 4, 5 |
| `k1_fe_bench_b489` (radio off) | 764,640 B | `4f3769dc2b1737b2930ce3390d5683270b2b544fa0b8cc57246019d70122bc01` | none (0 NimBLE symbols) | 4, 5 |
| `k1_fe_ble_bench_b489_trace_dev` (radio on, MabuTrace) | 1,033,760 B | `a43a9142a1230ee03adc9fdcdfcd3b259b7d0a737209dc18d2524f0881fce04c` | present, 239 NimBLE symbols | 4, 5 |
| `k1_fe_bench_b489_trace_dev` (radio off, MabuTrace) | 774,448 B | `0efa65a4ee4835d8effc6446e24f40c02d5fc51f58347351b70cc14cf0704a31` | none | 4, 5 |

All four builds exited 0. Logs: `stamped-build-*.log` and `stamped-summary.txt` in the same scratch folder; hashes in `images/SHA256-and-checks.txt`. These are bench diagnostics, NON-SHIPPABLE, authorised for B489A500 only. Not flashed: no S3 K1 on USB.

Logs: `_scratch/20261123-fw-lead-23-nov-fe-release/{build-*.log,build-summary.txt,bins.txt,radio-guard-k1_hardware.log,pytest-full.log}`.

## Could NOT be proven (named, not claimed)
- **Nothing ran on a K1.** Still unproven: that a phone pairs and controls the K1; which core the Bluetooth host really runs on; and Core 0 audio timing with the radio on, link idle and busy. The SDK pins the radio controller to Core 0. That risk is what the two new envs exist to measure.
- The charter's S3 bench items: mic CAL/RMS and line-in on B489 at the release lane, and the web flasher in 3 clicks or fewer. No S3 K1 was on USB.
- The pad proposal in Needs Captain 1 is a desk proposal from the 15 Nov pin check. Nobody has wired it or run it on an S31.
- Whether the Gx2 was already ordered on 15 Nov. The S31 lane's `pin-check.json` quotes a "Captain brief: Gx2 ordered 15 Nov", but no order receipt names a file, and the 22 Nov daily report found no FE order in mail or files.

## Findings for the Operations Manager
1. **G4 is due today and the board file is unchanged since 21 Nov 02:09.** Needs Captain 1 now names a free pad for each missing signal.
2. **`c56bbe58` (20 Nov) put the bench colour-shift and SB 3.2.0 Bloom code on the release lane** on the Captain's order of 20 Nov. Both flags are bench-only. `k1_fe` was still 772,112 B on 21 Nov, the same size as 19 Nov, but its sha256 differs (`f050c190…` against `565edbaf…`). I did not establish the cause or check object identity; `db222460` records host gates for the flags-off build.
3. **Four `repair/fe-*` branches exist** (`repair/fe-audio-provenance`, `-bloom-level`, `-offline-closure`, `-preset-bank`, 20–21 Nov; one changes tempo-lock behaviour, `57186d66`). They sit off the release lane, unmerged, and no FW-lead change request names them. I left them alone. Decide whether they are meant for `fe-1.0.0`.
4. **Still open:** the BLE role (my envs assume the K1 is the peripheral) and the radio-in-production go, both for COURSE; the FE chip name; customer updates stay blocked by the web flasher's registration rule until an FE board is registered; `wip/rpl-pins-20261110` must never merge.

## Files touched
- **`lane/k1-fe-release`** (docs only, private-index commits): this receipt (`c1dcba12` first write, then this final version).
- **`fe/k1-fe-ble-midi` @ `790f269f`** (4 files): `platformio.ini` (two new envs only), `scripts/platformio/k1_device_identities.json` (both envs authorised for B489A500), `tests/test_im69d_env_static.py` (bench env list), `tests/test_k1_fe_ble_midi_static.py` (one-variable test).
- **Read only:** `~/Downloads/K1-FE-S31-Gx2.epro2` (hashed), the COURSE, OPERATIONS and charter files, the device registry, and `lane/k1-s31-port`'s pin check.

**Left alone:** the shared checkout stays on `lane/ab-bench-20261115` with its existing changes: `.claude/skills/claude-mem-router/SKILL.md`, `docs/handover/RECEIPT-FE-FW-2026-11-10.md`, `docs/hardware/device-build-registry.md` and `tools/esp_emulator/run.py` modified; the 10–21 Nov evidence folders and the 12–21 Nov receipts untracked (the 19 and 21 Nov ones are committed on the release lane). Also untouched: every stash and every other branch and worktree (`lane/k1-s31-*`, `repair/fe-*`, `fe/k1-fe-s31-env`); the S31-Zero bench unit and its port; `~/K1_Launch_Planning`. Nothing pushed, tagged or flashed.

**Storage.**
- EXPIRE (keep until the B489 radio test has run): `_scratch/20261123-fw-lead-23-nov-fe-release/`. It holds `images/` (3.5 MB: the four stamped bench images; binaries are not committed to git) and `stamped/` (1.1 GB: the stamped export, its private `.git` with objects borrowed from the main repo, and its `.pio` builds), plus logs, commit scripts and messages.
- EXPIRE: `_scratch/20261121-fw-lead-20261121/` (1.5 GB: the 21 Nov export tree and its `.pio` builds). I kept it for the next session's rebuild cache and did not delete it.
- Removed: `/tmp/fwl1123`, `/tmp/fwl1123b` (two 340 MB git exports), `/tmp/fwl1123-cfg.json` and three small `/tmp/fwl-*` comparison files. A second `ssq_storage.py footprint` run confirmed they are gone.
- KEEP: this receipt and the four committed files.

## Needs Captain
1. **Do not pay for the Gx2 boards as the 21 Nov file stands.** Nine signals do not reach the S31 socket `J_S31`. PROPOSAL: one free pad for each. The pads, GPIOs and ADC capability come from `lane/k1-s31-port:docs/forensics/runtime-evidence/20261115-s31-port/pin-check.json`. That check read the 14 Nov v6 file, which has the same nets as today's file.

   | Signal | Free `J_S31` pad | S31 GPIO | Why this pad |
   |---|---|---|---|
   | CC1_SENSE | 13 | 42 | ADC1 input (without CC sense the LEDs never light) |
   | CC2_SENSE | 15 | 43 | ADC1 input |
   | PCM_LRCK (line-in word clock) | 5 | 40 | I2S via the GPIO matrix |
   | PCM_DOUT (line-in data) | 10 | 9 | I2S via the GPIO matrix |
   | I2C_SDA | 21 | 52 | same GPIO as the 9 Nov pin list |
   | I2C_SCL | 23 | 53 | same GPIO as the 9 Nov pin list |
   | SW_USER1_N | 11 | 39 | plain input |
   | SW_USER2_N | 12 | 10 | plain input |
   | HEARTBEAT | 25 | 7 | plain output (the net has no pads today) |

   Spare pads after this: 17 (GPIO44, ADC1), 19 (GPIO45, ADC1), 27 (GPIO38), 28 (GPIO18). Or say which features the FE drops. Not checked on silicon.
2. **Name the FE chip in one dated COURSE line: ESP32-S31 (Gx2) or ESP32-S3.**
3. **Plug the bench K1v2 (B489) into the Mac** for one FW-lead slot. The Bluetooth radio test is built and waiting.

## Ship path (what "shipped" means for this firmware)
1. **Already in source:** the S3 FE release on `lane/k1-fe-release` (rc2, show fixes, AFE2 stage 1, bench colour shift). The Bluetooth candidate `k1_fe_ble` and its two B489 bench-proof envs on `fe/k1-fe-ble-midi` @ `790f269f` (build-only). S31 build envs on two branches. On silicon: only bench builds, on the Main RPL, B489 and the S31-Zero.
2. **Remaining:**
   - (a) Captain: wire the nine signals (table above) or drop features before paying for the boards; name the chip.
   - (b) FW lead, when B489 is on USB: run the comparison with the four stamped bench images already built (two radio-on, two radio-off controls). Flash the radio-on image, check `host_core=1`, pair a phone and capture `:ble_midi`. Compare mic CAL/RMS and Core 0 timing (MabuTrace) between radio on and radio off, with the link idle and busy. Then restore B489's registry build.
   - (b2) Operations Manager: record the BLE role and the radio-in-production go in COURSE, based on that evidence. Then the FW lead merges into `lane/k1-fe-release` and turns BLE on in `k1_fe`.
   - (c) FW lead, once the chip is named S31: pick one S31 route, rebase it onto the release lane, set the pin map from the corrected board, port the BLE peripheral, and update the web flasher.
   - (d) Captain: the first FE boards from the G4 order.
   - (e) FW lead, on that board: prove mic, line-in, LEDs, timing, BLE pairing and web flash; register its MAC; tag `fe-1.0.0-rc3`; rewrite the bring-up sheet.
3. **Who acts:** the Captain for (a) and (d); the Operations Manager for (b2); the FW lead for (b), (c) and (e).
4. **Shipped =** an FE board running a tagged `fe-1.0.0` whose `:build` reports that tag, with BLE-MIDI pairing and the bring-up checks passing and recorded in `docs/hardware/device-build-registry.md`.

## Prompt for the next FW lead session (paste as is)
> You are the FW lead (charter `~/K1_Launch_Planning/00-Governance/team/LEAD-FW-FE-RELEASE.md`). Read `docs/handover/RECEIPT-FE-FW-2026-11-23.md` on `lane/k1-fe-release` first. Work only in `git archive` exports and private-index commits: `GIT_INDEX_FILE=<tmp> git read-tree <branch>`, then `git hash-object -w` and `git update-index --add --cacheinfo` per file, then `git write-tree`, `git commit-tree -p <branch>` and `git update-ref` with the old sha as a guard. The script `_scratch/20261123-fw-lead-23-nov-fe-release/pcommit_from.sh` does this, but that folder is marked EXPIRE and may be gone. The shared checkout `~/SpectraSynq_K1_Firmware` belongs to other sessions: never check out, stash, add or reset there. Run pytest as `/opt/homebrew/opt/python@3.14/bin/python3.14 -m pytest tests/`. Three failures (bootloop "tracked", palette-resolver rtrace, ws registry codegen) are setup problems that also fail on the release lane.
> 1. Census: list `/dev` without the sandbox, `ioreg -p IOUSB -l -w0`, `lsof` on each port, `ssq-hub devices`. MAC `1c:29:04:d0:af:fa` is the S31-Zero bench of another lane: do not open it. Use B489 (`b4:3a:45:a5:89:b4`) only if no other process holds its port, and check the registry before any flash.
> 2. If B489 is free: use the four images in `_scratch/20261123-fw-lead-23-nov-fe-release/images/`, stamped `790f269f`. Check each sha256 against `images/SHA256-and-checks.txt`. If the branch has moved past `790f269f`, or the folder is gone, rebuild the same four envs from a stamped export: `git archive` into the scratch folder, `git init` there, add the main repo's objects as an alternate, set HEAD to the commit, then `git read-tree HEAD`. Flash the radio-on image, capture `[ble_midi] begin … host_core=`, pair a phone or Mac as the BLE-MIDI central, change mode and brightness, and capture `:ble_midi`. Then compare radio on with radio off at the same commit: mic CAL line and RMS, and Core 0 audio timing from the two trace-dev images (counters cannot close a timing claim), with the link idle and busy. Never run a calibration command while music is playing. Evidence goes in `docs/forensics/runtime-evidence/<date>-fe-ble/`. Put back the build the registry names for B489, and update the registry. That build is `f4faf8a9` on `fix/k1-fe-gx-repair-20261108`, sha256 `a80c4574…a70176`, which is not an ancestor of the candidate. Restore it from its own clean export, not from the candidate's `k1_fe_bench_b489`.
> 3. If COURSE now records the BLE role or the chip, act on it: merge `fe/k1-fe-ble-midi` only after step 2 passes and the radio-in-production go is recorded; take the S31 route as in the 16 Nov receipt.
> 4. If a board file newer than `K1-FE-S31-Gx2.epro2` (sha256 `46d6d844…2fa96b`) exists, re-run both scripts in `docs/forensics/runtime-evidence/20261119-fw-gx2-r01-recheck/` and record which of the nine gaps are closed and on which pads.
> 5. Write `docs/handover/RECEIPT-FE-FW-<date>.md` (commit a first write early) and stop.

| Date | Author | Change |
|---|---|---|
| 2026-11-23 | agent:claude (FW lead) | Created (first write). |
| 2026-11-23 | agent:claude (FW lead) | Final: B489 Bluetooth bench envs (790f269f), the 21 Nov merge recorded, could-not-prove, findings, files, storage, ship path, next prompt. |
| 2026-11-23 | agent:claude (FW lead) | Four correctly stamped B489 bench images built and kept, with hashes; next-step prompt and ship path updated. |
