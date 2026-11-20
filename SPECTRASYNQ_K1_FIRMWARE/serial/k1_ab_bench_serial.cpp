// k1_ab_bench_serial.cpp — K1 A/B bench serial controls (2026-11-15).
// ============================================================================
// Bench env k1_main_rpl_ab_bench only (K1_AB_BENCH_V1). Without the flag this
// translation unit is empty.
//
// Every command is routed on secondaryMode, exactly as :palette_mode= is:
// :secondary_control=false → edge A (primary), :secondary_control=true → edge B.
//   :hue_drive=0|1|2   0 today's rule, 1 ranked (K1_HUE_DRIVE_EQ_V1 law),
//                      2 ranked moved onto hits
//   :pal_map=0|1       0 wrap, 1 there and back
//   :hue_speed=<x>     speed multiplier for drives 1 and 2 (0..20)
//   :bulb_opacity=<x>  edge B's own Bulb when routed to B (serial_cmd_handlers.cpp)
// Nothing here is saved to the config file; a reboot returns to today's state.
// ============================================================================
#ifdef K1_AB_BENCH_V1

#include <Arduino.h>
#include "serial_typed_dispatch.h"
#include "serial_tx.h"
#include "serial_parse_helpers.h"
#include "globals.h"

static const char* k1_ab_edge_label() {
  return secondaryMode ? "secondary" : "primary";
}

static bool k1_ab_parse_uint(const char* data, uint8_t max_value, uint8_t* out) {
  if (data == nullptr || data[0] < '0' || data[0] > '9' || data[1] != 0) {
    return false;
  }
  const uint8_t v = uint8_t(data[0] - '0');
  if (v > max_value) {
    return false;
  }
  *out = v;
  return true;
}

bool serial_typed_ab_bench(const char* command_type, char* command_data) {
  K1AbHueChannel& c = k1_ab_hue[secondaryMode ? 1 : 0];
  if (strcmp(command_type, "hue_drive") == 0) {
    uint8_t v = 0;
    if (!k1_ab_parse_uint(command_data, 2, &v)) {
      bad_command(command_type, command_data);
      return true;
    }
    c.drive = v;
    tx_begin();
    USBSerial.print("HUE_DRIVE (");
    USBSerial.print(k1_ab_edge_label());
    USBSerial.print("): ");
    USBSerial.println(c.drive);
    tx_end();
    return true;
  }
  if (strcmp(command_type, "pal_map") == 0) {
    uint8_t v = 0;
    if (!k1_ab_parse_uint(command_data, 1, &v)) {
      bad_command(command_type, command_data);
      return true;
    }
    c.pal_map = v;
    tx_begin();
    USBSerial.print("PAL_MAP (");
    USBSerial.print(k1_ab_edge_label());
    USBSerial.print("): ");
    USBSerial.println(c.pal_map == 1 ? "1 (there and back)" : "0 (wrap)");
    tx_end();
    return true;
  }
  if (strcmp(command_type, "hue_speed") == 0) {
    float v = 0.0f;
    if (!vp_parse_float_clamped(command_data, 0.0f, 20.0f, &v)) {
      bad_command(command_type, command_data);
      return true;
    }
    c.speed_mult = v;
    tx_begin();
    USBSerial.print("HUE_SPEED (");
    USBSerial.print(k1_ab_edge_label());
    USBSerial.print("): ");
    USBSerial.print(c.speed_mult, 3);
    USBSerial.println(c.drive == 0 ? " (applies to hue_drive 1 and 2; this edge is on 0)" : "");
    tx_end();
    return true;
  }
  bad_command(command_type, command_data);
  return true;
}

// Per-edge echo for :secondary_status. Caller holds tx_begin().
void k1_ab_print_status() {
  for (uint8_t ch = 0; ch < 2; ch++) {
    const K1AbHueChannel& c = k1_ab_hue[ch];
    USBSerial.print(ch == 0 ? "AB_EDGE_A (primary): " : "AB_EDGE_B (secondary): ");
    USBSerial.print("auto_shift=");
    USBSerial.print((ch == 0 ? CONFIG.AUTO_COLOR_SHIFT : SECONDARY_AUTO_COLOR_SHIFT) ? "on" : "off");
    USBSerial.print(" hue_drive=");
    USBSerial.print(c.drive);
    USBSerial.print(" pal_map=");
    USBSerial.print(c.pal_map);
    USBSerial.print(" hue_speed=");
    USBSerial.print(c.speed_mult, 3);
    USBSerial.print(" bulb=");
    USBSerial.print(ch == 0 ? CONFIG.BULB_OPACITY : SECONDARY_BULB_OPACITY, 3);
    USBSerial.print(" hue_position=");
    USBSerial.print(float(c.position), 4);
    USBSerial.print(" hue_shift_speed=");
    USBSerial.println(float(c.shift_speed), 6);
  }
  USBSerial.print("AB_RANK: pct=");
  USBSerial.print(k1_ab_rank.pct, 3);
  USBSerial.print(" wake=");
  USBSerial.print(k1_ab_rank.wake, 3);
  USBSerial.print(" fill=");
  USBSerial.println(k1_ab_rank.fill);
}

#endif  // K1_AB_BENCH_V1
