---
abstract: "17 Nov 2026, AWST. First K1 firmware on ESP32-S31 silicon: a bare Waveshare ESP32-S31-Zero (MAC 1c:29:04:d0:af:fa, 32 MB flash), hand-wired by the Captain on its castellated edge pads only. New bench env k1_s31_zero_bench_ws2812. Boot passes every init; the IM69D130 gives live data and rose under a test tone; LED output not yet confirmed by eye. Not a product image."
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

## Not proven
- LED output on the strips (needs the Captain's eyes), including whether 3.3 V data is enough for the 5 V strips and which edge is top.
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
