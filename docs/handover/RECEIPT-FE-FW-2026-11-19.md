---
abstract: "FW lead receipt, 19 Nov 2026 AWST. No K1 is on USB, so no bench work. The newest Gx2 board file (18 Nov 22:25, 'r01') is wired exactly like the 14 Nov v6: none of the nine S31 socket gaps is closed, so on that board line-in would not work and the LEDs would stay dark. The 5-board order is due Sun 23 Nov. BLE-MIDI section follows (in progress at first write)."
---

# Receipt — FW lead, K1 FE firmware (19 Nov 2026, AWST)

Charter: `~/K1_Launch_Planning/00-Governance/team/LEAD-FW-FE-RELEASE.md`. Read first: `COURSE-2026-11-02.md` (newest entry still 12 Nov 23:26), `team/OPERATIONS.md`, the charter, `RECEIPT-FE-FW-2026-11-16.md` and its next-step prompt.

## What happened, in plain English
- **No K1 to test on.** No `/dev/cu.usbmodem*` port exists. The USB tree shows only an iPhone. The bench hub controller is absent too (`ssq-hub devices`: found 0 times). I opened no port and flashed nothing.
- **The FE chip is still not named.** COURSE has no new line since 12 Nov.
- **The new Gx2 board file does not fix the wiring gaps.** A new file appeared on 18 Nov 22:25 (`~/Downloads/K1-FE-S31-Gx2.epro2`). I compared it with the 14 Nov v6 file, pad by pad: same 528 pads, same 91 nets, 0 differences. It is a smaller re-export of the same design, not a rewired board. So these are still not connected to the S31 socket `J_S31`: line-in word clock and data, CC1/CC2 sense, I2C, user buttons 1 and 2, and the heartbeat LED. With CC sense missing, the firmware allows 0 mA, so **the LEDs stay dark on every supply**; line-in cannot run. Evidence: `docs/forensics/runtime-evidence/20261119-fw-gx2-r01-recheck/README.md`.
- **This may not have reached the Captain.** The last daily report is 16 Nov; none for 17, 18 or 19 Nov exists in `00-Governance/reports/`. The order is due Sun 23 Nov, 4 days away. No newer FE Gerbers exist.

## Needs Captain
1. **Before ordering the Gx2 boards, wire these S31 signals to free `J_S31` pads, or say which features the FE drops:** line-in word clock and data, CC1 and CC2 sense (analogue-capable pins; without them the LEDs never light), I2C, user buttons 1 and 2, heartbeat LED. 13 socket pads are free. Evidence: `docs/forensics/runtime-evidence/20261119-fw-gx2-r01-recheck/README.md`.
2. **Name the FE chip in one dated COURSE line: ESP32-S31 (Gx2) or ESP32-S3.**
3. **An ESP32-S31 board on the bench** (money action), if the chip is the S31.

| Date | Author | Change |
|---|---|---|
| 2026-11-19 | agent:claude (FW lead) | Created (first write: board re-check). |
