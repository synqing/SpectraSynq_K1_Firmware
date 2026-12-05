#!/bin/bash
# One render-trace session per file: 7 bottom-edge modes x 8 s during music (AFE2-S7 open items, 5 Dec 2026).
# usage: sweep.sh <out_dir> <wav>
OUT=$1; WAV=$2; PY=/opt/homebrew/opt/python@3.13/bin/python3.13
LR=../../docs/forensics/runtime-evidence/20261204-fe-g02-ws2812/tools/longrun.py
ARGS=(--seconds 160 --out "$OUT" --cmd 1=:fe_ctrl=status --cmd 1.5=:fe_status --cmd 2=:secondary_mode=7 --cmd 28=:rtrace_arm=60,6)
t=28; for m in ${MODES:-7 11 20 23 18 14}; do ARGS+=(--cmd "$t=:secondary_mode=$m"); t=$((t+9)); done
ARGS+=(--cmd 90=:fe_status --cmd 92=:rtrace_dump=1)
$PY $LR "${ARGS[@]}" >/dev/null 2>&1 &
L=$!; while [ ! -s "$OUT/serial.log" ]; do sleep 0.2; done; sleep 3.8
ffmpeg -hide_banner -v error -i "$WAV" -f audiotoolbox -audio_device_index 2 -
echo "wav=$WAV" > "$OUT/playback.txt"; wait $L
