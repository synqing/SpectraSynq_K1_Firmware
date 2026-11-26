# S31 bench unit (MAC 1c:29:04:d0:af:fa, port 12401) restart on 26 Nov 2026: investigation

## Conclusion

CAUSE (hardware, not firmware): at 21:43:33.4 the USB3 hub that carries this board dropped off the Mac and came back at 21:43:35.8. Every device on it lost power and data for about 2.4 s: this S31 board, the Main RPL board on port 1301, and a DJI Pocket 3. The S31 unit rebooted from that power loss and its millis counter shows boot at 21:43:36.2. No test session opened the port at that time.
What is NOT captured: the reset reason of that boot. No session was recording between 20:53 and 22:11, so the `BOOT_LOOP_GUARD: reset_reason=N` line printed at boot was never logged. Power loss would give reset_reason=1 (POWERON) but that value was not observed; it is inferred from the USB evidence. [INFERENCE]
What is NOT determined: why the hub dropped. The log shows the hub detach recurring 50 times from 21:12 to 21:43 (count of "Total Attached Devices <0>" lines) (list in section 4). Its trigger is not in any file read. [HYPOTHESIS] only.

## 1. Timeline: unit millis vs host time, every session folder with a session.json

Method: `[HOPLOG] ARMED` is echoed live when `:hoplog_arm` runs, and the same session's `start_ms=` field is the unit's millis at that arm. So boot time = (session start_epoch + echo time) minus start_ms. Lines `F,<idx>,<millis>` and `end_ms` are NOT live (they are dumped after capture), so they are not used for boot time. Folders without session.json (camtest, golden, host-test, fe-unchanged) hold no serial session.

| session | start (local, 26/27 Nov) | unit millis at hop-log arm | implied boot (arm echo time minus millis) | boot text with reset_reason captured | note |
|---|---|---|---|---|---|
| 1795696520.8598669 | id0 | 11-26 20:35:20 | no live anchor | - | no |  |
| 1795697269.504249 | room0 | 11-26 20:47:49 | 15079 | 20:47:43.442 | no | stable_clear at t=3.959 |
| 1795697377.856522 | modecheck | 11-26 20:49:37 | no live anchor | - | no |  |
| 1795697514.135186 | a-room-128 | 11-26 20:51:54 | 273911 | 20:47:43.465 | no |  |
| 1795702317.8841212 | a-dense-128 | 11-26 22:11:57 | 1709532 | 21:43:36.183 | no | stable_clear at t=0.057 |
| 1795702404.020643 | a-mid-128 | 11-26 22:13:24 | 1795670 | 21:43:36.205 | no |  |
| 1795702489.938376 | a-sparse-128 | 11-26 22:14:49 | 1881590 | 21:43:36.176 | no |  |
| 1795702591.293924 | x-mode18-a-sparse-R | 11-26 22:16:31 | 1982945 | 21:43:36.191 | no |  |
| 1795702676.795302 | x-mode18-a-sparse-halfR | 11-26 22:17:56 | 2068445 | 21:43:36.197 | no |  |
| 1795702762.443549 | x-mode18-a-dense-R-probe | 11-26 22:19:22 | 2154095 | 21:43:36.184 | no |  |
| 1795702792.81376 | x-mode18-a-dense-R | 11-26 22:19:52 | 2184463 | 21:43:36.176 | no |  |
| 1795702901.052978 | x-mode18-a-room-R | 11-26 22:21:41 | 2292703 | 21:43:36.184 | no |  |
| 1795703054.089685 | vps | 11-26 22:24:14 | no live anchor | - | no |  |
| 1795703229.047318 | c-sparse-R | 11-26 22:27:09 | 2625208 | 21:43:36.214 | no |  |
| 1795703319.915668 | c-sparse-128 | 11-26 22:28:39 | 2716070 | 21:43:36.249 | no |  |
| 1795703410.494194 | c-sparse-halfR-probe | 11-26 22:30:10 | 2806648 | 21:43:36.213 | no |  |
| 1795703445.40021 | c-sparse-halfR | 11-26 22:30:45 | 2841553 | 21:43:36.218 | no |  |
| 1795703536.339128 | c-dense-R-probe | 11-26 22:32:16 | 2932498 | 21:43:36.236 | no |  |
| 1795703571.004298 | c-dense-R | 11-26 22:32:51 | 2967156 | 21:43:36.250 | no |  |
| 1795703660.916957 | c-room-R | 11-26 22:34:20 | 3057073 | 21:43:36.220 | no |  |
| 1795703752.088157 | d-kick-bloom | 11-26 22:35:52 | 3149046 | 21:43:36.226 | no |  |
| 1795703808.729578 | d-kick-hybrid | 11-26 22:36:48 | 3205686 | 21:43:36.260 | no |  |
| 1795703865.96278 | d-sparse-bloom | 11-26 22:37:45 | 3262911 | 21:43:36.214 | no |  |
| 1795703957.6036081 | d-sparse-hybrid | 11-26 22:39:17 | 3354546 | 21:43:36.263 | no |  |
| 1795704049.242203 | d-mid-bloom | 11-26 22:40:49 | 3446181 | 21:43:36.246 | no |  |
| 1795704140.832438 | d-mid-hybrid | 11-26 22:42:20 | 3537771 | 21:43:36.272 | no |  |
| 1795704232.311702 | d-dense-bloom-probe | 11-26 22:43:52 | 3629248 | 21:43:36.270 | no |  |
| 1795704268.086151 | d-dense-bloom | 11-26 22:44:28 | 3665024 | 21:43:36.265 | no |  |
| 1795704359.0906339 | d-dense-hybrid-probe | 11-26 22:45:59 | 3756021 | 21:43:36.249 | no |  |
| 1795704394.5290759 | d-dense-hybrid | 11-26 22:46:34 | 3791466 | 21:43:36.239 | no |  |
| 1795704485.5368068 | d-kick-prism3-bloom-probe | 11-26 22:48:05 | 3882471 | 21:43:36.248 | no |  |
| 1795704521.3134809 | d-kick-prism3-bloom | 11-26 22:48:41 | 3918246 | 21:43:36.267 | no |  |
| 1795704578.0294669 | d-kick-prism3-hybrid-probe | 11-26 22:49:38 | 3974961 | 21:43:36.227 | no |  |
| 1795704613.752416 | d-kick-prism3-hybrid | 11-26 22:50:13 | 4010684 | 21:43:36.228 | no |  |
| 1795704685.2746801 | restore1 | 11-26 22:51:25 | no live anchor | - | no |  |
| 1795705737.382139 | restore2 | 11-26 23:08:57 | no live anchor | - | no | stable_clear at t=1.504 |
| 1795706809.789824 | verify-final | 11-26 23:26:49 | no live anchor | - | no | stable_clear at t=0.222 |
| 1795717000.8988311 | e-room-22 | 11-27 02:16:40 | 10232040 | 23:26:21.260 | no |  |
| 1795717056.175615 | restore3 | 11-27 02:17:36 | no live anchor | - | no |  |

Reading the table:
- Boot A = 20:47:43.4 (room0, a-room-128). Equals the flash finish: `flash-bloomlab-1b149b15.txt` mtime 20:47:43, esptool "Hard resetting". Deliberate.
- Boot B = 21:43:36.2, identical (within 0.1 s) for 29 sessions from a-dense-128 (22:11:57) to d-kick-prism3-hybrid (22:50:13). So the unit did not reset when any of those sessions opened the port, and did not reset once between 21:43:36 and 22:50.
- No session exists between a-room-128 (ended 20:53) and a-dense-128 (started 22:11:57). The restart happened inside that unrecorded gap, so no session could have caused it.
- Boot C = 23:08:48 (restore2, deliberate restart) and 23:26:21 (reflash of 09a921c9; e-room-22 anchors to it). macOS log confirms both: device 0x124000 removed at 23:08:48.439 and 23:26:20.853, and no other 12401 removal between 21:44 and 23:30.
- modecheck: its start_ms=15079 equals room0's arm value; it is a stale status field, not live uptime. Not used.
- Same firmware before and after the restart: every BUILD line in room0, a-room-128 and a-dense-128 is `git=1b149b15 epoch=1795697180`. So it was not a reflash with a different image.

## 2. Did opening the port reset the unit?

`tools/sess.py` docstring says "Opening the USB serial port resets the chip" and opens with `serial.Serial(port,115200,timeout=0.05)` (default DTR/RTS). Evidence on 26 Nov says it did not, on this unit, at any of the 29 anchored sessions 22:11-22:50: millis continue across every session start (table, boot B constant). a-dense-128 shows 28.49 min uptime at its own start. Also at session start `BOOT_LOOP_GUARD: stable_clear=1` appears at host t=0.057 in a-dense-128, in a burst with stale `[AP]` lines (same timestamp): backlog delivered on open, not a fresh boot (a fresh boot would show uptime near 0 in the hop-log; it shows 28 min).
Process check: no other tool had port 12401 open near 21:43. Searched `SB-MainRPL/receipts/stageH/serial.log` (port 1301, MAC B4:3A:45:A5:87:90, a different board) and `restructure/state/runs/*.jsonl` / `restructure/device/runs/`: the restructure loop references 12401/af:fa only in documentation and iteration records, with no event at 21:43 (files modified 21:30-21:50 there are the host gate builds `gate-host-20261126-212917` and `-214443`, no serial port).

## 3. Boot text captured by any session?

Searched every serial.log for `BOOT_LOOP_GUARD: reset_reason`, `reset_reason`, `rst:`, `ESP-ROM`, `Guru`, `panic`, `abort`, `wdt`, `Brownout`. Hits: none except `BOOT_LOOP_GUARD: stable_clear=1` (room0 t=3.959, a-dense-128 t=0.057, restore2 t=1.504, verify-final t=0.222) and the `BUILD:` replies to the session's own `:build` command. No boot banner, no reset reason, no panic or brownout text exists for 21:43. Panic/watchdog/brownout are therefore not positively excluded by firmware text, but the independent USB evidence below explains the reboot fully.

## 4. USB and Mac evidence

macOS unified log (`/usr/bin/log show`, 21:35-21:50, saved in the scratchpad, not in the repo): the two ESP32 USB-JTAG devices at location 0x124000 (= usbmodem12401, this board) and 0x130000 (= usbmodem1301, Main RPL board) are removed within 12-30 ms of each other, repeatedly, and re-added about 3.3 s later:
- 21:43:33.558 Removed 0x130000, 21:43:33.570 Removed 0x124000; 21:43:36.883 Added 0x124000, 21:43:36.884 Added 0x130000.
- Same pair signature at 21:42:14, 21:42:28, 21:42:38, 21:42:42, 21:40:26, 21:38:56, 21:38:19, 21:36:26 ...
Hub-level proof, same instant, bluetoothd: `21:43:33.414 / .417 USB3 Detection: SS usb device removed from the root hub port <0>, Total Attached Devices <1> then <0>`; `21:43:35.808 ... attached to the root hub port <0>, Total Attached Devices <1>`. Same second: `coreaudiod` deactivating `AppleUSBAudioEngine:DJI:DJIPocket3` (21:43:33.578) and `UVCAssistant` IOUSBHost errors. So everything on that hub left together.
Main RPL log, `SB-MainRPL/receipts/stageH/serial.log`: `21:43:33.580 PORT LOST: read failed: [Errno 6] Device not configured`, then `21:43:36.616 OPEN /dev/cu.usbmodem1301` followed by a full boot (`SYSTEM INIT COMPLETE!`). That other board rebooted at the same moment, which a port-open on 12401 cannot cause.
Timing fit: S31 boot from millis = 21:43:36.18 to .27; USB re-add 21:43:36.88. Boot precedes enumeration by about 0.7 s, as expected after power returns.
Hub detach events (bluetoothd "Total Attached Devices <0>") in this evening's log before 21:43: 21:12:23, 21:12:36, 21:13:10, 21:14:32, 21:14:51, 21:15:30, 21:22:00, 21:23:30, 21:24:18, 21:25:03, 21:25:18, 21:25:54 and more (file: scratchpad oslog4.txt, 295 lines). After 21:43:36 no 12401 removal until 23:08:48 (deliberate).
Bench Hub records: `~/.local/share/spectrasynq-bench-hub/` holds no file dated 26 Nov (newest Nov 14); `Workspace_Management/Software/SpectraSynq-Bench-Hub/` none either; only HTTP caches under `~/Library/Caches/com.spectrasynq.benchhub`. No power or USB event store exists to read.

## 5. Five whys

1. Why did the unit show 28.5 min uptime at 22:12 and mode 18? It booted at 21:43:36.2 and loaded its saved mode. [table, row a-dense-128]
2. Why did it boot then? Its USB power/data dropped at 21:43:33.57 and returned 21:43:35.8. [oslog3: bluetoothd USB3 Detection lines; icdd Removed/Added]
3. Why did power drop? The USB3 hub on root port 0 detached with all devices (3 devices incl. the DJI camera). [same lines]
4. Why did the hub detach? NOT CAPTURED. [HYPOTHESIS] power glitch/brown-out on the hub or cable, or a hub reset; the repeated 1-2 minute pattern since 21:12 points to a recurring hardware or activity-linked cause, but nothing read shows what triggered each one.
5. Ruled out with evidence: our own port open (no session in the window; uptime stays continuous across 29 later opens); another process on 12401 (none found); firmware reflash (same BUILD epoch, no flash file at that time); deliberate restart (those are 23:08 and 23:26); the restructure board (different board, port 1101).
Not ruled out by direct evidence: a firmware panic or watchdog at about the same moment (no boot text exists). The simultaneous hub detach plus the Main RPL board rebooting in the same second makes this unlikely but the S31 reset_reason itself is not captured.

## 6. Live read from the unit now

Firmware facts (source `SPECTRASYNQ_K1_FIRMWARE`):
- Boot prints `BOOT_LOOP_GUARD: reset_reason=<int> fail_count=... safe_mode=...` once, right after init (SPECTRASYNQ_K1_FIRMWARE.ino:748-749). `stable_clear=1` prints 10 s later (K1_BOOTLOOP_STABLE_MS 10000, system/k1_bootloop_guard.h:36; .ino:997).
- Serial commands: `reset_reason` (serial/serial_cmd_table.def:57, serial_menu.cpp:2645) prints a word: POWERON, EXTERNAL, SOFTWARE, PANIC, INTERNAL WATCHDOG, TASK WATCHDOG, WATCHDOG, DEEPSLEEP, BROWNOUT, SDIO; and `runtime_id` (def:37, serial_menu.h:442) prints `RUNTIME_ID: boot_nonce=... uptime_ms=... reset_reason=<int>`.
- Both report ONLY the most recent boot. The unit was deliberately restarted at 23:08:48 and reflashed at 23:26:21. A live read now cannot show the 21:43 reason; it shows the last boot's.
- The bare-command form is what the table registers; I did not run either command (no hardware access allowed).

## Recurrence monitoring
- Detect: `/usr/bin/log show --start <t0> --end <t1> --predicate 'eventMessage CONTAINS "USB3 Detection"'` and look for `Total Attached Devices <0>`.
- Capture the reason next time: keep one session open (or log the port) across the period, or read `:runtime_id` right after any suspected restart before another reset.
