---
abstract: "FW lead receipt, 23 Nov 2026 AWST (first write). Order day for the 5 FE boards. The board file is still the 21 Nov 02:09 one (sha256 46d6d844…2fa96b), so all nine S31 socket gaps remain; this receipt names a free socket pad for each. No S3 K1 is on USB; the one Espressif unit attached is the S31-Zero bench of another lane, left alone. The 21 Nov session's unreported work (BLE candidate merge bc2b3424, two unfinished B489 bench envs) is recorded here."
---

# Receipt — FW lead, K1 FE firmware (23 Nov 2026, AWST)

Charter: `~/K1_Launch_Planning/00-Governance/team/LEAD-FW-FE-RELEASE.md`. Read first: `COURSE-2026-11-02.md` (newest entry still 12 Nov 23:26), `team/OPERATIONS.md`, the charter (unchanged since 10 Nov), `RECEIPT-FE-FW-2026-11-19.md` and `-11-21.md`, `reports/DAILY-2026-11-22.md`. First write at about 08:05; the full receipt replaces this at session end.

## What is true now
- **The board file has not changed.** `~/Downloads/K1-FE-S31-Gx2.epro2` sha256 `46d6d844a7e97faa2160ec14810ebebdb916a511c743bccba229b5a65f2fa96b`, the same file checked on 21 Nov (`docs/forensics/runtime-evidence/20261121-fw-gx2-r02-recheck/README.md`). No newer `.epro2`/`.kicad_pcb` anywhere under `~/Downloads` or `~/Workspace_Management/Software` since 21 Nov 08:00. Not re-run: same bytes.
- **No S3 K1 on USB.** Census (unsandboxed `/dev` listing plus `ioreg -p IOUSB`): one Espressif unit, USB serial `1C:29:04:D0:AF:FA` on `/dev/cu.usbmodem12401`. The device registry names that MAC the **S31-Zero bench** (bare Waveshare ESP32-S31-Zero, hand-wired, its own S31 bench build only). Its lane (`lane/k1-s31-bloom-truth`) committed at 07:11 and 07:25 today with a camera attached, and opening the port resets the chip. I did not open it. Bench hub controller absent (`ssq-hub devices`: found 0).
- **Correction to my 19 Nov receipt:** its Needs Captain item 4 ("an ESP32-S31 board on the bench") was wrong. An S31-Zero has been on the bench since 17 Nov (registry rows for MAC `1c:29:04:d0:af:fa`).

## Needs Captain
1. **Do not pay for the Gx2 boards as the 21 Nov file stands.** Nine signals do not reach the S31 socket `J_S31`. PROPOSAL, one free pad each (pads, GPIOs and ADC capability from `lane/k1-s31-port:docs/forensics/runtime-evidence/20261115-s31-port/pin-check.json`, read from the same nets):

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
   | HEARTBEAT | 25 | 7 | plain output (net has no pads today) |

   Spare after this: pads 17 (GPIO44, ADC1), 19 (GPIO45, ADC1), 27 (GPIO38), 28 (GPIO18). Or say which features the FE drops. Not checked on silicon.
2. **Name the FE chip in one dated COURSE line: ESP32-S31 (Gx2) or ESP32-S3.**
3. **Plug the bench K1v2 (B489) into the Mac** for one FW-lead slot: the Bluetooth control build has never run on a K1.

| Date | Author | Change |
|---|---|---|
| 2026-11-23 | agent:claude (FW lead) | Created (first write). |
