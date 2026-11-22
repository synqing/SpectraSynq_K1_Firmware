---
abstract: "FW lead, 16 Nov 2026 07:50 AWST. Independent second read of the newest Gx2 board file (K1-FE-S31-Gx2_black-gold-v6.epro2, sha256 5769d794…1e452). It confirms lane/k1-s31-port's 15 Nov finding: line-in LRCK and DOUT, CC1/CC2 sense, I2C, SW_USER1/2 and the heartbeat do not reach the S31 socket J_S31. With CC sense missing, the FE power rule allows 0 mA and the LEDs stay dark. 13 socket pads are free. Board file read only; nothing on the board was changed."
---

# Gx2 S31 socket nets: independent check

**What this is.** On 15 Nov the S31 port lane (`lane/k1-s31-port`, commit `9dd373db`, `20261115-s31-port/README.md` "Pins") reported that the Gx2 carrier does not connect several firmware signals to the S31 module socket `J_S31`. This folder checks that claim with a second reader written from scratch (`gx2_socket_nets.py`). It does not use that lane's `epru_pad_nets.py`.

**Input.** `~/Downloads/K1-FE-S31-Gx2_black-gold-v6.epro2`, sha256 `5769d7949f77f21c1c3fa91ca257ab5fcecef8d75bbdcb4db2cf16361c2e1452`. This is the newest Gx2 board file on 16 Nov 07:50 AWST and the same file the S31 lane read. Inner `K1-FE-S31-Gx2.epru` sha256 `e9a4c84e…5528`. The reader keeps the highest-ticket `PAD_NET` record per pad and maps pads to designators through the `Designator` attributes. Output: `gx2-socket-nets.txt`.

## Result

| Net the FE firmware uses | Pads on the net (Gx2) | Reaches `J_S31`? | Firmware effect |
|---|---|---|---|
| `PCM_LRCK` | `J_ADC.6`, `RN_C1.8` | **no** | line-in cannot run (no word clock to the S31) |
| `PCM_DOUT` | `RN_C1.7` only | **no** | line-in cannot run (no data to the S31) |
| `PCM_BCK` | `J_ADC.10`, `J_S31.30`, `RN_C1.6` | yes | — |
| `CC1_SENSE` | `R_PWR2.1` only | **no** | power rule sees 0 mV: `source=unqualified`, LED budget 0 mA, **LEDs dark** |
| `CC2_SENSE` | `R_PWR59.1` only | **no** | as above |
| `I2C_SDA` / `I2C_SCL` | `J_ADC.7`/`.5`, pull-ups `R_B10`/`R_B11` | **no** | `[FEBOARD] i2c=FAIL`; the parked ADC header only |
| `SW_USER1_N` / `SW_USER2_N` | button + pull-up only | **no** | two of three user buttons dead |
| `SW_USER3_N` | `J_S31.20` | yes | — |
| heartbeat | no such net on the board | **no** | no heartbeat LED |
| `ADC_DOUT` | `J_ADC.9` only | no | parked ADC6140, not needed for FE |

The S3 Gx board wired CC1/CC2 sense to GPIO 4/5 (`docs/handover/FE-BRINGUP.md` on `lane/k1-fe-release`). The S31 carrier lost those connections.

`J_S31` numbered pads with no net: **13** (5, 10, 11, 12, 13, 15, 17, 19, 21, 23, 25, 27, 28). That is enough for the 9 missing signals. Which free pads can read analogue voltages (CC sense needs ADC inputs) is listed per contact in the S31 lane's `pin-check.json` (the S31 lane names GPIO42–45). This folder does not re-check that.

## Two readers compared

My `J_S31` table against the S31 lane's `board/gx2-pad-nets.json`: **40 of 40 numbered pads identical**. The only extra row is my pad "0" (the socket's unnumbered GND anchor pads), which their table leaves out. The S31 lane also checked copper (`board/gx2-copper-vs-socket.txt`: no trace ends on any `J_S31` pad for these nets). I did not repeat the copper check. Connectivity here is EasyEDA's pad-net assignment.

## Re-run

```bash
unzip -p ~/Downloads/K1-FE-S31-Gx2_black-gold-v6.epro2 K1-FE-S31-Gx2.epru > /tmp/gx2.epru
python3 -I docs/forensics/runtime-evidence/20261116-fw-gx2-socket-nets/gx2_socket_nets.py /tmp/gx2.epru
```

| Date | Author | Change |
|---|---|---|
| 2026-11-16 | agent:claude (FW lead) | Created. |
