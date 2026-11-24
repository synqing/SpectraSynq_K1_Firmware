---
abstract: "Result, 24 Nov 2026: the recommendations of 'K1 S31 deep analysis findings' (Captain's document) executed on integrate/fe-s31-bundle-20261124. F1 fixed in 354cdac2 and stressed on S31 silicon (162 flash saves while rendering, every park freshly acknowledged, 0 timeouts, 0 resets); F2 measured, no change needed; F3/F4/F5 done; .clang-tidy committed; CodeChecker cross-file run found nothing new to fix; one new gap found (three flash writers that never take lock_leds). CodeQL removal on synqing/K1-10 prepared but blocked by the permission check."
---

# Deep analysis recommendations: what was done

| Item | Outcome | Evidence |
|---|---|---|
| **F1** `lock_leds()` handshake | **Fixed** (`354cdac2`). `lock_leds()` stores the halt, issues a `seq_cst` fence, then waits for `k1_render_park_acks` to advance (100 ms cap, fail-open as before); the render loop fences between clearing `render_thread_parked` and re-reading the halt. | Second S31-Zero (MAC `1c:29:04:d0:b8:92`), image `k1_s31_zero_bench_im73d_lockprobe` (`[LOCKLEDS]` per park): `sessions/hammer-1` 100 `:save_show` at 150 ms → 100 saved, 100 fresh acks, wait 0.49 / 2.45 / 5.28 ms (min / median / max), 0 timeouts; `sessions/hammer-burst` 100 sent 10 ms apart → 62 taken (the rest dropped at the serial input), 62 fresh acks, wait 0.58 / 1.68 / 5.70 ms, 0 timeouts. No reset, panic or watchdog line in either. The stale-flag case (lock entered with `render_thread_parked` already true) occurred 0 times in 162 locks, so the old code's failure did not show here; the fix is shown working, the race is not shown firing. |
| **F2** GDFT `mag2` → `int32_t` | **No change needed (measured).** Host run of the real lane4 step and `process_GDFT()` on full-scale sine, square, DC and alternating inputs, 71 bins, 4,828 cases: worst `mag2` 1.008e11 (bin 0, square), worst `sqrt` 3.17e5; overflow threshold 4.61e18 (4.6e7× headroom); 0 recurrence wraps; 0 mismatches against the core's own output. | `_scratch/20261124-im73d-s31z/f2/run_mag2_bound.py` |
| **F3** `blocking_flash()` | **Deleted** with its `extern` and host stub (no callers). | `354cdac2` |
| **F4** edge-mixer shift | **False positive kept**, `NOLINTNEXTLINE` with the reason. (CodeChecker's clangsa still reports it; clangsa ignores NOLINT.) | `director/k1_edgemixer.cpp` |
| **F5** `memcmp` of `CONFIG` | **Fixed**: the snapshot is `memcpy`'d, so padding compares like with like. | `visual/lightshow_modes.h` |
| `.clang-tidy` | **Committed** at `SPECTRASYNQ_K1_FIRMWARE/.clang-tidy` (the sweep profile) with `bugprone-throwing-static-initialization` off. | `354cdac2` |
| CodeChecker cross-file | **Installed and run** (6.29.3, venv `~/_scratch/k1-tool-sweep/cc-venv`; CTU on 81/81 units). No new real defect. New items: the F4 shift (false positive); `visual/led_utilities.h:3102` compares an array with `nullptr` (always false, dead half of a condition); the rest style or vendor code. | `~/_scratch/k1-tool-sweep/out/ctu.sarif`, `run-ctu.sh` |
| CodeQL on `synqing/K1-10` | **Not removed: blocked by the permission check.** Cause confirmed: the workflow calls `github/codeql-action/.github/workflows/codeql.yml@v3` as a reusable workflow, which has no `workflow_call`; every weekly run since 6 Sep fails with 0 jobs (e.g. 42468760222, 43703542860, 45013513010). The repo is private, so CodeQL also needs paid Code Security. A working YAML for a public repo is at `_scratch/20261124-im73d-s31z/codeql/codeql.yml`. | `gh run list -R synqing/K1-10` |
| CodeSkeptic / CoreTrace | **Declined.** Unvetted binaries (2 stars, very new) that the safety check already refused to run; CodeChecker CTU now covers cross-file analysis. | |
| Other `volatile` hand-offs | **Reviewed.** None are in the `k1_fe` image (`k1_sync_link.cpp`, `k1_usb_audio_input.cpp`, `ble_remoted_central.cpp` not in its sources; `k1_show_skip_until_ms` behind a flag it does not set). For other envs: the sync-link edge and stream rings publish a 64-bit slot then a head index with no ordering (likely bug); fix with an atomic head (release/acquire) and a critical section for the 64-bit slot. | read-only review |

## New finding (not in the document)
**N1: three flash writers never take `lock_leds()`** (confirmed by reading the code): preset slots (`control/k1_effect_queue.cpp:432 slots_write_file`), the show file (`control/k1_show_state.cpp:302`, written after `save_config_checked()` has already released the lock), and look tables (`visual/k1_look_file.h:419/450`). So the document's premise "lock_leds guards every flash write" does not hold, and a preset save never parks the render task. Not changed: `k1_effect_queue.cpp` is compiled by host tests without `globals.h`, so the guard needs a small header both sides can include. Whether ESP-IDF 6.1 already stalls core 1 during these writes on the S31 is still unchecked.

| Date | Author | Change |
|---|---|---|
| 2026-11-24 | agent:claude | Created. |
