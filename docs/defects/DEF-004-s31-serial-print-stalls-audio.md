# DEF-004: On the ESP32-S31 the lights freeze when nobody is reading the serial port

Status: FIX-IN-LANE (S31 code path only; the S3 source is unchanged) · Opened: 2026-11-17 ·
Builds affected: every ESP32-S31 build (arduino-esp32 4.0.0-rc1 on ESP-IDF 6.1.1) that prints from the audio loop,
which includes the product image because the `[AP]` status line is on by default · Not affected: ESP32-S3 builds ·
Owner lane: `lane/k1-s31-qualify-20261117`

Abbreviations: `[AP]` = the audio status line the firmware prints once a second. TX = transmit.
HWCDC = the Arduino class that drives the chip's built-in USB serial port.

## What a person sees
Both LED edges stop following the music for about 1.7 seconds, run for about 0.9 seconds, and stop again, over and
over. The picture on the plate stands still during each stop. It happens only when the unit is plugged into a
computer, some program has opened its serial port at least once since it started, and nothing is reading the port
now. It does not happen while a program is reading the port, so it disappears the moment anyone connects to look.
This is the freeze the Captain reported on the bare S31-Zero on 17 Nov 2026.

## Measured (17 Nov 2026, bare S31-Zero, MAC 1c:29:04:d0:af:fa, image `ef377f2d`)
Camera only, a 1 kHz tone swinging in loudness 5 times a second for 24 s, 20 s analysed. "Still" = no change between
camera frames for 0.3 s or more.

| Capture | Serial port | `[AP]` line | Lower edge still | Longest stop | Upper edge still |
|---|---|---|---|---|---|
| b8 | closed (opened earlier) | on | 59.6 % of the time | 1.60 s | 31.9 % |
| b9 | open and being read | on | 0 % | 0.08 s | 0 % |
| b10 | closed (opened earlier) | off | 0 % | 0.04 s | 0 % |
| b11a | closed, never opened since boot | on | 2.2 % (one 0.44 s stretch) | 0.44 s | 0 % |
| b11c | closed, after one open and close | on | 34.8 % | 1.29 s | 8.2 % |

b8 against b10 is the paired control: same unit, same sound, same closed port; only the status line differs.

## Mechanism (FACT, vendor source and K1 source)
- arduino-esp32 4.0.0-rc1, `cores/esp32/HWCDC.cpp`, `HWCDC::write`: while the port is marked connected, each chunk is
  sent with a blocking wait of `tx_timeout_ms`; after `max_consec_timeouts = 20` timeouts in a row the call returns.
  If the cable is still plugged in ("host backpressure") the code deliberately does NOT clear `connected`, so the next
  call waits the full time again. Worst case per call: 20 x `tx_timeout_ms`.
- The K1 sets `USBSerial.setTxTimeoutMs(20)` (`system/system.h`), so each print can wait 0.4 s.
- The `[AP]` line is printed from the audio loop (`audio/i2s_audio.h`), once a second by default
  (`AP_STREAM_DEFAULT_ON 1`), as several print calls. With the 4,096-byte TX ring full and nobody reading, those
  calls wait one after another: about 1.7 s. The audio loop does nothing else meanwhile, so the render loop keeps
  drawing from stale audio.
- A unit whose port has never been opened is not marked connected, takes the non-blocking path and does not stall.
- The S3 uses arduino-esp32 3.2.0, whose `HWCDC::write` gives up after one short wait and marks the port not
  connected, so later prints return at once. Same K1 source, different behaviour: this is a true S31 port difference.

## Why it was not caught
- The port was qualified in an emulator, which has no USB host that stops reading.
- Every look at the real board was made through the serial port, which removes the fault while you look.
- The K1's "20 ms" setting meant "wait at most 20 ms" on the old core and means "wait at most 20 x 20 ms, every time"
  on the new one. Nothing checked what the number does on the new core.

## Fix (S31 code path only)
`audio/i2s_audio.h`: on the S31 the `[AP]` line is printed only when the TX ring has at least 2,048 bytes free (the
ring is 4,096 bytes; the line is 524 bytes on the bench image). With nobody reading, the ring stops emptying, the line
is skipped and nothing waits; it resumes by itself when a program reads the port. For every other chip the file is
unchanged: `unifdef -UK1_PLATFORM_S31` equals the previous commit byte for byte. `system/system.h` is not changed.

## Tried and withdrawn the same evening (do not repeat)
First version (commit `b4aa4ae1`): also set the S31's TX timeout to 1 ms, so that any single print could wait at most
20 x 1 = 20 ms. It removed the stall, but a large download then lost data whenever the host paused for more than
20 ms: in capture b14, 30 of 1,982 render-trace lines arrived damaged (a 39 s download in b5 happened to arrive
whole). The timeout is back at 20 ms. The lesson: on this core the timeout is also the download's tolerance for a
slow reader, so it cannot be used as the stall bound.

## Gates
1. `tests/test_s31_serial_stall_static.py`:
   - the `[AP]` line must check TX room on the S31, and the condition for every other chip must be exactly as before;
   - `[AP]` must stay the only status stream that is on by default. A second default-on stream fails the test until
     it has the same room check;
   - the pinned arduino-esp32 component hash in `targets/esp32s31/dependencies.lock` must be the one whose write path
     was read (and the wait cap in the vendored file, when it is on disk, must be 20). A core upgrade fails the test
     until `HWCDC::write` has been read again;
   - the serial set-up must be the same for every chip (the withdrawn 1 ms timeout cannot come back unseen).
   On the source before the fix the first of these fails ("the [AP] status line has no S31 room check").
2. On the real board: the port-closed camera capture (plan `b8-port-closed-tremolo.json`, `tools/stall_scan.py`)
   must show no stop of 0.3 s or more on either edge, and a full render-trace download must pass its CRC.

## Still open
- Upstream: the wait-and-stay-connected behaviour came in with arduino-esp32 pull request 12606, "fix(hwcdc): fix
  glitches in writing", merged 22 May 2026 (its diff adds `max_consec_timeouts = 20` and the "host backpressure"
  branch; read 17 Nov 2026). It is commented there as intended. One search of that repository's issues for a report
  of prints blocking a task found none. Not reported upstream by us.
- Any other print from a real-time task can still wait up to 0.4 s once the TX ring is full and nobody is reading.
  The guard keeps the `[AP]` line from filling more than half the ring, and that line was the only unsolicited print
  in a 2-minute idle log, so this needs more than 2,000 bytes of other prints with no reader. Not removed.
- A status stream switched on by a tool that then stops reading (tempo, render or spectrum streams) is not guarded.
- The prepared-show stream and any host tool that pauses reading have not been tested against this.

## Status log
| Date | Status | Evidence |
|---|---|---|
| 2026-11-17 | OPEN, mechanism proven on silicon | `docs/forensics/runtime-evidence/20261117-s31-qualify/` b8, b9, b10, b11 |
| 2026-11-17 | FIX-IN-LANE (first version, `b4aa4ae1`) | port-closed capture b12: lower edge still 0 % (was 59.6 %) |
| 2026-11-17 | first version partly withdrawn | 1 ms timeout damaged a download (b14: 30 of 1,982 lines); guard kept, timeout restored |
