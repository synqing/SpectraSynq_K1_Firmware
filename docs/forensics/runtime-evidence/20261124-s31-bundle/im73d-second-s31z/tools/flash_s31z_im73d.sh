#!/usr/bin/env bash
# Flash one S31 build to the SECOND bare S31-Zero (IM73D122 unit, MAC 1c:29:04:d0:b8:92), and to nothing else.
# Dated sibling of 20261117-s31-qualify/tools/flash_s31z.sh (24 Nov 2026); only the MAC and paths differ.
#
#   tools/flash_s31z.sh <pio env> <log file> [after-mode]
#
# after-mode defaults to watchdog-reset: on this unit the RTS hard reset leaves the chip in
# download mode with the app not started (seen twice on 17 Nov 2026).
# The port is found from the unit's USB serial number (its MAC). The MAC is then read
# back through esptool and must match before anything is written. flash_args writes
# the bootloader (0x2000), partition table (0x8000), OTA data (0xe000) and the app
# (0x10000) only: the settings area (NVS, 0x9000-0xdfff) and the file system
# (0xc90000 onward) are not touched, which this script checks before writing.
set -euo pipefail
ENV_NAME="${1:?usage: flash_s31z.sh <pio env> <log file> [after-mode]}"
LOG="$(cd "$(dirname "${2:?log file}")" && pwd)/$(basename "$2")"
AFTER="${3:-watchdog-reset}"
MAC="1c:29:04:d0:b8:92"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../../../../../.." && pwd)"
SESS="$REPO/docs/forensics/runtime-evidence/20261117-s31-qualify/tools/sess.py"
BUILD="$REPO/targets/esp32s31/build/$ENV_NAME"
ESPTOOL="$HOME/.espressif/python_env/idf6.1_py3.13_env/bin/esptool"
PY="/opt/homebrew/bin/python3.14"

[ -f "$BUILD/flash_args" ] || { echo "no flash_args in $BUILD" >&2; exit 3; }
# Refuse any flash_args that would write into the settings or file-system areas.
"$PY" - "$BUILD/flash_args" <<'EOF'
import os, sys
build = os.path.dirname(sys.argv[1])
bad = []
for line in open(sys.argv[1]).read().splitlines()[1:]:
    off, name = line.split()
    start = int(off, 16); end = start + os.path.getsize(os.path.join(build, name))
    for lo, hi, what in ((0x9000, 0xE000, "settings (NVS)"), (0xC90000, 0x1000000, "file system and core dump")):
        if start < hi and end > lo:
            bad.append(f"{name} at {off} overlaps {what}")
    print(f"  {name}: {start:#x}-{end:#x}")
if bad:
    sys.exit("ABORT: " + "; ".join(bad))
EOF

PORT="$("$PY" "$SESS" --mac "$MAC" --resolve-only)"
{
  echo "== $(date '+%Y-%m-%d %H:%M:%S %Z') flash $ENV_NAME to MAC $MAC on $PORT"
  echo "== git $(/usr/bin/git -C "$REPO" rev-parse --short HEAD) dirty=$(/usr/bin/git -C "$REPO" status --porcelain -- SPECTRASYNQ_K1_FIRMWARE targets platformio.ini | wc -l | tr -d ' ')"
  echo "== firmware.bin sha256 $(shasum -a 256 "$BUILD/k1_s31.bin" | cut -d' ' -f1) bytes $(stat -f %z "$BUILD/k1_s31.bin")"
} | tee "$LOG"

READ="$("$ESPTOOL" --chip esp32s31 --port "$PORT" --no-stub --after no-reset read-mac 2>&1)"
echo "$READ" >> "$LOG"
echo "$READ" | /usr/bin/grep -qi "MAC: *$MAC" || { echo "ABORT: esptool did not read MAC $MAC on $PORT; nothing written" | tee -a "$LOG"; exit 4; }
echo "== MAC verified by esptool: $MAC" | tee -a "$LOG"

cd "$BUILD"
"$ESPTOOL" --chip esp32s31 --port "$PORT" -b 460800 --before no-reset --after "$AFTER" --no-stub write-flash @flash_args 2>&1 | tee -a "$LOG" | /usr/bin/grep -E "MAC|Wrote|verified|Hard resetting|error|Error|fatal|Fatal|watchdog" || true
echo "== esptool exit ${PIPESTATUS[0]}" | tee -a "$LOG"
