---
abstract: "Known BLE issues of the Tab5 BLE-MIDI receiver (env k1_fe_s31_ws2812_enc8), committed on 6 Dec 2026 on the Captain's order. Final state: candidate c11 runs on the G02 (MAC 1c:29:04:d0:af:fa) with Tab5 controller 0.1.17. Issue 1 (lost write replies) is OPEN. Read before relying on the Tab5 link."
---

# WARNING: known BLE issues in the Tab5 BLE-MIDI receiver

The receiver works. The Tab5 controls the K1 over BLE-MIDI on three pages (Home, Top Effects, Bottom Effects), including the Performance controls (edge blend, waveform trail speed, streak length, saved shows). The K1 confirms every change, and changes made on the K1 panel reach the Tab5. All radio work runs on core 0.

The receiver is **not trouble-free**. **Source:** Captain, 6 Dec 2026: "Merge into shared code with a clear warning and description of all known BLE issues". Issue 1 is open and its cause is not established.

Image: env `k1_fe_s31_ws2812_enc8`, NON-SHIPPABLE bench image. Never upload it with PlatformIO; install with `g02_app.py`, which writes the app partition only.

Evidence folder (scratch, expires 30 days after last use): `_scratch/20261205-s31-g02-ble-midi-receiver/bench/`.

## 0. What runs on the G02 now (final state, 6 Dec 2026)

| What | Value |
|---|---|
| Receiver image | candidate **c11**, app `g02-performance-c11`, `firmware.bin` sha256 `5b617987f3735176832f8a9e53cd69cc2f58ee722529e9f3aa9ef547130cfa36` (1,544,352 B), ELF `f30af39f1d2de42a9145cb900ea8b9033330d424687b73b08593bb2a2cf30c17` |
| Installed | 6 Dec ~02:58 AWST with `candidate-c11/g02_app.py install`, app partition only, on top of the c11 standard image |
| c11 standard image under it | `k1_s31.bin` sha256 `ed32fa1d06e427fabea8e25afc8df3f97882fb6dfe1493384eb3e0c302c5eb2c` (1,084,032 B), ELF `76ab5b4d0c7961b6cb23b63d59b3bd8928781cead23083da86be8b32d21d2850`, flashed 02:53 with `flash_fe_g02.sh` |
| Rollback | `candidate-c11/g02_app.py rollback`; old sectors in `~/K1_Rollback_Images/S31Z-D0AFFA/dash-5b617987f3735176/` |
| Tab5 | Launcher 0.38.0-j15-rf3; app `/sd/apps/k1_dashboard/k1_dashboard.papp` = controller **0.1.17** (Home, Effects, Performance v1) |

c11 = this lane's receiver c7, the c9 review fixes (section 9), the Tab5 project's Performance v1 (c8, section 10) and the c10/c11 merge fixes (section 10).

**c11 was built from the shared working tree**, which also held other lanes' uncommitted work, including the Bloom lane's rewrite of `effects/light_mode_bloom.cpp` with the c8 streak draw hook. The commit does not contain that file. A build of the commit therefore does not reproduce the c11 hashes, and without the hook the streak-length control changes a stored value but draws nothing (section 10).

## 1. OPEN: write replies from the Tab5 go missing

**What happens.** The K1 sends each record to the Tab5 as a BLE write that needs a reply. Sometimes that reply never arrives.

- c6 waited forever for the reply. The radio worker froze until the Tab5 dropped the link after 5 s, or until the 30 s BLE timeout fired.
- Since c7 the K1 waits at most 1.5 s, then drops the link itself and reconnects. Answered writes took at most 172 ms (c11), so 1.5 s leaves more than 8 times that margin.
- `DASH_RADIO` reports `write_timeouts=` and `write_resp_max_ms=`.
- Since c9, 3 timeouts in a row with no answered write between them give the Tab5 a 30 s backoff.

**How often.** It varies by run; it is not fixed by c11.

- c7, 30-minute soak: 4 (at discovery, about minute 13, just after the forced reconnect at minute 20, about minute 29), i.e. some in steady use.
- c11: 2 in 20 forced reconnects (`repro-c11`), 1 during the recovery tests just before the soak, **0 in the 35-minute soak** (34 edits, 2 forced reconnects), then 1 during the settings restore that followed (about 8 minutes of knob steps).
- 3 of the 4 c11 cases came 3-6 s after a fresh link-up, while the K1 was sending the session snapshots; the restore case came mid-session. That is an observation, not a cause.
- The Tab5's own log shows no error when a reply goes missing. Its only Bluetooth error, `E BT_BTC: btc_gatts_arg_deep_copy 12, invalid length`, appears at every disconnect, forced or not, so it does not single these cases out.

**What the user sees.** The link drops for 3-10 s. A knob turn made in that gap is lost: 1 of 34 soak edits on c7. After reconnecting, the Tab5 shows the K1's true values again.

**Which side loses the reply is not known.**

- The Tab5 app only sees writes as events after its BLE stack has handled them (`platform/papp/ble_link.cpp`, `PAPP_BLE_EV_WRITE`). It cannot hold back the reply, so the reply comes from the Tab5 Launcher / ESP-Hosted / C6 path.
- In one case at minute 20 of the c6 soak, the Tab5 acted on the K1's write (it answered the Effects HELLO with WELCOME). The reply to that same write never reached the K1.
- The K1 kept receiving the Tab5's other messages throughout (`rx_notify` rising).
- NimBLE host statistics are not enabled on the K1, so the K1's ATT replies received cannot be counted.
- A capture with continuous Tab5 screenshots of its radio page ("RX / K1 WRITES") never caught a timeout: 0 in 15 reconnects. The screenshot traffic changes the Tab5's timing.

**Timestamps for the Tab5 team** (seconds from the log start):

| Log | Events |
|---|---|
| `bench/after-full/k1.log` (c6) | 72.3 s (APPLIED unanswered; 30 s timeout drop at 102.4 s, reason 534); 153-157 s (`no_welcome`); 1759.2-1764.4 s (Home + Effects snapshot stalled, worker frozen 5 s, Tab5 dropped, reason 531) |
| `bench/repro-c7/k1.log` (c7) | 88.2 s, 105.1 s (a third, counted by `write_timeouts`, fell in the unlogged restore session before this run) |
| `bench/after-c7/k1.log` (c7) | 561.9 s (discovery after radio-on), 1462.3 s, 1772.4 s (just after the forced reconnect at minute 20), 2177.0 s |
| `bench/repro-c11/k1.log` (c11) | 107.9 s (gen 31), 147.3 s (gen 45): `write response timeout 1500 ms -> disconnect` |
| `bench/after-c11/k1.log` (c11) | 7.2 s (gen 49, recovery tests before the soak, 3.7 s after link-up); none in the soak (radio on from 418 s to the end) |
| `bench/restore-final/k1.log` (c11) | 270.9 s (gen 63, mid-session during the settings restore; link back at 273.9 s) |

**Next step.** Trace the Tab5 side at the HCI level during a reconnect burst (`/tab5-hosted-ble-debug`), or enable NimBLE statistics on the K1 to count ATT write responses received.

## 2. Slow reconnects

After a drop, the K1's first connection attempt sometimes hangs about 6 s and fails (`connect_fail` in `DASH_RADIO`), then the next scan connects. Once (c6, about 157 s), the Tab5 did not answer the K1's HELLO after a reconnect. The K1 reported `no_welcome`, the Tab5 dropped the link, and the next connection worked.

Typical resync is 3-6 s; on c11, 20 forced reconnects resynced in 3.0-10.1 s. The same `no_welcome` case happened on c11 at the soak's forced reconnect at minute 10 (`after-c11/k1.log` 1194-1199 s): the Tab5 never answered six HELLOs, dropped the link (reason 531), the K1's next attempt failed once, and the link was back after 16.7 s. The worst seen on any candidate was 10-17 s. Every case recovered without help.

## 3. Line-in audio drops while BLE connects (fixed since c7)

Setting up a BLE connection held the line-in capture task (`pcm_cap`, priority 2, core 0) off for up to about 5.5 ms. The radio stack outranks it on core 0, and the radio must stay on core 0.

The old line-in DMA cover was 3.75 ms: 4 descriptors, of which the IDF 6.1 driver queues `desc_num - 1`, each 60 frames at 48 kHz. On c6 that dropped 1-3 buffers in 7 of 20 reconnects.

Every S31 FE image (`K1_PLATFORM_S31`: `k1_fe_s31_ws2812`, `k1_fe_s31_ws2812_enc8`) now uses 16 descriptors (18.75 ms cover). The older S3 Main RPL probe envs that also build `audio/k1_pcm1808_input.cpp` keep 4. The line-in lane asked for this: on the standard image a top-edge settings save also dropped one buffer (`ring_drop=60`). The line-in lane's render check on c7 showed no change to the line-in picture; the line-in code is otherwise unchanged.

Results: c7, 0 overruns in 20 reconnects and in a 35-minute soak with music. c11, 0 overruns and 0 dropped buffers in 20 reconnects and in the 35-minute soak (no music); ring high-water 1,320 (c7: 1,020-1,140). Two windows outside the soak read a line-in gap over the cover: 20,562 µs (the recovery tests and a long trace dump, before the soak) and 20,939 µs (the settings restore after it). Both windows held settings saves; no soak window did (the soak edits bottom brightness, which is not saved), and every soak window stayed at or under 5,667 µs. The overrun counters (`ovf`, `ring_drop`) stayed at 0 in both, but they count overflow only. Before the DMA change, the line-in lane saw a top-edge save drop one buffer on the standard image.

**Save check (6 Dec, `bench/save-gap/`, criteria in `criteria.txt` before measuring).** Two 2-minute legs on c11. In both, the frames the line-in reader received were counted against time. Leg A had no saves; leg B had 8 saves.
- Leg A: 48,000.5 frames/s (fit error 3.8).
- Leg B: 47,984.6 frames/s; the read gap reached 20.7 ms; 0 overruns.
- The shortfall is about 1,860 frames, or about 230 frames (4.8 ms) per save.
- A 20 ms skip would be 960 frames per save, so **saves do not skip 20 ms of audio**.
- The ~5 ms per save is about 4 times the fit error, so it may be real. This check cannot tell a real loss from host timing, so its cause is not established. The save path is the same on the standard image.

`[PCMOVF]` prints `read_gap_max_us` (since the last print) and `dma_cover_us`.

**Watch item.** On c8, after about 4 hours of the Captain's own use, `[PCMOVF]` showed `ring_drop=300 hw=2040`: the line-in ring filled once, which means its consumer stalled for about 40 ms. The cause is not established. Not seen on c11 so far.

## 4. Edits that arrive just before a link drop stay applied

If the K1 has received and applied a Tab5 edit when the link drops, the edit stays. The Tab5 picks up the K1's real value from the snapshot after it reconnects. **Source:** Captain, 5 Dec 2026, choosing "Keep it applied (Recommended)" when asked what should happen to an edit the K1 received just before a drop. An edit that had not reached the K1 when the link dropped is not resent.

## 5. Heavy core-0 work starves the radio worker

The radio worker runs at idle priority on core 0, below the audio main loop, by design ("audio precedence").

Anything that keeps the main loop busy for seconds stalls BLE replies. The Tab5 then drops the link after 5 s. Seen with the bench-only render-trace dump (`:rtrace_dump`), which prints about 20 s of data. Avoid long serial dumps while the Tab5 is linked.

## 6. Main loop runs slightly long with the radio on

With the radio on, the main loop often takes just over 10 ms: worst 14 ms on c7, never over 20 ms. With the radio off the worst was 9 ms. Audio and LED timing were unchanged on c7: render 7 ms median and 8 ms worst in both legs, `SYSTEM_FPS` 132-140, 0 audio overruns. On c11 (no music): worst main-loop gap 13.3 ms with the radio on against 9.1 ms off, never over 20 ms in the soak; render 5 ms median, 6 ms p99 on both legs; `SYSTEM_FPS` 135.0 on against 134.8 off. The pre-soak window above also held one 50.8 ms main-loop gap; its cause was not isolated.

## 7. Bottom-edge settings are lost on every restart

The bottom edge's settings live in RAM only. Every restart (a flash, `flash_fe_g02.sh`, a crash) brings the bottom edge back to its defaults; top settings, Looks and saved shows persist. This is how the standard image behaves too, not a receiver fault. After any restart, put the Captain's settings back with `tools/restore_settings.py --target captain-settings-20261206-0200.json` and then the edge blend (section 11).

## 8. Tab5-side events seen (not caused by the K1; unexplained)

- About 01:58 on 6 Dec the Tab5 Launcher reset itself (watchdog). The K1 dashboard app had to be started again.
- During the c10 soak's radio-off leg the Tab5 app exited to the Launcher, so that soak measured nothing on its radio-on leg. Since then the bench tools check that the app is running and restart it before any key press (keys sent to the Launcher land in its search box).
- In the c11 soak (edit 17, `after-c11/tab5.log` about 1512-1518 s) the Tab5 sent a Bottom Effects mood change instead of Home bottom brightness, although the bench sent the same keys as for the other 31 edits and the Tab5 screenshot showed the Home page. The Unit 8Encoder re-baselined during that key sequence (it re-baselines often). Cause not established.

## 9. c9: fixes from the independent review (in the commit)

An independent code review of everything changed since c4 ran on 6 Dec 2026 and found 1 severe, 2 medium and 4 minor defects. All are fixed. c11 on the G02 carries all of them.

1. **Severe, reply merging** (`k1dash::coalesce_index`, used by `k1_fe_dashboard_fe.cpp` `sink_emit`). A newer reply could replace an older one behind a queued K1-side change report for the same field, so the Tab5 ended on the stale value; a REJECT could also overwrite an unsent APPLIED. The search now stops at the first queued record for the field. 9 host checks (`dashboard_host.cpp`, `reply_coalescing`), including the review's exact scenario.
2. **Medium, no backoff after repeated write timeouts.** After 3 write timeouts with no answered write between them, the peer gets the 30 s backoff.
3. **Medium, backoff after transient failures.** The 30 s refusal backoff applies only when an identity was actually read and judged not admissible.
4. **Minor, backoff wrap.** The refusal backoff is cleared when it expires, so it can no longer switch back on after about 24.9 days.
5. **Minor, writes after a local disconnect.** No writes are attempted after a local disconnect.
6. **Minor, gap counter.** `read_gap_max_us` is read and cleared in one atomic step. It also counts 20 ms read timeouts, so it can exceed the cover with nothing lost; `ovf` and `ring_drop` are the loss counters.
7. **Minor, reply timing.** `write_resp_max_ms` is timed at the reply itself.

## 10. c8 Performance v1 and the c10/c11 merge fixes (in the commit)

c8 came from the Tab5 project (`~/Documents/Codex/2026-12-04/new-chat-3/outputs/g02-performance-c8/`, built on c7, receipt `hardware_tested: false`). It stayed on the board on the Captain's word. **Source:** Captain, 6 Dec 2026: "Unless you feel otherwise, I don't see why c8 should not stay." It was folded into the shared code rather than replaced:

- Performance v1 (channel 13): pair occupancy, edge blend, waveform trail speed, streak length, RECALL and SAVE of 5 paired shows (`network/k1_fe_performance_v1.h`, `performance_apply` in `k1_fe_dashboard_fe.cpp`).
- c10: RECALL and SAVE replies are never merged in the reply queue (each is a distinct user action); the waveform speed write goes through `control/k1_fe_effects_apply.h`, so the generated tunable registry keeps `VP_WAVEFORM_SHIFT_RATE`.
- c11: the streak-length state lives in `effects/k1_performance_streak.h` (header-only), so the receiver and the preset code build and link without the Bloom file.
- **Not committed:** the 3-line Bloom streak draw hook. It sits only in the Bloom lane's uncommitted rewrite of `effects/light_mode_bloom.cpp`, which is frozen by `test_lever2_no_effect_retune`. Whoever commits the Bloom rewrite must keep those lines; until then a build of the commit stores the streak length but does not draw it.

## 11. Results on c10/c11 (6 Dec 2026)

| Check | Result | Evidence (`bench/`) |
|---|---|---|
| Host runner (receiver vs Tab5 0.1.10, 0.1.11 and the live 0.1.17 codecs, sanitizers, device maths, streak overlay, paired show storage with file faults) | 19/19 | `logs/export-host.log` |
| Export of HEAD plus exactly the committed files: both images build, pytest | builds clean; 2,139 passed, 6 failed, all export artefacts (no `.pio` library copies, untracked-file check) | `logs/export-*.log` |
| Controls on c11, Tab5 0.1.17 | Home 10/10, Bottom Effects 4/4, Top Effects 4/4; Performance: edge blend and streak pass, waveform speed moved and came back on the K1's own APPLIED values (8192 -> 8260 -> 8192); the K1's tunable readout is not built into enc8, so the tool marks it unproven | `controls-c11/`, `controls-c11-top/` |
| 20 forced reconnects on c11 | 20/20 resynced (3.0-10.1 s), 0 overruns, 0 dropped buffers, 0 worker stalls, `write_resp_max_ms` 172, 2 write timeouts | `repro-c11/` |
| Controls lane's 42-check on the standard image (c10 and c11) | 41/42. Step 40 (thumb nudge with nothing picked) now loads saved show 1 of 3, because the Captain saved 3 shows through the Performance page; the test still assumes no saved shows. Correct behaviour, stale test expectation (controls lane's tool). The controls lane then taught the test to accept a saved-show load (`bbf5a2c2`); the c11 run re-checks 42/42. | `sidefx-c10/`, `sidefx-c11/` |
| c11 soak, 5 min radio off + 30 min radio on, no music (criteria written in `after.json` before measuring) | Radio callbacks and worker on core 0 in all 39 samples; Bluetooth interrupts on CPU 0 only; `nimble_host`, `btdm`, `esp_timer`, `ble_remoted` on core 0, `led_task` alone on core 1. Audio: 0 overruns, 0 dropped buffers, `[PCMRS]` PASS throughout. `SYSTEM_FPS` 135.0 on vs 134.8 off. Render frame p99 6 ms on and off, 0 gaps over 20 ms. Main loop: 0 gaps over 50 ms in the quiet windows; worst 13.3 ms on vs 9.1 ms off (limit +5 ms). Write timeouts 0, answered writes at most 172 ms. Lost / failed / overflowed sends: 0 during the soak. Edits: 31 of 32 moved bottom brightness and came back, Tab5 key to K1 APPLIED 42-211 ms (median 113 ms); edit 17 landed on a different Tab5 control (Bottom Effects mood, moved and restored, confirmed by the K1) although its keys and the page matched the other edits; not a radio loss, cause not established (section 8). Forced reconnects: 16.7 s (Tab5 `no_welcome`, section 2) and 5.6 s, limit 60 s. **Failed as written:** one pre-soak window read a 20.6 ms line-in read gap against the 18.75 ms limit; overrun counters stayed at 0, but whether audio was skipped is not established (section 3). **Not measured:** the music checks (`[PCMCAN]` level, edge brightness): no audio through the Mac speakers, so c11 has no music soak; c7 does. Recovery: Tab5-pending pass (resync 3.4 s, no resend, next turn works); K1-pending: precondition not met (the K1 had already answered), K1 and Tab5 agreed after the resync. | `after-c11/` |
| Physical (Captain) | Tab5 knobs on Home/Top/Bottom reached the K1 (c7); real K1 panel presses reached the K1 and 20 K1-side changes reached the Tab5 (c8) | `physical-c7c/`, `panel-check2/`, `panel-check3/` |

Settings after the bench were put back to the Captain's 6 Dec 02:00 state (Home 27,34,5174,20,2,5174,1894,6,3,0; Top Effects 6,491,0,16383,819,6553,0,0; Bottom Effects 6,5734,0,16383,2457,3277,0,0; edge blend 0.22). **Source:** Captain, 6 Dec 2026 (~01:00), on the settings: "Leave it as is". Restored through the Tab5 on 6 Dec 03:46-03:54 AWST (`bench/restore-final/`) and read back from the K1: Home, Top Effects and Bottom Effects equal the target on both the K1 and the sent side, `edge_str=0.220`, `save_pending=0`, running ELF `f30af39f…`. The bottom-edge values are lost at the next restart (section 7).

## 12. Not implemented / version notes

- Tab5 0.1.12+'s optional RSSI report (`S31_LINK_DIAGNOSTICS_V1`, K1 to Tab5, channel 14) is not implemented on the K1.
- Top Prism SET is rejected while `VP_FIX_PRISM_DEFAULT_OFF` is set at runtime.
- `LED_FPS` reads 0 after 71.6 minutes of uptime: `last_frame_us` is `uint32_t` in `SPECTRASYNQ_K1_FIRMWARE.ino` and wraps. The LEDs keep running. Not caused by the receiver.
- Between 11:25 and 12:00 on 5 Dec the K1's top settings changed while no logger was attached. The changed fields match Tab5 knob turns. Saves survive a restart.
- `[FESTATE]` `p_applied` and `:smart_status` `SMART_APPLIED_MODE` keep the auto-pilot's last pick after the auto-pilot is switched off (6 Dec: 14 while the selected and rendered top mode is 27). With auto-pilot and visual hooks off, the frame renders `CONFIG.LIGHTSHOW_MODE` (`p_mode`).
- The merged builds recorded on 6 Dec before c10 (c9-merged; patch, per-file hashes and both images) are in `_scratch/20261205-s31-g02-ble-midi-receiver/candidate-c9-merged/`. They were never flashed; c10 and c11 replaced them.

## 13. Open items (6 Dec 2026)

1. Issue 1: Tab5 write replies go missing; side not established. Next: NimBLE statistics on the K1 (count ATT write responses) or an HCI trace on the Tab5's C6 path (`/tab5-hosted-ble-debug`).
2. Line-in during a settings save: checked; no 20 ms skip. A possible loss of about 5 ms per save remains unattributed (section 3). It affects the standard image's save path too, so it belongs to the line-in/controls lanes, not to the receiver.
3. Tab5-side: Launcher reset, app exit, edit 17 (section 8).
4. The Bloom streak draw hook is not committed (section 10).
5. c11 has no music-driven soak; c7 has one.

---
**Document Changelog**

| Date | Author | Change |
|------|--------|--------|
| 2026-12-06 | agent:claude (G02 BLE-MIDI receiver) | Save check (`bench/save-gap/`): settings saves do not skip 20 ms of line-in audio; a possible ~5 ms per save remains unattributed. Open item 2 updated. |
| 2026-12-06 | agent:claude (G02 BLE-MIDI receiver) | After review of `45969c9a`: the line-in gaps during settings saves are no longer called harmless (open item); edit 17's cause marked not established; the 5 Dec 11:25-12:00 settings note and the c9-merged record pointer restored; `p_applied` note; section 13 open items. The controls lane's 42-check now reads 42/42 on the c11 run (their `bbf5a2c2`). |
| 2026-12-06 | agent:claude (G02 BLE-MIDI receiver) | Rewritten at commit with the final state: c11 on the G02, Tab5 0.1.17, c8 Performance v1 fold-in, c10/c11 fixes and results, 42-check step 40, bottom-edge RAM-only, Tab5 Launcher reset and app exit, c8 `ring_drop=300` watch item, Bloom hook not committed. Issue 1 stays OPEN. |
| 2026-12-06 | agent:claude (G02 BLE-MIDI receiver) | Created at merge, on the Captain's order ("Merge into shared code with a clear warning and description of all known BLE issues"). Section 9: pre-merge review fixes (c9) and the merged build hashes. |
