#!/usr/bin/env bash
# Lane A pre-run gate for an S31 image: the build must use the S31 project's own converted
# sketch and nothing from PlatformIO's temporary file. Prints facts; exit 0 only if all hold.
#   s31_image_check.sh <pio env>
set -uo pipefail
ENV_NAME="${1:?usage: s31_image_check.sh <pio env>}"
B=/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench/targets/esp32s31/build/$ENV_NAME
OBJDUMP=$(ls "$HOME"/.espressif/tools/riscv32-esp-elf/*/riscv32-esp-elf/bin/riscv32-esp-elf-objdump | tail -1)
stray_cc=$(/usr/bin/grep -c "SPECTRASYNQ_K1_FIRMWARE.ino.cpp" "$B/compile_commands.json")
sources=$(/usr/bin/grep -c '"file":' "$B/compile_commands.json")
units=$("$OBJDUMP" --dwarf=info "$B/stage/firmware.elf" 2>/dev/null | /usr/bin/grep "DW_AT_name" | /usr/bin/grep "ino.cpp" | sed 's/.*): //' | sort -u)
sha=$(/usr/bin/shasum -a 256 "$B/stage/firmware.bin" | cut -c1-64)
echo "env=$ENV_NAME sources=$sources stray_refs_in_compile_commands=$stray_cc firmware_bin_sha256=$sha"
echo "sketch compile unit(s) in the image: $units"
ok=1
[ "$stray_cc" = "0" ] || ok=0
[ "$units" = "$B/k1_sketch.ino.cpp" ] || ok=0
if [ $ok = 1 ]; then echo "S31_IMAGE_CHECK=PASS"; exit 0; else echo "S31_IMAGE_CHECK=FAIL"; exit 1; fi
