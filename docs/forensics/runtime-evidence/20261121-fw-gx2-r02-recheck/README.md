---
abstract: "FW lead, 21 Nov 2026 08:25 AWST. The newest Gx2 board file (K1-FE-S31-Gx2.epro2, saved 21 Nov 02:09, inner 'r02') has exactly the same connections as the 14 Nov v6 file and the 18 Nov r01 file: 528 pads, 91 nets, 0 differences. None of the nine S31 socket gaps is closed: line-in LRCK/DOUT, CC1/CC2 sense, I2C, SW_USER1/2 and the heartbeat still do not reach J_S31. The 5-board order is due Sun 23 Nov. Board files read only."
---

# Gx2 r02 (21 Nov 02:09) socket re-check

**Inputs.**
- New: `~/Downloads/K1-FE-S31-Gx2.epro2`, modified 21 Nov 2026 02:09, sha256 `46d6d844a7e97faa2160ec14810ebebdb916a511c743bccba229b5a65f2fa96b`; inner `K1-FE-S31-Gx2 r02.epru` sha256 `f2bbba2b687256817efd8c5e66401f83f3f470e45afc25d0beec9afebdd32d41` (32 MB). Its `project2.json` says: title "K1-FE-S31-Gx2 r02", "Imported by epro2_door 2026-11-18T14:23:26Z from K1-FE-S31-Gx2-r01-export.epro2".
- Baseline: `~/Downloads/K1-FE-S31-Gx2_black-gold-v6.epro2` (14 Nov), inner `K1-FE-S31-Gx2.epru` sha256 `e9a4c84e…5528`. The 18 Nov r01 file (sha256 `074bb4da…d818432`) was overwritten at the same path, so it could not be re-read; `../20261119-fw-gx2-r01-recheck/v6-vs-r01.txt` already showed r01 and v6 have the same connections.

**Method (both scripts unchanged, run once each).**
1. `../20261116-fw-gx2-socket-nets/gx2_socket_nets.py` on r02 → `gx2-r02-socket-nets.txt`. Apart from the three header lines it is byte-identical to the 19 Nov r01 output (`diff` shows header lines only).
2. `../20261119-fw-gx2-r01-recheck/compare_boards.py` v6 against r02 → `v6-vs-r02.txt`.

## Result
- **Same connections as v6 and r01.** 528 pads with a net record in both files, 91 distinct nets in both, **0 pads whose net differs**, 137 designators in both.
- **All nine socket gaps remain.** Not connected to the S31 socket `J_S31`:

| Signal | Pads on the net today | What the FE loses |
|---|---|---|
| `PCM_LRCK` | `J_ADC.6`, `RN_C1.8` | line-in (no word clock) |
| `PCM_DOUT` | `RN_C1.7` | line-in (no data) |
| `CC1_SENSE` | `R_PWR2.1` | power rule reads 0 mV → LED budget 0 mA → **LEDs dark on every supply** |
| `CC2_SENSE` | `R_PWR59.1` | as above |
| `I2C_SDA`, `I2C_SCL` | `J_ADC.7`/`.5` and pull-ups | I2C |
| `SW_USER1_N`, `SW_USER2_N` | button and pull-up only | two of three user buttons |
| heartbeat | no such net | heartbeat LED |

- **13 numbered socket pads are still free:** 5, 10, 11, 12, 13, 15, 17, 19, 21, 23, 25, 27, 28. Two more (9 = GPIO37, 38 = GPIO36) carry EasyEDA "unconnected" placeholders.
- **What did change since v6:** record counts only (`TEARDROP` 350 → 579, `FILL` 7,705 → 2,879 and the tenfold shrink of a compacted export). Copper detail may differ; this check reads connectivity only.
- **Not checked here:** copper, the schematic sheet (the 20 Nov daily report found it empty), part numbers.

## Re-run
```bash
unzip -p ~/Downloads/K1-FE-S31-Gx2.epro2 'K1-FE-S31-Gx2 r02.epru' > /tmp/r02.epru
unzip -p ~/Downloads/K1-FE-S31-Gx2_black-gold-v6.epro2 K1-FE-S31-Gx2.epru > /tmp/v6.epru
python3 -I docs/forensics/runtime-evidence/20261116-fw-gx2-socket-nets/gx2_socket_nets.py /tmp/r02.epru
python3 -I docs/forensics/runtime-evidence/20261119-fw-gx2-r01-recheck/compare_boards.py /tmp/v6.epru /tmp/r02.epru
```

| Date | Author | Change |
|---|---|---|
| 2026-11-21 | agent:claude (FW lead) | Created. |
