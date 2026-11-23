---
abstract: "S31 bundle, 24 Nov 2026. Captain chose the ESP32-S31 and one bundle for fe-1.0.0. The release line was merged into the S31 line, tests and builds pass, and the S31-Zero bench unit runs the result with his settings intact. Not yet on an FE board."
---

# S31 bundle: what was done and how it was proved

## In plain English

- The Captain's answers (24 Nov 2026, verbatim): chip "S31"; first release "Yes, one bundle"; visual-control fixes "Yes"; backup "Yes"; boards "Yes, JLCPCB has shipped the boards already".
- One branch now carries everything for `fe-1.0.0`: `integrate/fe-s31-bundle-20261124` (head `835326ca`).
  - It holds the S31 port, the visual-control fixes and decisions, colour travel, the Bloom family (mode 39), the 20–21 Nov repair stack, the replay-provenance tools, and everything already on `lane/k1-fe-release`.
  - It leaves out the two rejected experiments: the level trial `7aec453a` and accent prism `6f9384a7`.
- The S31-Zero bench unit runs this image. The Captain's saved look is unchanged.

## What changed

1. Merge `daba2029`: `lane/k1-fe-release` into `lane/k1-s31-bloom-truth`.
   - Mode 38 clash: both flag blocks were kept. The FE and S31 builds keep 38 reserved and 39 Bloom Response. Only the Main RPL A/B bench builds get 38 = SB 3.2.0 Bloom. No build sets both flags.
   - Lower-edge prism keeps its own saturation (decision 2).
   - Two pinned hashes were recomputed for the merged files.
2. Two tests brought in line, both in the merge commit:
   - The mode-count oracle now strips only the bench-only Bloom block, so Bloom Response still counts. The golden count of 24 is unchanged.
   - The shipped-music silence test used to pin the hidden silence veto. `57186d66`, already on the S31 line, removed that veto, so the test now checks the repaired result: no false silence, the lock is published, beats tick, 127 BPM. Bisected: the old assertion first fails at `57186d66`.
3. Cherry-picks `b17a783a` and `835326ca`: replay audio must have verified provenance (host tools only).

## Proof

| Check | Result |
|---|---|
| Commit gate on the merge (full host suite + `pio run -e k1_hardware`) | 2,104 passed, 9 skipped; build SUCCESS |
| Replay/provenance tests after the cherry-picks | 100 passed, 1 skipped |
| S31 builds (`targets/esp32s31/build.sh`) | `k1_s31_zero_bench_trace2` sha256 `77765ea2…`; `k1_fe` (S31 product image) sha256 `8243bc7c…`; no errors |
| S3 build (`pio run -e k1_fe`) | `firmware.bin` 768 KB, sha256 `f5f89a1f…` |
| Flash to S31-Zero (MAC `1c:29:04:d0:af:fa` checked) | read back `git=835326ca env=k1_s31_zero_bench_trace2@esp32s31` (`flash-trace2-835326ca.txt`) |
| Captain's settings after flash (`restore_startup.py verify`) | primary and secondary all equal |
| Frame rate on the unit, music (u43 plan) | 203 / 175 / 156 frames/s against 205 / 176 / 161 before; mixer off / his look / both edges |
| Two-edge render trace, his look, music (u44) | 709 frames; both edges lit and moving (upper 9 % of LEDs lit, lower 13 %); the mic was quiet and uncalibrated, the same as the 23–24 Nov sessions |
| Code reach | the merge adds only `K1_SB320_BLOOM_V1` / `K1_AB_BENCH_V1` code; with both off, `K1_SB320_WARM` and `K1_AB_PAL_MAP` reduce to the old expressions |

## Not checked

- The u44 dump lost 2 of 711 frames over serial, so its CRC does not match. The frame counts and levels above come from the 709 frames received.
- There is no earlier trace of the same look to compare brightness with. Instead, the code-reach check shows the S31 env compiles nothing new.
- The S3 image was built but not run on a device. B489 was not connected.
- The FE board pin map was not set: which board file JLCPCB made is not recorded.

## Ship path

1. **In source and on silicon now:** the bundle branch, flashed to the S31-Zero bench unit (a non-shipping trace image).
2. **Remaining:**
   - (a) Set the S31 pin map from the board JLCPCB shipped. The 23 Nov FW-lead receipt lists nine signals missing from the `J_S31` socket on the 21 Nov Gx2 file, CC sense among them.
   - (b) Port BLE-MIDI to the S31 and run the radio test.
   - (c) Decide DEF-003 (mode 18 freeze exception).
   - (d) Bring-up on the first FE board: mic, line-in, LEDs, timing, BLE pairing and web flash; register its MAC.
   - (e) Tag `fe-1.0.0-rc3`, then `fe-1.0.0`.
3. **Who acts:** the Captain names the board file and supplies the boards when they arrive; the agent does (a), (b), (d) and (e).
4. **Shipped =** an FE board running a tagged `fe-1.0.0` whose `BUILD:` line reports that tag, with bring-up passing and recorded in `docs/hardware/device-build-registry.md`.

## Backup

- `/Volumes/Disk Storage/SpectraSynq-Archive/SpectraSynq_K1_Firmware__branch-backups/k1-fw-unpushed-20261124.bundle`: 18 branches; `git bundle verify` reports a complete history.
- `fx-battery-20261105/`: 4,377 files, byte count identical to the source.
- The 9 Nov stash is pinned as branch `backup/fx-battery-stash-20261109`.
- Nothing was pushed: `synqing/SpectraSynq_K1_Firmware` is a public repository.

| Date | Author | Change |
|---|---|---|
| 2026-11-24 | agent:claude | Created. |
