#!/usr/bin/env bash
# Build the product image k1_fe from a clean export of the base (734956d2) and from HEAD's tree, then compare
# every code and data symbol (name, section type, size). No checkout is changed.
set -uo pipefail
REPO=/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench
S=$REPO/_scratch/20261126-s31-bloom-reference-and-hybrid-port/fe-unchanged
HEAD_SHA=$(/usr/bin/git -C $REPO rev-parse --short HEAD)
mkdir -p $S
for side in base head; do
  rev=734956d2; [ $side = head ] && rev=$HEAD_SHA
  rm -rf $S/$side; mkdir -p $S/$side
  /usr/bin/git -C $REPO archive $rev SPECTRASYNQ_K1_FIRMWARE platformio.ini targets libraries scripts | tar -x -C $S/$side
  # untracked build inputs (identical for both sides): managed components
  [ -d $S/$side/targets/esp32s31/managed_components ] || cp -cR $REPO/targets/esp32s31/managed_components $S/$side/targets/esp32s31/
  (cd $S/$side && bash targets/esp32s31/build.sh k1_fe > $S/build-$side.log 2>&1; echo "build $side exit $?" | tee -a $S/result.txt)
  NM=$(ls $HOME/.espressif/tools/riscv32-esp-elf/*/riscv32-esp-elf/bin/riscv32-esp-elf-nm | head -1)
  $NM -S --size-sort -C $S/$side/targets/esp32s31/build/k1_fe/k1_s31.elf | awk '{print $2, $3, $4, $5, $6, $7}' | sort > $S/syms-$side.txt
  SZ=$(dirname $NM)/riscv32-esp-elf-size
  $SZ -A $S/$side/targets/esp32s31/build/k1_fe/k1_s31.elf > $S/size-$side.txt
done
diff $S/syms-base.txt $S/syms-head.txt > $S/syms.diff; echo "symbol diff lines: $(wc -l < $S/syms.diff)" | tee -a $S/result.txt
diff <(awk '{print $1,$2}' $S/size-base.txt) <(awk '{print $1,$2}' $S/size-head.txt) > $S/size.diff; echo "section size diff lines: $(wc -l < $S/size.diff)" | tee -a $S/result.txt
