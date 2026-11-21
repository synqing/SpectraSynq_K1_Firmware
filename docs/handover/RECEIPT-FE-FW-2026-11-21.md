---
abstract: "FW lead receipt, 21 Nov 2026 AWST (first write: board re-check). The Gx2 board file saved 21 Nov 02:09 ('r02') is wired exactly like the 14 Nov v6 and 18 Nov r01 files: none of the nine S31 socket gaps is closed, so on that board the LEDs stay dark and line-in does not work. The 5-board order is due Sun 23 Nov. No K1 is on USB."
---

# Receipt — FW lead, K1 FE firmware (21 Nov 2026, AWST)

Charter: `~/K1_Launch_Planning/00-Governance/team/LEAD-FW-FE-RELEASE.md`. First write at 08:35; the full receipt replaces this at session end.

## What is true now
- **The newest board file still has all nine wiring gaps.** `~/Downloads/K1-FE-S31-Gx2.epro2` was saved again on 21 Nov 02:09 (sha256 `46d6d844…2fa96b`, inner "r02"). Compared pad by pad with the 14 Nov v6 file: 528 pads, 91 nets, 0 differences. Line-in word clock and data, CC1/CC2 sense, I2C, user buttons 1 and 2 and the heartbeat LED still do not reach the S31 socket `J_S31`. Without CC sense the firmware allows 0 mA, so **the LEDs stay dark on every supply**. 13 socket pads are free. Evidence: `docs/forensics/runtime-evidence/20261121-fw-gx2-r02-recheck/README.md`.
- **No K1 on USB** (no `/dev/cu.usbmodem*`; bench hub controller absent). Nothing flashed, no port opened.
- **COURSE has no new line since 12 Nov.** The FE chip is still not named.

## Needs Captain
1. **Do not order the Gx2 boards as the 21 Nov file stands.** Wire the nine signals above to free `J_S31` pads (CC1/CC2 sense need analogue-capable pins), or say which features the FE drops. Order is due Sun 23 Nov.
2. **Name the FE chip in one dated COURSE line: ESP32-S31 (Gx2) or ESP32-S3.**
3. **Plug a K1 into the Mac** for one FW-lead slot (Bluetooth control build `k1_fe_ble` has never run on a K1).

| Date | Author | Change |
|---|---|---|
| 2026-11-21 | agent:claude (FW lead) | Created (first write: board re-check). |
