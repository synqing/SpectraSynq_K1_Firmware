---
abstract: "17 Nov 2026, AWST. First K1 firmware on ESP32-S31 silicon: a bare Waveshare ESP32-S31-Zero (MAC 1c:29:04:d0:af:fa, 32 MB flash), hand-wired by the Captain on its castellated edge pads only. New bench env k1_s31_zero_bench_ws2812. Boot passes every init; the IM69D130 gives live data; both LED edges are lit and follow sound weakly (camera evidence). Not a product image."
---

# Bare S31-Zero bench bring-up (edge pads)

## What this is
The K1-FE-S31-Gx2 carrier puts every signal on the Zero's 40-pin connector. Without the carrier only the edge pads can be reached, so the bench loom uses a temporary map:

| Signal | Gx2 carrier (GPIO) | Bench edge pad (GPIO) |
|---|---|---|
| IM69D130 clock | 20 | 50 |
| IM69D130 data | 16 | 51 |
| Top / primary LED data | 22 (+23) | 46 |
| Bottom / secondary LED data | 25 (+24) | 48 |

Strips: two single-wire WS2812, 160 px each (Captain, 17 Nov). Mic power from the 3V3 pad; one common ground on the GND pad. GPIO0-6 (low-power pads), 47, 49 and 58/59 (boot-log UART) are left free.

## Build and flash
- Env `k1_s31_zero_bench_ws2812` = `k1_fe_bench_b489` + `-DK1_S31_ZERO_BENCH_EDGE_V1`, built by `bash targets/esp32s31/build.sh k1_s31_zero_bench_ws2812` (ESP-IDF v6.1.1).
- `firmware.bin` 1,018,672 B, sha256 `ebb33454e1f69b872d437c8121516bb86645c16c4ba7df7baf726470a6d37847`. The ELF holds `ClocklessController` on pins 46 and 48 only.
- **The flashed image reports `git=7842c0be`.** It was built from that commit plus the then-uncommitted change that this branch's next commit records. Same source, older stamp. Not reflashed: the Captain was using the board.
- Identity before the write: USB serial and esptool MAC both `1c:29:04:d0:af:fa`; chip ESP32-S31 rev v0.0; flash 32 MB (the build assumes 16 MB and fits).
- Factory flash read back first (32 MB): `~/K1_Rollback_Images/S31Z-D0AFFA/factory-32MB-20261117.bin`, sha256 `7d41f909b26fcb0cda673393b1e30a902e9b3f68aeeae56866ff319bf4926ddf`.
- `esptool --no-stub write-flash`, every hash verified (`flash.txt`). After a manual download-mode entry the RTS reset did not start the app; `--after watchdog-reset` did.

## Observed (`boot.txt`, `mic-tone-test.txt`)
- Boot: `INIT_SERIAL`, `INIT FILESYSTEM`, `INIT_LEDS`, `INIT I2S`, `I2S PDM RX INIT slot=RIGHT`, `I2S ENABLE`, `INIT_SECONDARY_LEDS` all PASS; `RUNTIME_TIMING_GUARD timing_ok=1`; no panic.
- `[PCMCLK] gate=FAIL reason=NO_CLOCK` and `[FEBOARD] stusb4500=absent ... source=mic`: expected, no line-in board and no carrier.
- Mic: `[AP] max_raw` 24-89 at rest and changing (not a stuck value). With a 1 kHz tone from the MacBook speakers at the Captain's set volume (31), `max_raw` read 62, 60, 53, 65 against 34-41 before and 37 after.

## LED output, seen by camera (19:59-20:03 AWST)
The Captain reported the lights on at 19:51 and pointed the Sony A7S III at both units: this S31-Zero (top of frame) and the Main RPL (bottom of frame, different firmware, calibrated mic). Live-view frames only, read with `gphoto2` (no shutter, nothing written to the card).
- Both edges of the S31 unit are lit, with smooth colour that changes from frame to frame (`camera-quiet.jpg`, `camera-tone.jpg`). No scrambled pixels seen at live-view resolution (1024 x 576).
- Sound response (`cammovie.py`, one 10 s live-view session, 249 frames, 1 kHz tone from the MacBook speakers during seconds 4-8): mean brightness of the S31 unit 28.3 quiet, 38.0 during the tone, 28.9 after. Main RPL in the same frames: 33.4, 76.1, 38.2. The S31 unit follows sound, but far more weakly than the calibrated Main RPL.

## Which edge is which (20:08-20:10 AWST)
`chanid.py`: one serial session, a 1 kHz tone playing during every measurement, one channel dimmed at a time, edge brightness read from the camera (mean of the upper and lower edge bands of the S31 unit).

| Step | Upper edge | Lower edge |
|---|---|---|
| Both channels on | 56.2 | 22.8 |
| `secondary_photons=0.0` | 59.4 | 13.8 |
| `photons=0.0` (firmware floor 0.05), secondary back on | 13.1 | 25.3 |
| Both restored | 51.3 | 22.1 |

**Primary (GPIO46) is the upper edge as the camera sees the unit; secondary (GPIO48) is the lower edge.** Frames: `channel-secondary-off.jpg`, `channel-primary-low.jpg`. Both brightness values were read back as 1.0 at the end. The lower-edge figure never reaches zero because the upper edge spills into that band.
- A first attempt without the tone was inconclusive: in a quiet room the secondary (mode 18) is nearly dark by itself.
- The bright points at the ends of the lower edge are light spill: the K1 body this loom drives is an early prototype with uncapped ends and 2-3 LEDs past each end (Captain, 20:06).
- With the primary dimmed, the lower edge shows light mainly near its two ends. Not identified: could be mode 18's shape, or the spill above.
- Opening the serial port resets the chip even with DTR and RTS held low; the test opens it once.

## Not proven
- Whether the weak sound response is the uncalibrated mic, the mode in use, or the wiring.
- Whether 3.3 V data holds on the 5 V strips over time (clean so far).
- Mic response beyond that one small rise. Opening the port reset the chip, so the "quiet" window overlaps boot.
- Noise calibration (not run; `cal_source=default_invalid`). Timing, core load, PSRAM.

## Re-run
```bash
python3 docs/forensics/runtime-evidence/20261117-s31-zero-bench/bootcap.py /dev/cu.usbmodem112401 7 /tmp/boot.txt
python3 docs/forensics/runtime-evidence/20261117-s31-zero-bench/mictest.py /dev/cu.usbmodem112401
```

| Date | Author | Change |
|---|---|---|
| 2026-11-17 | agent:claude (chat session, Captain present) | Created. |
