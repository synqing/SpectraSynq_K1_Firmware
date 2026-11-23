#!/usr/bin/env bash
# Tight wrapper around `pio run -e <env>` for agent use.
# Accepts exactly one env argument and rejects any dangerous token.
# This wrapper exists because Devin `Exec(pio run -e ...)` permissions are
# prefix-based and can match appended arguments.
#
# Defense in depth: the allowlist grep below already rejects any argument
# that is not exactly one of the declared allowed env names. The dangerous-token
# scan is a second layer in case the allowlist logic is ever loosened.

set -euo pipefail

if [ "$#" -ne 1 ]; then
  echo "ERROR: exactly one env argument required" >&2
  exit 1
fi

ENV="$1"

# Primary gate: exact-match allowlist. grep -w matches whole words only,
# so any argument with appended flags/spaces is rejected here.
# k1_sync_probe_{main,main_sync_only,bench} = dual-K1 sync Phase-0 probes (historical).
# k1_bench_im73d_ble = standing Captain "bench K1 firmware" (registry 2026-07-06).
# k1_bench_im69d_ble = Deck16 P0 radio baseline on the active IM69D bench base.
# k1_custom = dual-206 custom strip length (K1_CUSTOM_LED_V1); non-shippable.
# k1_bench_scheduling_stage_{min,full}_probe = non-shippable B489 Gate-2
# measurement envs (identity still enforced by k1_upload_guard.py; this wrapper
# builds only — never upload).
# k1_bench_scheduling_gdft_cross40_lane4_full_probe = non-shippable combined
# Cross40 × Lane-4 exact backend with full stage attribution (B489 only).
# k1_bench_scheduling_gdft_cross40_lane4_tempo_inc_full_probe = same surface plus
# exact rolling ACF residual candidate (B489 only).
# k1_bench_im69d_wfhyb_fade = waveform-hybrid colour-novelty A/B (mode-11 trail
# deposit + mode-32 variant pack 33-37); non-shippable, B489 only, build-only here.
# k1_main_rpl_i2sled_probe = direct Yves LCD_CAM LED emit eval (Captain GO
# 2026-08-20); non-shippable, 9087A500 only. Bench i2sled env deleted.
# k1_main_rpl_rtrace_probe = Lever-2 packed-u16 rtrace occupancy (build-only
# here; flash only after named Captain GO). 9087A500 only. Never ship.
# k1_bench_im69d_led150 = B489 150-px WS2812 sibling (GPIO39/40); look library
# K1_LOOK_LIB_WS2812_V1. Build-only here; identity still k1_upload_guard.py.
# k1_bench_im69d_led150_rtrace = WS2812 look-lib rtrace probe (2026-08-26);
# K1_LOOK_LIB_WS2812_V1 + K1_RENDER_TRACE_V1. B489A500 only. Non-shippable.
# k1_unit2_im69d_right = Bench Unit 2 product (0C54FC00, dual-206). Build-only
# here; identity still k1_upload_guard.py.
# k1_main_rpl_emu = emulator-only replay of k1_main_rpl_im69d (R3 2026-10-20,
# tools/esp_emulator). Build-only; the upload guard blocks it on every board.
# k1_main_rpl_emu_tempo_probe = emulator-only tempo lane R1 measurement probe
# (stage timers + G lines). Build-only; the upload guard blocks it.
# k1_main_rpl_emu_tempo_r1[_probe] = emulator-only tempo lane R1 flag set (+ probe).
# Build-only; the upload guard blocks both.
# k1_main_rpl_ab_bench = Main RPL A/B bench image (15 Nov 2026, 9087A500 only,
# non-shippable); k1_main_rpl_ab_bench_emu = its emulator twin (upload-blocked).
# Mode32 s2ps is an existing flag-on bench env; the Main RPL pair below is
# build-only and upload-blocked for dual-channel candidate evaluation.
ALLOWED_ENVS="k1_hardware k1_fe k1_fe_emu k1_fe_bench_b489 k1_fe_bench_b489_perf_probe k1_fe_bench_b489_scalar_probe k1_fe_bench_b489_trace_dev k1_bench_reference k1_bench_im73d k1_bench_im73d_mic_auto_telemetry k1_bench_im73d_dsr16 k1_bench_im69d k1_bench_im69d_ble k1_bench_im73d_ble k1_custom k1_sync_probe_main k1_sync_probe_main_sync_only k1_sync_probe_bench k1_bench_scheduling_stage_min_probe k1_bench_scheduling_stage_full_probe k1_bench_scheduling_gdft_cross40_lane4_full_probe k1_bench_scheduling_gdft_cross40_lane4_tempo_inc_full_probe k1_bench_im69d_wfhyb_fade k1_bench_im69d_hueaud_s2ps k1_main_rpl_im69d k1_main_rpl_im69d_position_smooth_probe k1_main_rpl_i2sled_probe k1_main_rpl_rtrace_probe k1_main_rpl_pcm1808_probe k1_main_rpl_pcm1808_shadow k1_main_rpl_im69d_p5_probe k1_main_rpl_pcm1808_shadow_p5_probe k1_main_rpl_pcm1808_line_p5_probe k1_main_rpl_pcm1808_p6_probe k1_main_rpl_st25_probe k1_usb_audio_mac_probe k1_bench_im69d_led150 k1_bench_im69d_led150_rtrace k1_b489_ws2816_reference_capture k1_unit2_im69d_right k1_main_rpl_emu k1_main_rpl_emu_position_smooth_probe k1_main_rpl_emu_tempo_probe k1_main_rpl_emu_tempo_r1 k1_main_rpl_emu_tempo_r1_probe k1_main_rpl_emu_tempo_r1_spec k1_main_rpl_emu_tempo_r1_lockoff k1_main_rpl_emu_tempo_r1_lockoff_probe k1_main_rpl_emu_tempo_r1_lockoff_unrepaired k1_main_rpl_ab_bench k1_main_rpl_ab_bench_emu"
case "$ENV" in
  k1_hardware|k1_fe|k1_fe_emu|k1_fe_bench_b489|k1_fe_bench_b489_perf_probe|k1_fe_bench_b489_scalar_probe|k1_fe_bench_b489_trace_dev|k1_bench_reference|k1_bench_im73d|k1_bench_im73d_mic_auto_telemetry|k1_bench_im73d_dsr16|k1_bench_im69d|k1_bench_im69d_ble|k1_bench_im73d_ble|k1_custom|k1_sync_probe_main|k1_sync_probe_main_sync_only|k1_sync_probe_bench|k1_bench_scheduling_stage_min_probe|k1_bench_scheduling_stage_full_probe|k1_bench_scheduling_gdft_cross40_lane4_full_probe|k1_bench_im69d_wfhyb_fade|k1_bench_im69d_hueaud_s2ps|k1_main_rpl_im69d|k1_main_rpl_im69d_position_smooth_probe|k1_main_rpl_i2sled_probe|k1_main_rpl_rtrace_probe|k1_main_rpl_pcm1808_probe|k1_main_rpl_pcm1808_shadow|k1_main_rpl_im69d_p5_probe|k1_main_rpl_pcm1808_shadow_p5_probe|k1_main_rpl_pcm1808_line_p5_probe|k1_main_rpl_pcm1808_p6_probe|k1_main_rpl_st25_probe|k1_usb_audio_mac_probe|k1_bench_im69d_led150|k1_bench_im69d_led150_rtrace|k1_b489_ws2816_reference_capture|k1_unit2_im69d_right|k1_main_rpl_emu|k1_main_rpl_emu_position_smooth_probe|k1_main_rpl_emu_tempo_probe|k1_main_rpl_emu_tempo_r1|k1_main_rpl_emu_tempo_r1_probe|k1_main_rpl_emu_tempo_r1_spec|k1_main_rpl_emu_tempo_r1_lockoff|k1_main_rpl_emu_tempo_r1_lockoff_probe|k1_main_rpl_emu_tempo_r1_lockoff_unrepaired|k1_main_rpl_ab_bench|k1_main_rpl_ab_bench_emu|k1_bench_scheduling_gdft_cross40_lane4_tempo_inc_full_probe)
    : ;;
  *)
    echo "ERROR: env '$ENV' is not in allowed list: $ALLOWED_ENVS" >&2
    exit 1
    ;;
esac

# Secondary gate: reject dangerous tokens even if the allowlist is loosened.
if [[ "$ENV" == *"upload"* ]] || \
   [[ "$ENV" == *"--target"* ]] || \
   [[ "$ENV" == *"-t"* ]] || \
   [[ "$ENV" == *"erase"* ]] || \
   [[ "$ENV" == *"monitor"* ]] || \
   [[ "$ENV" == *"device"* ]] || \
   [[ "$ENV" == *";"* ]] || \
   [[ "$ENV" == *"|"* ]] || \
   [[ "$ENV" == *"&"* ]] || \
   [[ "$ENV" == *'`'* ]] || \
   [[ "$ENV" == *'$('* ]] || \
   [[ "$ENV" == *'${'* ]] || \
   [[ "$ENV" == *'<'* ]] || \
   [[ "$ENV" == *'>'* ]] || \
   [[ "$ENV" == *$'\n'* ]]; then
  echo "ERROR: env argument contains forbidden token" >&2
  exit 1
fi

# USB probe must not install Arduino 3.3.11 into the shared production package
# store. Route it through the isolated wrapper.
if [[ "$ENV" == "k1_usb_audio_mac_probe" ]]; then
  exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/pio-build-usb-audio.sh"
fi

# Execute the narrowly-scoped build command only.
exec pio run -e "$ENV"
