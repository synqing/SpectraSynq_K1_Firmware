---
abstract: "FW lead, 19 Nov 2026 AWST. The newest Gx2 board file (K1-FE-S31-Gx2.epro2, 18 Nov 22:25, inner 'r01') has exactly the same connections as the 14 Nov v6 file: 528 pads, 91 nets, 0 differences. None of the nine S31 socket gaps found on 15-16 Nov is closed: line-in LRCK/DOUT, CC1/CC2 sense, I2C, SW_USER1/2 and the heartbeat still do not reach J_S31. Board files read only."
---

# Gx2 r01 (18 Nov) socket re-check

**Inputs.**
- New: `~/Downloads/K1-FE-S31-Gx2.epro2`, modified 18 Nov 2026 22:25, sha256 `074bb4da…d818432`; inner `K1-FE-S31-Gx2 r01.epru` sha256 `5048face…242d40` (32 MB).
- Previous: `~/Downloads/K1-FE-S31-Gx2_black-gold-v6.epro2` (14 Nov 22:42), inner `K1-FE-S31-Gx2.epru` sha256 `e9a4c84e…5528` (318 MB), the file read on 16 Nov.

**Method.**
1. The 16 Nov reader (`../20261116-fw-gx2-socket-nets/gx2_socket_nets.py`, unchanged) on r01. Output: `gx2-r01-socket-nets.txt`. Apart from the three header lines, it is byte-identical to the 16 Nov output for v6 (`diff` exit 0, 73 lines each).
2. A whole-board comparison (`compare_boards.py`, same parsing rule: highest-ticket `PAD_NET` per pad, designator from `ATTR`). Output: `v6-vs-r01.txt`.

## Result
- **Same connections.** 528 pads with a net record in both files. 91 distinct nets in both. **0 pads whose net differs.** 137 designators in both; the only name differences are unnamed placeholders (`#FLG?`, `CN?` against `C?`, `J_PWR?`).
- **r01 is a compacted re-export, not a rewired board.** Most record types shrink about tenfold (for example `LAYER` 714,248 → 64,743, `ATTR` 72,738 → 7,928), which matches stripped edit history. `FILL` (7,705 → 2,879) and `TEARDROP` (350 → 335) also changed, so copper may differ in detail; this check reads connectivity only.
- **All nine socket gaps remain.** Not connected to `J_S31`: `PCM_LRCK`, `PCM_DOUT`, `CC1_SENSE`, `CC2_SENSE`, `I2C_SDA`, `I2C_SCL`, `SW_USER1_N`, `SW_USER2_N`, and there is no heartbeat net. 13 numbered socket pads are still free (5, 10, 11, 12, 13, 15, 17, 19, 21, 23, 25, 27, 28).
- **Firmware effect, unchanged from 16 Nov.** No line-in; the power rule sees 0 mV on CC so the LEDs stay dark on every supply; no I2C; two of three user buttons dead; no heartbeat.
- **No newer FE Gerbers** in `~/Downloads` or `K1-FE-Board` since 15 Nov (searched 19 Nov). The G4 order is due Sun 23 Nov.

## Re-run
```bash
unzip -p ~/Downloads/K1-FE-S31-Gx2.epro2 'K1-FE-S31-Gx2 r01.epru' > /tmp/r01.epru
unzip -p ~/Downloads/K1-FE-S31-Gx2_black-gold-v6.epro2 K1-FE-S31-Gx2.epru > /tmp/v6.epru
python3 -I docs/forensics/runtime-evidence/20261116-fw-gx2-socket-nets/gx2_socket_nets.py /tmp/r01.epru
python3 -I docs/forensics/runtime-evidence/20261119-fw-gx2-r01-recheck/compare_boards.py /tmp/v6.epru /tmp/r01.epru
```

| Date | Author | Change |
|---|---|---|
| 2026-11-19 | agent:claude (FW lead) | Created. |
