"""DEF-004: on the ESP32-S31 a serial print must not stall the audio loop when nobody reads the port.

Measured on the bare S31-Zero, 17 Nov 2026 (docs/defects/DEF-004-s31-serial-print-stalls-audio.md):
after any program had opened the USB serial port once and then stopped reading, both LED edges
stood still for about 1.7 s in every 2.6 s. Cause: arduino-esp32 4.0.0-rc1 `HWCDC::write` waits
up to `max_consec_timeouts` (20) times the TX timeout on every call while the host is plugged in
but not reading, and deliberately leaves the port marked connected, so every later print waits
again. The K1 asked for a 20 ms timeout, so each print waited 0.4 s, and the once-a-second `[AP]`
status line is several prints. The 3.2.0 core used on the S3 gives up after one short wait.

Two properties are pinned here, each read from the code, not from a comment:
  1. the longest a single write call can wait on the S31 is 20 ms or less
     (vendor cap x the timeout the K1 sets);
  2. the `[AP]` status line is not printed at all on the S31 unless the TX ring has room for it,
     so a port nobody reads costs nothing.
The vendor cap is read from the vendored core when it is on disk, and the pinned component hash in
targets/esp32s31/dependencies.lock ties this test to the core version that was read. A core upgrade
changes the hash and fails the test until the write path has been read again.
The S3 code path must stay exactly as it was.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "SPECTRASYNQ_K1_FIRMWARE"
SYSTEM_H = FW / "system/system.h"
I2S_AUDIO_H = FW / "audio/i2s_audio.h"
LOCK = ROOT / "targets/esp32s31/dependencies.lock"
VENDOR_HWCDC = ROOT / "targets/esp32s31/managed_components/espressif__arduino-esp32/cores/esp32/HWCDC.cpp"

# arduino-esp32 4.0.0-rc1 as pinned for the S31 build; HWCDC.cpp of this component was read on 17 Nov 2026.
REVIEWED_CORE_HASH = "114b2919149b9229fd1faa227738dc66a63fff6c7409c0f7f69ab146508c0e25"
REVIEWED_CAP = 20                 # `const uint32_t max_consec_timeouts = 20;`
MAX_BLOCK_MS = 20                 # what the K1 always intended: "about 20 ms, then give up"


def _s31_branch(text: str, opener: str) -> tuple[str, str]:
    """Return (S31 branch, other branch) of the first `opener ... #else ... #endif` at nesting depth 0."""
    start = text.index(opener)
    depth, i, else_at = 0, start, None
    for m in re.finditer(r"^[ \t]*#[ \t]*(if|ifdef|ifndef|else|elif|endif)\b.*$", text[start:], flags=re.M):
        kind = m.group(1)
        if kind in ("if", "ifdef", "ifndef"):
            depth += 1
        elif kind == "else" and depth == 1:
            else_at = start + m.start()
            else_end = start + m.end()
        elif kind == "endif":
            depth -= 1
            if depth == 0:
                end = start + m.start()
                assert else_at is not None, "no #else branch"
                return text[start:else_at], text[else_end:end]
    raise AssertionError("unterminated conditional")


def _vendor_cap() -> int:
    if VENDOR_HWCDC.exists():
        m = re.search(r"const\s+uint32_t\s+max_consec_timeouts\s*=\s*(\d+)\s*;", VENDOR_HWCDC.read_text())
        assert m, "the vendored HWCDC.cpp no longer has max_consec_timeouts: read HWCDC::write again"
        return int(m.group(1))
    return REVIEWED_CAP


def test_the_pinned_arduino_core_is_the_one_whose_write_path_was_read():
    lock = LOCK.read_text()
    block = lock[lock.index("espressif/arduino-esp32:"):]
    got = re.search(r"component_hash:\s*([0-9a-f]{64})", block).group(1)
    assert got == REVIEWED_CORE_HASH, (
        "the S31 build's arduino-esp32 component changed. Read HWCDC::write in the new core, check how long a "
        "write can wait when the host is plugged in but not reading, then update REVIEWED_CORE_HASH and "
        "REVIEWED_CAP here")
    assert _vendor_cap() == REVIEWED_CAP


def test_a_single_serial_write_cannot_wait_longer_than_20_ms_on_the_s31():
    s31, _ = _s31_branch(SYSTEM_H.read_text(), "#if defined(K1_PLATFORM_S31)\n  // DEF-004")
    m = re.search(r"USBSerial\.setTxTimeoutMs\((\d+)\)", s31)
    assert m, "the S31 serial set-up no longer sets a TX timeout"
    worst = _vendor_cap() * int(m.group(1))
    assert worst <= MAX_BLOCK_MS, (
        f"on the S31 a print can wait {worst} ms per call when the host is not reading "
        f"({_vendor_cap()} timeouts x {m.group(1)} ms); the audio loop runs every 7.5 ms")


def test_the_s3_serial_set_up_is_unchanged():
    _, other = _s31_branch(SYSTEM_H.read_text(), "#if defined(K1_PLATFORM_S31)\n  // DEF-004")
    assert other.strip() == "#ifndef K1_PLATFORM_P4\n  USBSerial.setTxTimeoutMs(20);\n#endif"


def test_the_status_line_is_skipped_on_the_s31_when_the_tx_ring_has_no_room():
    text = I2S_AUDIO_H.read_text()
    s31, other = _s31_branch(text, "#if defined(K1_PLATFORM_S31) && !defined(K1_EMU_FIXTURE)\n  // DEF-004")
    assert re.search(r"if \(AP_STREAM_ENABLED && millis\(\) - last_ap_dbg > K1_AP_STREAM_INTERVAL_MS &&\s*"
                     r"USBSerial\.availableForWrite\(\) >= K1_AP_STREAM_MIN_TX_FREE\) \{", s31), (
        "the [AP] status line is printed on the S31 without first checking that the TX ring has room")
    assert other.strip() == "if (AP_STREAM_ENABLED && millis() - last_ap_dbg > K1_AP_STREAM_INTERVAL_MS) {", (
        "the status-line condition for every other chip changed")
    need = int(re.search(r"#define K1_AP_STREAM_MIN_TX_FREE (\d+)", text).group(1))
    ring = int(re.search(r"USBSerial\.setTxBufferSize\((\d+)\)", SYSTEM_H.read_text()).group(1))
    # Room for the longest status line (about 1.2 kB with every optional field) and less than the
    # whole ring, so the line still prints while a host is reading.
    assert 1536 <= need <= ring // 2, (need, ring)
