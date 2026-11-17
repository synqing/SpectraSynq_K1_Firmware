#!/usr/bin/env bash
# Lane A: refresh the S31 source list of ONE build directory, then build it. Deletes nothing.
#
#   s31_reconfigure_build.sh <pio env>
#
# Why: targets/esp32s31 lists its sources by scanning SPECTRASYNQ_K1_FIRMWARE when CMake
# configures. If a PlatformIO build is running at that moment, its temporary
# SPECTRASYNQ_K1_FIRMWARE.ino.cpp is captured as a source and stays in the graph. `idf.py
# reconfigure` re-runs CMake in place (same arguments as targets/esp32s31/build.sh), so the scan
# is repeated. Refuses to run while any other build is active or while the temporary file exists.
set -euo pipefail

ENV_NAME="${1:?usage: s31_reconfigure_build.sh <pio env>}"
REPO=/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench
S31="$REPO/targets/esp32s31"
BUILD="$S31/build/$ENV_NAME"
STRAY="$REPO/SPECTRASYNQ_K1_FIRMWARE/SPECTRASYNQ_K1_FIRMWARE.ino.cpp"

if [ "$ENV_NAME" = "k1_s31_zero_bench_ws2812" ]; then
  echo "refused: that directory is the orchestrator's flash image" >&2; exit 4
fi
if pgrep -f "scons|ninja|pio run" >/dev/null; then
  echo "refused: another build is running" >&2; pgrep -fl "scons|ninja|pio run" >&2; exit 5
fi
if [ -e "$STRAY" ]; then
  echo "refused: PlatformIO's temporary sketch file is present" >&2; exit 6
fi

IDF="${K1_S31_IDF_PATH:-$HOME/esp/esp-idf-v6.1}"
if [ -z "${IDF_PYTHON_ENV_PATH:-}" ]; then
  IDF_PYTHON_ENV_PATH="$(ls -d "$HOME"/.espressif/python_env/idf6.1_py*_env 2>/dev/null | head -1 || true)"
  export IDF_PYTHON_ENV_PATH
fi
# shellcheck disable=SC1091
. "$IDF/export.sh" >/dev/null

cd "$S31"
echo "== reconfigure $ENV_NAME"
idf.py --preview -B "$BUILD" -DK1_PROFILE="$ENV_NAME" -DSDKCONFIG="$BUILD/sdkconfig" reconfigure
echo "RECONFIGURE_EXIT=$?"

if [ -e "$STRAY" ]; then
  echo "refused: temporary sketch file appeared during the reconfigure" >&2; exit 7
fi
cd "$REPO"
echo "== build $ENV_NAME"
bash targets/esp32s31/build.sh "$ENV_NAME"
echo "BUILD_EXIT=$?"
