"""DEF-004: on the ESP32-S31 the once-a-second status line must not stall the audio loop.

Measured on the bare S31-Zero, 17 Nov 2026 (docs/defects/DEF-004-s31-serial-print-stalls-audio.md):
after any program had opened the USB serial port once and then stopped reading, both LED edges
stood still for about 1.7 s in every 2.6 s. Cause: arduino-esp32 4.0.0-rc1 `HWCDC::write` waits
up to `max_consec_timeouts` (20) times the TX timeout on every call while the host is plugged in
but not reading, and deliberately leaves the port marked connected, so every later print waits
again. The K1's timeout is 20 ms, so a print can wait 0.4 s, and the `[AP]` status line is
several prints made from the audio loop once a second. The 3.2.0 core used on the S3 gives up
after one short wait.

What is pinned here, each read from the code:
  1. the `[AP]` status line is not printed on the S31 unless the TX ring has room for the whole
     line, so with nobody reading it is skipped and nothing waits;
  2. `[AP]` is the only status stream that is on by default. A second default-on stream would
     bring the stall back, so adding one fails this test until it has the same room check;
  3. the arduino-esp32 component is the one whose write path was read (component hash in
     targets/esp32s31/dependencies.lock, and the wait cap in the vendored file when it is on
     disk). A core upgrade fails the test until `HWCDC::write` has been read again;
  4. the status-line condition for every other chip is exactly as before.

Not done, on purpose: shortening the TX timeout. A 1 ms timeout was tried on 17 Nov 2026 and
withdrawn the same evening. The room check alone removes the stall, and on this core the timeout
is also how long a download tolerates a host that pauses reading (the write gives up after 20
timeouts in a row), so it is left at the K1's 20 ms for every chip. See DEF-004 for the record,
including a correction: a damaged download first blamed on the 1 ms timeout was not caused by it.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "SPECTRASYNQ_K1_FIRMWARE"
SYSTEM_H = FW / "system/system.h"
GLOBALS_H = FW / "system/globals.h"
I2S_AUDIO_H = FW / "audio/i2s_audio.h"
LOCK = ROOT / "targets/esp32s31/dependencies.lock"
VENDOR_HWCDC = ROOT / "targets/esp32s31/managed_components/espressif__arduino-esp32/cores/esp32/HWCDC.cpp"

# arduino-esp32 4.0.0-rc1 as pinned for the S31 build; HWCDC.cpp of this component was read on 17 Nov 2026.
REVIEWED_CORE_HASH = "114b2919149b9229fd1faa227738dc66a63fff6c7409c0f7f69ab146508c0e25"
REVIEWED_CAP = 20                 # `const uint32_t max_consec_timeouts = 20;`
LONGEST_AP_LINE = 1536            # bytes, with every optional field compiled in (524 on the bench image)
GUARD_OPENER = "#if defined(K1_PLATFORM_S31) && !defined(K1_EMU_FIXTURE)\n  // DEF-004"


def _branches(text: str, opener: str) -> tuple[str, str]:
    """Return (first branch, #else branch) of the conditional that starts at `opener`."""
    start = text.index(opener)
    depth, else_at, else_end = 0, None, None
    for m in re.finditer(r"^[ \t]*#[ \t]*(if|ifdef|ifndef|else|elif|endif)\b.*$", text[start:], flags=re.M):
        kind = m.group(1)
        if kind in ("if", "ifdef", "ifndef"):
            depth += 1
        elif kind == "else" and depth == 1:
            else_at, else_end = start + m.start(), start + m.end()
        elif kind == "endif":
            depth -= 1
            if depth == 0:
                assert else_at is not None, "no #else branch"
                return text[start:else_at], text[else_end:start + m.start()]
    raise AssertionError("unterminated conditional")


def test_the_status_line_is_skipped_on_the_s31_when_the_tx_ring_has_no_room():
    text = I2S_AUDIO_H.read_text()
    assert GUARD_OPENER in text, "the [AP] status line has no S31 room check: the DEF-004 stall is back"
    s31, other = _branches(text, GUARD_OPENER)
    assert re.search(r"if \(AP_STREAM_ENABLED && millis\(\) - last_ap_dbg > K1_AP_STREAM_INTERVAL_MS &&\s*"
                     r"USBSerial\.availableForWrite\(\) >= K1_AP_STREAM_MIN_TX_FREE\) \{", s31), (
        "the [AP] status line is printed on the S31 without first checking that the TX ring has room")
    assert other.strip() == "if (AP_STREAM_ENABLED && millis() - last_ap_dbg > K1_AP_STREAM_INTERVAL_MS) {", (
        "the status-line condition for every other chip changed")
    need = int(re.search(r"#define K1_AP_STREAM_MIN_TX_FREE (\d+)", text).group(1))
    ring = int(re.search(r"USBSerial\.setTxBufferSize\((\d+)\)", SYSTEM_H.read_text()).group(1))
    # Room for the whole line, and no more than half the ring so the line still prints while a host reads.
    assert LONGEST_AP_LINE <= need <= ring // 2, (need, ring)


def test_ap_is_the_only_status_stream_that_is_on_by_default():
    text = GLOBALS_H.read_text()
    on_by_default = sorted(set(re.findall(r"#define\s+(\w+_DEFAULT_ON)\s+1\b", text)))
    assert on_by_default == ["AP_STREAM_DEFAULT_ON"], (
        f"status streams on by default: {on_by_default}. On the S31 every default-on stream printed from a "
        "real-time task needs the TX-room check that [AP] has (DEF-004), then list it here")


def test_the_pinned_arduino_core_is_the_one_whose_write_path_was_read():
    lock = LOCK.read_text()
    block = lock[lock.index("espressif/arduino-esp32:"):]
    got = re.search(r"component_hash:\s*([0-9a-f]{64})", block).group(1)
    assert got == REVIEWED_CORE_HASH, (
        "the S31 build's arduino-esp32 component changed. Read HWCDC::write in the new core, check how long a "
        "write can wait when the host is plugged in but not reading, then update REVIEWED_CORE_HASH and "
        "REVIEWED_CAP here")
    if VENDOR_HWCDC.exists():
        m = re.search(r"const\s+uint32_t\s+max_consec_timeouts\s*=\s*(\d+)\s*;", VENDOR_HWCDC.read_text())
        assert m and int(m.group(1)) == REVIEWED_CAP, "the vendored HWCDC::write wait cap is not the one that was read"


def test_the_serial_set_up_is_the_same_for_every_chip():
    text = SYSTEM_H.read_text()
    assert "K1_PLATFORM_S31" not in text[text.index("USBSerial.setTxBufferSize"):text.index("USBSerial.begin(SERIAL_BAUD)")], (
        "the S31 has its own serial TX timeout again; read DEF-004 before changing it")
    assert re.search(r"#ifndef K1_PLATFORM_P4\n\s*USBSerial\.setTxTimeoutMs\(20\);\n#endif", text)
