#!/usr/bin/env bash
# Flash one targets/esp32s31 build to the K1-FE-S31-Gx REV G02 board (ESP32-S31-Zero module,
# MAC 1c:29:04:d0:af:fa) through the BOARD's USB-C socket, and to nothing else.
#
#   tools/flash_fe_g02.sh <pio env> <log file>
#
# Port: found from the USB serial number (= MAC) in ioreg; the spare K1's own controller
# (f0:f5:bd:75:a7:f8) is refused outright. The MAC is then read back by esptool and must
# match before anything is written. Loader: esptool stub (the ROM alone cannot read flash
# above 16 MB), --before default-reset (download mode over USB, no button), --after
# watchdog-reset (the plain hard reset left this module in download mode on 17 Nov).
# Writes only what flash_args lists (bootloader 0x2000, partition table 0x8000, OTA data
# 0xe000, app 0x10000); refuses any entry that would touch the settings (0x9000-0xdfff)
# or file-system / core-dump area (0xc90000 onward). Only k1_fe_s31_ws2812 is allowed:
# the k1_s31_zero_bench_* images drive GPIO46 (line-in data) and GPIO48 (USB-C sense).
set -euo pipefail
ENV_NAME="${1:?usage: flash_fe_g02.sh <pio env> <log file>}"
LOG_IN="${2:?log file}"
mkdir -p "$(dirname "$LOG_IN")"
LOG="$(cd "$(dirname "$LOG_IN")" && pwd)/$(basename "$LOG_IN")"
MAC="1c:29:04:d0:af:fa"
REFUSED="f0:f5:bd:75:a7:f8"
case "$ENV_NAME" in
  k1_fe_s31_ws2812) ;;
  *) echo "ABORT: $ENV_NAME is not allowed on the G02 board (only k1_fe_s31_ws2812)" >&2; exit 2 ;;
esac
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../../../../.." && pwd)"
BUILD="$REPO/targets/esp32s31/build/$ENV_NAME"
ESPTOOL="$HOME/.espressif/python_env/idf6.1_py3.13_env/bin/esptool"
PY="/opt/homebrew/opt/python@3.13/bin/python3.13"

[ -f "$BUILD/flash_args" ] || { echo "no flash_args in $BUILD" >&2; exit 3; }
"$PY" - "$BUILD/flash_args" <<'EOF'
import os, sys
build = os.path.dirname(sys.argv[1])
bad = []
for line in open(sys.argv[1]).read().splitlines()[1:]:
    off, name = line.split()
    start = int(off, 16); end = start + os.path.getsize(os.path.join(build, name))
    for lo, hi, what in ((0x9000, 0xE000, "settings (NVS)"), (0xC90000, 0x2000000, "file system and core dump")):
        if start < hi and end > lo:
            bad.append(f"{name} at {off} overlaps {what}")
    print(f"  {name}: {start:#x}-{end:#x}")
if bad:
    sys.exit("ABORT: " + "; ".join(bad))
EOF

# Port by USB serial number (= MAC). Never opens a port.
PORT="$("$PY" - "$MAC" "$REFUSED" <<'EOF'
import re, subprocess, sys
want, refused = sys.argv[1].lower(), sys.argv[2].lower()
out = subprocess.run(["ioreg", "-r", "-c", "IOUSBHostDevice", "-l", "-w0"], capture_output=True, text=True, check=True).stdout
hits = []
for b in re.split(r"(?m)^(?=\+-o )", out):
    v = re.search(r'"idVendor" = (\d+)', b)
    if not v or int(v.group(1)) != 0x303A:
        continue
    s = re.search(r'"USB Serial Number" = "([^"]+)"', b)
    mac = s.group(1).lower() if s else ""
    paths = sorted(set(re.findall(r'"IOCalloutDevice" = "(/dev/cu\.[^"]+)"', b)))
    print(f"seen {mac or '?'} {','.join(paths) or 'no-port'}{' REFUSED' if mac == refused else ''}", file=sys.stderr)
    if mac == want:
        hits += paths
if len(hits) != 1:
    sys.exit(f"ABORT: expected one port for {want}, found {hits}")
print(hits[0])
EOF
)"
{
  echo "== $(date '+%Y-%m-%d %H:%M:%S %Z') flash $ENV_NAME to MAC $MAC on $PORT (board USB-C)"
  echo "== git $(/usr/bin/git -C "$REPO" rev-parse --short HEAD) branch $(/usr/bin/git -C "$REPO" branch --show-current) dirty=$(/usr/bin/git -C "$REPO" status --porcelain -- SPECTRASYNQ_K1_FIRMWARE targets platformio.ini | wc -l | tr -d ' ')"
  echo "== firmware.bin sha256 $(shasum -a 256 "$BUILD/k1_s31.bin" | cut -d' ' -f1) bytes $(stat -f %z "$BUILD/k1_s31.bin")"
} | tee "$LOG"

READ="$("$ESPTOOL" --chip esp32s31 --port "$PORT" --before default-reset --after no-reset read-mac 2>&1)" || true
echo "$READ" >> "$LOG"
echo "$READ" | /usr/bin/grep -qi "MAC: *$MAC" || { echo "ABORT: esptool did not read MAC $MAC on $PORT; nothing written" | tee -a "$LOG"; exit 4; }
echo "== MAC verified by esptool: $MAC" | tee -a "$LOG"

cd "$BUILD"
set +e
"$ESPTOOL" --chip esp32s31 --port "$PORT" -b 460800 --before default-reset --after watchdog-reset write-flash @flash_args >> "$LOG" 2>&1
RC=$?
set -e
/usr/bin/grep -E "MAC|Wrote|[Vv]erified|Hash of data|watchdog|Hard resetting|rror|atal" "$LOG" | tail -12
echo "== esptool exit $RC" | tee -a "$LOG"
exit $RC
