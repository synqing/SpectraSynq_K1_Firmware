/*----------------------------------------
  SERIAL CONFIG-SETTER HANDLERS (pure CONFIG setters) — implementation
  ----------------------------------------
  Bodies lifted VERBATIM from serial_menu.h parse_command() Stage-B ladder
  (Phase A Lane 2, S4 / Unit H first slice). Statement-identical to
  serial_menu.h@HEAD; declarations live in serial_cmd_handlers.h.

  Gated by the S3.0 serial_replay golden — it must reproduce byte-for-byte after
  this move (tests/test_golden_master.py + harness_selftest.py Gate-Fα).
*/

#include "serial_cmd_handlers.h"

#ifdef K1_BLE_REMOTED
#include "ble_remoted_central.h"
#endif

#ifdef K1_STM
#include "k1_audio_snapshot.h"  // K1StmResult + k1_stm_read() for the `stm` readout (bench K1_STM only)
#endif

#include "globals.h"               // CONFIG, CONFIG_DEFAULTS, USBSerial, FastLED, gGradientPaletteCount
#include "constants.h"             // NUM_FREQS, CHROMA_PROFILE_*, SAMPLE_HISTORY_LENGTH
#include "serial_tx.h"             // tx_begin / tx_end / bad_command
#ifdef K1_EMU_FIXTURE
#include "../audio/k1_emu_fixture.h"  // emulator replay only: report the installed power limit
#endif
#include "serial_parse_helpers.h"  // vp_parse_bool / vp_parse_float
#include "k1_effect_queue.h"        // k1_queue_* setters/getters + K1_QUEUE_* enums (queue family)
#include "k1_smart_director.h"      // K1SmartDirectorConfig + k1_smart_director_config/set_config (smart_director)
#include "k1_mode_selection.h"      // k1_mode_selection_init (smart_switching)
#include "k1_visual_hooks.h"        // K1VisualHookConfig + k1_visual_hooks_config/set_config (smart_visual)
#include "k1_edgemixer.h"      // K1EdgeMixerConfig/K1EdgeMixerMode + k1_edgemixer_config/set_config (edge_mixer)
#ifdef K1_EFFECT_REGISTRY_V1
#include "EffectRegistry.h"         // k1::effects::framework::registry_* (mode family registry branch; same guard as serial_menu.h:27)
#endif
#ifdef K1_EFFECT_FRAMEWORK_V1
#include "beat_aware_director.h"     // bad_director_set_enabled (beat_director family; same guard as serial_menu.h:24)
#endif
#ifdef ENABLE_GDFT_HARNESS
#include "gdft_harness.h"            // gdft_run_single/sweep/agc_probe (inline, #pragma once, ODR-safe;
                                     // self-declares IRAM_ATTR process_GDFT, defined in audio/k1_gdft_core.cpp).
                                     // Same single gate as serial_menu.h:2630. The host replay oracle compiles
                                     // this TU with the flag OFF, so this include + the gated dispatcher
                                     // preprocess out there — no host-link surgery (gdft_harness family).
#endif

#include <stdint.h>
#include <stdlib.h>                // atol / atoi / atof
#include <string.h>                // strcmp

// Cross-TU edges (static -> extern): the device-persistence side-effects are
// header-body functions in persistence/bridge_fs.h (save_config:77,
// save_config_delayed:110), visible in the .ino include context. Forward-declare
// them here — same pattern as audio/k1_gdft_core.cpp:48 and
// control/k1_effect_queue.cpp:34 — so the moved bodies link against that storage.
extern void save_config();
extern void save_config_delayed();

// set_preset() is an external-linkage header-body fn in system/presets.h (included
// ONLY by the .ino TU, so the firmware links that single definition). Forward-declare
// here — same cross-TU pattern as save_config_delayed above — so the moved preset body
// links against it. (Host: the serial_replay oracle driver provides void set_preset(char*){}.)
extern void set_preset(char* preset_name);

// reboot() is the device restart entry point (defined in the driver / .ino TU;
// declared extern at serial_menu.h:47). The 7 reboot-bearing setters (S4.1) end
// with reboot() after persisting + echoing — forward-declare it here so the moved
// bodies link against that single definition (host-stubbed in the serial_replay
// oracle, which records the fire instead of restarting).
extern void reboot();

// serial_print_palette_line() is an external-linkage free function defined in
// serial_menu.h:962 (palette name echo). The palette_index setter calls it; forward
// declare so this TU links against that single definition.
void serial_print_palette_line(const char* label, uint8_t index);

// vp_set_flag_command / vp_set_float_command are external-linkage free functions
// defined in serial_menu.h:876/893 (the VP tuning helpers). The VP-tuning dispatcher
// calls them; forward-declare here so this TU links against that single definition
// (same pattern as serial_print_palette_line above).
bool vp_set_flag_command(const char* command_type, const char* command_data, bool* flag);
bool vp_set_float_command(const char* command_type, const char* command_data, float* value, float min_value, float max_value);

// serial_mode_name() + serial_print_mode_line() are external-linkage free functions in
// serial_menu.h (the single .ino includer). serial_mode_name was widened from
// `static inline` to external linkage for this lift (statement-identical body);
// serial_print_mode_line was already external (serial_menu.h:950, like
// serial_print_palette_line above). Forward-declare both so this TU links against those
// single definitions — secondary_mode calls serial_mode_name in both branches, and both
// set_mode/secondary_mode call serial_print_mode_line under K1_EFFECT_REGISTRY_V1.
const char* serial_mode_name(uint8_t mode);
void serial_print_mode_line(const char* label, uint8_t mode);

// serial_print_beat_director_status() is an external-linkage free function defined in
// serial_menu.h:395 — itself inside #ifdef K1_EFFECT_FRAMEWORK_V1, so it exists ONLY under
// the flag. The beat_director dispatcher calls it; forward-declare under the SAME flag so
// this TU links it only where it exists (gate-matched).
#ifdef K1_EFFECT_FRAMEWORK_V1
void serial_print_beat_director_status();
#endif

// ---------------------------------------------------------------------------
// serial_cmd_dispatch_pure_setter — the 23 pure CONFIG setters, lifted verbatim
// from parse_command()'s else-if ladder. The `if (false) {}` opener lets every
// real branch keep its original `else if (strcmp(command_type, "<name>") == 0)`
// text (statement-identical to serial_menu.h@HEAD). Returns true iff a branch
// matched; false routes parse_command back to its remaining ladder + bad_command.
// ---------------------------------------------------------------------------
bool serial_cmd_dispatch_pure_setter(const char* command_type, char* command_data) {
    if (false) {}

#ifdef K1_BLE_REMOTED
    else if (strcmp(command_type, "deck_proof") == 0) {
      k1_ble_remoted_proof(command_data);
    }
#endif

    else if (strcmp(command_type, "photons") == 0) {
      float value = 0.0f;
      if (vp_parse_float(command_data, &value)) {
        CONFIG.PHOTONS = constrain(value, 0.05f, 1.0f);
        save_config_delayed();
        tx_begin();
        USBSerial.print("CONFIG.PHOTONS: ");
        USBSerial.println(CONFIG.PHOTONS, 6);
        tx_end();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "chroma") == 0) {
      float value = 0.0f;
      if (vp_parse_float(command_data, &value)) {
        CONFIG.CHROMA = constrain(value, 0.0f, 1.0f);
        save_config_delayed();
        tx_begin();
        USBSerial.print("CONFIG.CHROMA: ");
        USBSerial.println(CONFIG.CHROMA, 6);
        tx_end();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "mood") == 0) {
      float value = 0.0f;
      if (vp_parse_float(command_data, &value)) {
        CONFIG.MOOD = constrain(value, 0.0f, 1.0f);
        save_config_delayed();
        tx_begin();
        USBSerial.print("CONFIG.MOOD: ");
        USBSerial.println(CONFIG.MOOD, 6);
        tx_end();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "palette_mode") == 0) {
      bool value = false;
      if (vp_parse_bool(command_data, &value)) {
        // Always the primary (upper) edge, like palette_index and every other
        // typed primary setter; secondary_palette_mode sets the lower edge. Until
        // 23 Nov 2026 this one command followed the encoder target
        // (secondary_control) and silently hit the lower edge (vp-audit fault 3).
        // The '/' hotkey still follows the encoder target.
        CONFIG.PALETTE_MODE_ENABLED = value;
        save_config_delayed();
        tx_begin();
        USBSerial.print("PALETTE_MODE (primary): ");
        USBSerial.println(CONFIG.PALETTE_MODE_ENABLED ? "on" : "off");
        tx_end();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "palette_index") == 0) {
      int index = atoi(command_data);
      if (index >= 0 && index < gGradientPaletteCount) {
        CONFIG.PALETTE_INDEX = index;
        CONFIG.PALETTE_MODE_ENABLED = true;
        save_config_delayed();
        tx_begin();
        serial_print_palette_line("PALETTE", CONFIG.PALETTE_INDEX);
        tx_end();
      } else {
        bad_command(command_type, command_data);
      }
    }

    // Set Square Iterations ----------------------------------
    else if (strcmp(command_type, "square_iter") == 0) {
      if (strcmp(command_data, "default") == 0) {
        CONFIG.SQUARE_ITER = CONFIG_DEFAULTS.SQUARE_ITER;
      } else {
        int32_t value = 0;  // atol() turned non-numeric text into 0 and saved it
        if (!vp_parse_i32(command_data, &value)) {
          bad_command(command_type, command_data);
          return true;
        }
        CONFIG.SQUARE_ITER = constrain(value, 0, 10);
      }
      save_config_delayed();

      tx_begin();
      USBSerial.print("CONFIG.SQUARE_ITER: ");
      USBSerial.println(CONFIG.SQUARE_ITER);
      tx_end();
    }

    // Set LED Interpolation ----------------------------
    else if (strcmp(command_type, "led_interpolation") == 0) {
      bool good = false;
      if (strcmp(command_data, "default") == 0) {
        CONFIG.LED_INTERPOLATION = CONFIG_DEFAULTS.LED_INTERPOLATION;
        good = true;
      } else if (strcmp(command_data, "true") == 0) {
        CONFIG.LED_INTERPOLATION = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        CONFIG.LED_INTERPOLATION = false;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        save_config_delayed();
        tx_begin();
        USBSerial.print("CONFIG.LED_INTERPOLATION: ");
        USBSerial.println(CONFIG.LED_INTERPOLATION);
        tx_end();
      }
    }

    // Set Base Coat ----------------------------
    else if (strcmp(command_type, "base_coat") == 0) {
      bool good = false;
      if (strcmp(command_data, "true") == 0) {
        CONFIG.BASE_COAT = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        CONFIG.BASE_COAT = false;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        save_config_delayed();
        tx_begin();
        USBSerial.print("CONFIG.BASE_COAT: ");
        USBSerial.println(CONFIG.BASE_COAT);
        tx_end();
      }
    }

    // Set LED Temporal Dithering ----------------------------
    else if (strcmp(command_type, "temporal_dithering") == 0) {
      bool good = false;
      if (strcmp(command_data, "default") == 0) {
        CONFIG.TEMPORAL_DITHERING = CONFIG_DEFAULTS.TEMPORAL_DITHERING;
        good = true;
      } else if (strcmp(command_data, "true") == 0) {
        CONFIG.TEMPORAL_DITHERING = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        CONFIG.TEMPORAL_DITHERING = false;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        save_config_delayed();
        tx_begin();
        USBSerial.print("CONFIG.TEMPORAL_DITHERING: ");
        USBSerial.println(CONFIG.TEMPORAL_DITHERING);
        tx_end();
      }
    }

    // Set Audio Sensitivity ----------------------------
    else if (strcmp(command_type, "sensitivity") == 0) {
      bool good = false;
      if (strcmp(command_data, "default") == 0) {
        CONFIG.SENSITIVITY = CONFIG_DEFAULTS.SENSITIVITY;
        good = true;
      } else {
        float value = 0.0f;
        if (vp_parse_float(command_data, &value)) {
          CONFIG.SENSITIVITY = constrain(value, K1_SENSITIVITY_MIN, K1_SENSITIVITY_MAX);
          good = true;
        } else {
          bad_command(command_type, command_data);
        }
      }

      if (good) {
        save_config_delayed();
        tx_begin();
        USBSerial.print("CONFIG.SENSITIVITY: ");
        USBSerial.println(CONFIG.SENSITIVITY);
        tx_end();
      }
    }

    // Toggle Lightshow Mirroring ---------------------
    // BRINGUP ONLY (USB serial). NOT a product control.
    // Mirror purged from BLE/Deck 2026-08-09 — NEVER reintroduce on BLE/Deck.
    else if (strcmp(command_type, "mirror_enabled") == 0) {
      bool good = false;
      if (strcmp(command_data, "default") == 0) {
        CONFIG.MIRROR_ENABLED = CONFIG_DEFAULTS.MIRROR_ENABLED;
        good = true;
      } else if (strcmp(command_data, "true") == 0) {
        CONFIG.MIRROR_ENABLED = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        CONFIG.MIRROR_ENABLED = false;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        save_config_delayed();
        tx_begin();
        USBSerial.print("CONFIG.MIRROR_ENABLED: ");
        USBSerial.println(CONFIG.MIRROR_ENABLED);
        tx_end();
      }
    }

    // Set Sweet Spot LOW threshold -------------------
    else if (strcmp(command_type, "sweet_spot_min") == 0) {
      if (strcmp(command_data, "default") == 0) {
        CONFIG.SWEET_SPOT_MIN_LEVEL = CONFIG_DEFAULTS.SWEET_SPOT_MIN_LEVEL;
      } else {
        // Validate before narrowing: NaN (which constrain() passed through)
        // has no defined conversion to the uint32_t field.
        float value = 0.0f;
        if (!vp_parse_float_clamped(command_data, 0.0f, SERIAL_U32_FLOAT_MAX, &value)) {
          bad_command(command_type, command_data);
          return true;
        }
        CONFIG.SWEET_SPOT_MIN_LEVEL = uint32_t(value);
      }

      save_config_delayed();
      tx_begin();
      USBSerial.print("CONFIG.SWEET_SPOT_MIN_LEVEL: ");
      USBSerial.println(CONFIG.SWEET_SPOT_MIN_LEVEL);
      tx_end();
    }

    // Set Sweet Spot HIGH threshold ------------------
    else if (strcmp(command_type, "sweet_spot_max") == 0) {
      if (strcmp(command_data, "default") == 0) {
        CONFIG.SWEET_SPOT_MAX_LEVEL = CONFIG_DEFAULTS.SWEET_SPOT_MAX_LEVEL;
      } else {
        float value = 0.0f;
        if (!vp_parse_float_clamped(command_data, 0.0f, SERIAL_U32_FLOAT_MAX, &value)) {
          bad_command(command_type, command_data);
          return true;
        }
        CONFIG.SWEET_SPOT_MAX_LEVEL = uint32_t(value);
      }

      save_config_delayed();
      tx_begin();
      USBSerial.print("CONFIG.SWEET_SPOT_MAX_LEVEL: ");
      USBSerial.println(CONFIG.SWEET_SPOT_MAX_LEVEL);
      tx_end();
    }

    // Set Chromagram Range ---------------
    else if (strcmp(command_type, "chromagram_range") == 0) {
      if (strcmp(command_data, "default") == 0) {
        CONFIG.CHROMAGRAM_RANGE = CONFIG_DEFAULTS.CHROMAGRAM_RANGE;
      } else {
        float value = 0.0f;
        if (!vp_parse_float_clamped(command_data, 1.0f, float(NUM_FREQS), &value)) {
          bad_command(command_type, command_data);
          return true;
        }
        CONFIG.CHROMAGRAM_RANGE = uint8_t(value);
      }

      save_config_delayed();
      tx_begin();
      USBSerial.print("CONFIG.CHROMAGRAM_RANGE: ");
      USBSerial.println(CONFIG.CHROMAGRAM_RANGE);
      tx_end();
    }

    // Set Standby Dimming — STRUCK 2026-08-09: not operator-selectable.
    // Legacy `:standby_dimming=*` falls through to bad_command.

    // Set if image should be reversed ------------------------
    else if (strcmp(command_type, "reverse_order") == 0) {
      bool good = false;
      if (strcmp(command_data, "default") == 0) {
        CONFIG.REVERSE_ORDER = CONFIG_DEFAULTS.REVERSE_ORDER;
        good = true;
      } else if (strcmp(command_data, "true") == 0) {
        CONFIG.REVERSE_ORDER = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        CONFIG.REVERSE_ORDER = false;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        save_config_delayed();
        tx_begin();
        USBSerial.print("CONFIG.REVERSE_ORDER: ");
        USBSerial.println(CONFIG.REVERSE_ORDER);
        tx_end();
      }
    }

    // Set max LED current ----------------------------
    else if (strcmp(command_type, "max_current_ma") == 0) {
      if (strcmp(command_data, "default") == 0) {
        CONFIG.MAX_CURRENT_MA = CONFIG_DEFAULTS.MAX_CURRENT_MA;
      } else {
        float value = 0.0f;
        if (!vp_parse_float_clamped(command_data, 0.0f, SERIAL_U32_FLOAT_MAX, &value)) {
          bad_command(command_type, command_data);
          return true;
        }
        CONFIG.MAX_CURRENT_MA = uint32_t(value);
      }

#ifndef K1_FE_BOARD_GX
      FastLED.setMaxPowerInVoltsAndMilliamps(5.0, CONFIG.MAX_CURRENT_MA);
#endif  // Gx consumes CONFIG in the shared logical RGB16 limiter, before packing
#ifdef K1_EMU_FIXTURE
      k1_emu_fixture_note_power_limit_mw((uint32_t)(5 * CONFIG.MAX_CURRENT_MA));
#endif

      save_config_delayed();
      tx_begin();
      USBSerial.print("CONFIG.MAX_CURRENT_MA: ");
      USBSerial.println(CONFIG.MAX_CURRENT_MA);
      tx_end();
    }

    // Toggle Color Shift ---------------------------------
    else if (strcmp(command_type, "auto_color_shift") == 0) {
      bool good = false;
      if (strcmp(command_data, "default") == 0) {
        CONFIG.AUTO_COLOR_SHIFT = CONFIG_DEFAULTS.AUTO_COLOR_SHIFT;
        good = true;
      } else if (strcmp(command_data, "true") == 0) {
        CONFIG.AUTO_COLOR_SHIFT = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        CONFIG.AUTO_COLOR_SHIFT = false;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        save_config_delayed();
        tx_begin();
        USBSerial.print("CONFIG.AUTO_COLOR_SHIFT: ");
        USBSerial.println(CONFIG.AUTO_COLOR_SHIFT);
        tx_end();
      }
    }

    // Set Incandescent LUT intensity ----------------------------
    else if (strcmp(command_type, "incandescent_filter") == 0) {
      if (strcmp(command_data, "default") == 0) {
        CONFIG.INCANDESCENT_FILTER = CONFIG_DEFAULTS.INCANDESCENT_FILTER;
      } else {
        // NaN passes both comparisons; reject it before committing.
        float value = 0.0f;
        if (!vp_parse_float_clamped(command_data, 0.0f, 1.0f, &value)) {
          bad_command(command_type, command_data);
          return true;
        }
        CONFIG.INCANDESCENT_FILTER = value;
      }

      save_config_delayed();
      tx_begin();
      USBSerial.print("CONFIG.INCANDESCENT_FILTER: ");
      USBSerial.println(CONFIG.INCANDESCENT_FILTER);
      tx_end();
    }

    // Toggle Incandescent Mode ----------------------------
    else if (strcmp(command_type, "incandescent_mode") == 0) {
      bool good = false;
      if (strcmp(command_data, "default") == 0) {
        CONFIG.INCANDESCENT_MODE = CONFIG_DEFAULTS.INCANDESCENT_MODE;
        good = true;
      } else if (strcmp(command_data, "true") == 0) {
        CONFIG.INCANDESCENT_MODE = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        CONFIG.INCANDESCENT_MODE = false;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        save_config_delayed();
        tx_begin();
        USBSerial.print("CONFIG.INCANDESCENT_MODE: ");
        USBSerial.println(CONFIG.INCANDESCENT_MODE);
        tx_end();
      }
    }

    // Set Bulb Cover Opacity ----------------------------
    else if (strcmp(command_type, "bulb_opacity") == 0) {
#ifdef K1_AB_BENCH_V1
      // A/B bench: routed on secondaryMode like :palette_mode=. Edge B's Bulb
      // is not saved; edge A keeps today's saved CONFIG.BULB_OPACITY path.
      if (secondaryMode) {
        float value = 0.0f;
        if (strcmp(command_data, "default") == 0) {
          value = 0.0f;
        } else if (!vp_parse_float_clamped(command_data, 0.0f, 1.0f, &value)) {
          bad_command(command_type, command_data);
          return true;
        }
        SECONDARY_BULB_OPACITY = value;
        tx_begin();
        USBSerial.print("BULB_OPACITY (secondary): ");
        USBSerial.println(SECONDARY_BULB_OPACITY, 3);
        tx_end();
        return true;
      }
#endif
      if (strcmp(command_data, "default") == 0) {
        CONFIG.BULB_OPACITY = CONFIG_DEFAULTS.BULB_OPACITY;
      } else {
        // NaN passes both comparisons below; reject it before committing.
        float value = 0.0f;
        if (!vp_parse_float_clamped(command_data, 0.0f, 1.0f, &value)) {
          bad_command(command_type, command_data);
          return true;
        }
        CONFIG.BULB_OPACITY = value;
      }

      save_config_delayed();
      tx_begin();
      USBSerial.print("CONFIG.BULB_OPACITY: ");
      USBSerial.println(CONFIG.BULB_OPACITY);
      tx_end();
    }

    // Set Saturation ----------------------------
    else if (strcmp(command_type, "saturation") == 0) {
      if (strcmp(command_data, "default") == 0) {
        CONFIG.SATURATION = CONFIG_DEFAULTS.SATURATION;
      } else {
        float value = 0.0f;
        if (!vp_parse_float_clamped(command_data, 0.0f, 1.0f, &value)) {
          bad_command(command_type, command_data);
          return true;
        }
        CONFIG.SATURATION = value;
      }

      save_config_delayed();
      tx_begin();
      USBSerial.print("CONFIG.SATURATION: ");
      USBSerial.println(CONFIG.SATURATION);
      tx_end();
    }

    // Set Prism Count ----------------------------------------
    else if (strcmp(command_type, "prism_count") == 0) {
      bool good = false;
      if (strcmp(command_data, "default") == 0) {
        good = true;
        CONFIG.PRISM_COUNT = CONFIG_DEFAULTS.PRISM_COUNT;
      } else {
        int32_t value = 0;
        good = vp_parse_i32(command_data, &value);
        if (good) {
          CONFIG.PRISM_COUNT = constrain(value, 0, 10);
        } else {
          bad_command(command_type, command_data);
        }
      }

      if (good) {
        save_config();
        tx_begin();
        USBSerial.print("CONFIG.PRISM_COUNT: ");
        USBSerial.println(CONFIG.PRISM_COUNT);
        tx_end();
      }
    }

    else {
      return false;  // not a pure setter — let parse_command's ladder continue
    }

    return true;
}

// ---------------------------------------------------------------------------
// serial_cmd_dispatch_reboot_setter — the 7 CLEAN reboot-bearing CONFIG setters,
// lifted verbatim from parse_command()'s else-if ladder (S4.1). Same `if (false) {}`
// opener + per-branch `else if (strcmp(...) == 0)` structure as the pure dispatcher,
// so each body is statement-identical to serial_menu.h@HEAD. Each ends with reboot()
// after save_config() (IMMEDIATE) + echo. Returns true iff a branch matched; false
// routes parse_command back to its remaining ladder + bad_command. Gated by the S3.1
// serial_replay golden (reboot:true + save_config:true on all 7) — it must reproduce
// byte-for-byte after this move.
// ---------------------------------------------------------------------------
bool serial_cmd_dispatch_reboot_setter(const char* command_type, char* command_data) {
    if (false) {}

    // Set Sample Rate ----------------------------------------
    else if (strcmp(command_type, "sample_rate") == 0) {
      bool good = false;
      if (strcmp(command_data, "default") == 0) {
        good = true;
        CONFIG.SAMPLE_RATE = CONFIG_DEFAULTS.SAMPLE_RATE;
      } else {
        int32_t value = 0;
        good = vp_parse_i32(command_data, &value);
        if (good) {
          CONFIG.SAMPLE_RATE = constrain(value, 6400, 44100);
        } else {
          bad_command(command_type, command_data);  // no save, no reboot
        }
      }

      if (good) {
        save_config();
        tx_begin();
        USBSerial.print("CONFIG.SAMPLE_RATE: ");
        USBSerial.println(CONFIG.SAMPLE_RATE);
        tx_end();
        reboot();
      }
    }

    // Set Note Offset ----------------------------------------
    else if (strcmp(command_type, "note_offset") == 0) {
      if (strcmp(command_data, "default") == 0) {
        CONFIG.NOTE_OFFSET = CONFIG_DEFAULTS.NOTE_OFFSET;
      } else {
        // Validate first: atol() turned text (or a bare read) into 0, which was
        // saved and rebooted into the 55 Hz profile. notes[] has
        // K1_NOTE_OFFSET_MAX + NUM_FREQS entries; a larger offset made
        // precompute_goertzel_constants() read past the table every boot.
        int32_t value = 0;
        if (!vp_parse_i32(command_data, &value)) {
          bad_command(command_type, command_data);
          return true;  // handled: nothing stored, no reboot
        }
        CONFIG.NOTE_OFFSET = uint8_t(constrain(value, 0, (int32_t)K1_NOTE_OFFSET_MAX));
      }
      save_config();
      tx_begin();
      USBSerial.print("CONFIG.NOTE_OFFSET: ");
      USBSerial.println(CONFIG.NOTE_OFFSET);
      tx_end();
      reboot();
    }

    // Set LED Type ---------------------------------------
    else if (strcmp(command_type, "led_type") == 0) {
      bool good = false;
      if (strcmp(command_data, "neopixel") == 0) {
        CONFIG.LED_TYPE = LED_NEOPIXEL;
        CONFIG.LED_COLOR_ORDER = GRB;
        good = true;
      }
      else if (strcmp(command_data, "neopixel_x2") == 0) {
        CONFIG.LED_TYPE = LED_NEOPIXEL_X2;
        CONFIG.LED_COLOR_ORDER = GRB;
        good = true;
      } else if (strcmp(command_data, "dotstar") == 0) {
        CONFIG.LED_TYPE = LED_DOTSTAR;
        CONFIG.LED_COLOR_ORDER = BGR;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        save_config();
        tx_begin();
        USBSerial.print("CONFIG.LED_TYPE: ");
        USBSerial.println(CONFIG.LED_TYPE);
        tx_end();
        reboot();
      }
    }

    // Set LED Count ------------------------------------
    else if (strcmp(command_type, "led_count") == 0) {
      // The LED buffers are allocated once at boot for LED_COUNT_VALUE and
      // init_system() forces CONFIG.LED_COUNT back to it on every boot, so no
      // other count can ever take effect. Storing one anyway let the render
      // task and reboot()'s fade loop past the boot-sized buffers before the
      // restart. Validate before committing; anything else changes nothing.
      uint32_t requested = 0;
      if (strcmp(command_data, "default") == 0) {
        requested = LED_COUNT_VALUE;
      } else if (!vp_parse_u32(command_data, &requested)) {
        requested = 0;
      }
      if (requested != LED_COUNT_VALUE) {
        bad_command(command_type, command_data);
        return true;  // handled: rejected, nothing stored, no reboot
      }
      CONFIG.LED_COUNT = LED_COUNT_VALUE;

      save_config();
      tx_begin();
      USBSerial.print("CONFIG.LED_COUNT: ");
      USBSerial.println(CONFIG.LED_COUNT);
      tx_end();
      reboot();
    }

    // Set LED Color Order ----------------------------
    else if (strcmp(command_type, "led_color_order") == 0) {
      bool good = false;
      if (strcmp(command_data, "default") == 0) {
        CONFIG.LED_COLOR_ORDER = CONFIG_DEFAULTS.LED_COLOR_ORDER;
        good = true;
      } else if (strcmp(command_data, "GRB") == 0) {
        CONFIG.LED_COLOR_ORDER = GRB;
        good = true;
      } else if (strcmp(command_data, "RGB") == 0) {
        CONFIG.LED_COLOR_ORDER = RGB;
        good = true;
      } else if (strcmp(command_data, "BGR") == 0) {
        CONFIG.LED_COLOR_ORDER = BGR;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        save_config();
        tx_begin();
        USBSerial.print("CONFIG.LED_COLOR_ORDER: ");
        USBSerial.println(CONFIG.LED_COLOR_ORDER);
        tx_end();
        reboot();
      }
    }

    // Set Samples Per Chunk ---------------------------
    else if (strcmp(command_type, "samples_per_chunk") == 0) {
      if (strcmp(command_data, "default") == 0) {
        CONFIG.SAMPLES_PER_CHUNK = CONFIG_DEFAULTS.SAMPLES_PER_CHUNK;
      } else {
        int32_t value = 0;
        if (!vp_parse_i32(command_data, &value)) {
          bad_command(command_type, command_data);
          return true;  // handled: nothing stored, no reboot
        }
        CONFIG.SAMPLES_PER_CHUNK = constrain(value, 0, (int32_t)SAMPLE_HISTORY_LENGTH);
      }

      save_config();
      tx_begin();
      USBSerial.print("CONFIG.SAMPLES_PER_CHUNK: ");
      USBSerial.println(CONFIG.SAMPLES_PER_CHUNK);
      tx_end();
      reboot();
    }

    // Toggle Boot Animation --------------------------
    else if (strcmp(command_type, "boot_animation") == 0) {
      bool good = false;
      if (strcmp(command_data, "default") == 0) {
        CONFIG.BOOT_ANIMATION = CONFIG_DEFAULTS.BOOT_ANIMATION;
        good = true;
      } else if (strcmp(command_data, "true") == 0) {
        CONFIG.BOOT_ANIMATION = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        CONFIG.BOOT_ANIMATION = false;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        save_config();
        tx_begin();
        USBSerial.print("CONFIG.BOOT_ANIMATION: ");
        USBSerial.println(CONFIG.BOOT_ANIMATION);
        tx_end();
        reboot();
      }
    }

    else {
      return false;  // not a reboot setter — let parse_command's ladder continue
    }

    return true;
}

// ---------------------------------------------------------------------------
// serial_cmd_dispatch_vp_tuning — the 17 production-live VP-tuning handlers,
// lifted VERBATIM from parse_command()'s else-if ladder (lines 3038–3104).
// The `if (false) {}` opener keeps every real branch as a statement-identical
// `else if (strcmp(command_type, "<name>") == 0)`. No save_config, no reboot.
// Returns true iff a branch matched; false routes parse_command to its remaining
// ladder + bad_command. Gated by the Fα serial_replay golden — it must reproduce
// byte-for-byte after this move (tests/test_golden_master.py + harness_selftest.py).
// ---------------------------------------------------------------------------
bool serial_cmd_dispatch_vp_tuning(const char* command_type, char* command_data) {
    if (false) {}

    else if (strcmp(command_type, "vp_agc_soft") == 0 || strcmp(command_type, "vp_fix1") == 0) {
      vp_set_flag_command(command_type, command_data, &VP_FIX_AGC_SOFT_KNEE);
    }

    else if (strcmp(command_type, "vp_chroma_gate") == 0 || strcmp(command_type, "vp_fix2") == 0) {
      vp_set_flag_command(command_type, command_data, &VP_FIX_CHROMAGRAM_SPARSENESS);
    }

    else if (strcmp(command_type, "vp_prism_off") == 0 || strcmp(command_type, "vp_fix3") == 0) {
      vp_set_flag_command(command_type, command_data, &VP_FIX_PRISM_DEFAULT_OFF);
    }

    else if (strcmp(command_type, "vp_bloom_decay") == 0 || strcmp(command_type, "vp_fix4") == 0) {
      vp_set_flag_command(command_type, command_data, &VP_FIX_BLOOM_DECAY);
    }

    else if (strcmp(command_type, "vp_hsv_source_sat") == 0 || strcmp(command_type, "vp_fix5") == 0) {
      vp_set_flag_command(command_type, command_data, &VP_FIX_HSV_SOURCE_SAT);
    }

    else if (strcmp(command_type, "vp_secondary_clean") == 0) {
      vp_set_flag_command(command_type, command_data, &VP_FIX_SECONDARY_CLEAN);
    }

    else if (strcmp(command_type, "vp_bloom_alpha") == 0) {
      vp_set_float_command(command_type, command_data, &VP_BLOOM_ALPHA, 0.80f, 1.00f);
    }

    else if (strcmp(command_type, "vp_bloom_shift") == 0) {
      vp_set_float_command(command_type, command_data, &VP_BLOOM_SHIFT_SCALE, 0.25f, 2.00f);
    }

    else if (strcmp(command_type, "vp_bloom_force_sat") == 0) {
      vp_set_flag_command(command_type, command_data, &VP_BLOOM_FORCE_SATURATION);
    }

    else if (strcmp(command_type, "vp_wave_idle_fade") == 0) {
      vp_set_float_command(command_type, command_data, &VP_WAVEFORM_IDLE_FADE, 0.50f, 0.999f);
    }

    else if (strcmp(command_type, "vp_wave_raw_margin") == 0) {
      vp_set_float_command(command_type, command_data, &VP_WAVEFORM_REACTIVE_RAW_MARGIN, 1.00f, 3.00f);
    }

    else if (strcmp(command_type, "vp_wave_peak_floor") == 0) {
      vp_set_float_command(command_type, command_data, &VP_WAVEFORM_REACTIVE_PEAK_FLOOR, 0.00f, 1.00f);
    }

    else if (strcmp(command_type, "vp_wave_active_fade") == 0) {
      vp_set_float_command(command_type, command_data, &VP_WAVEFORM_ACTIVE_FADE_REDUCTION, 0.00f, 0.50f);
    }

    else if (strcmp(command_type, "vp_wave_blend_gain") == 0) {
      vp_set_float_command(command_type, command_data, &VP_WAVEFORM_CHROMA_BLEND_GAIN, 0.00f, 4.00f);
    }

    else if (strcmp(command_type, "vp_wave_fallback") == 0) {
      vp_set_float_command(command_type, command_data, &VP_WAVEFORM_FALLBACK_BRIGHTNESS, 0.00f, 1.00f);
    }

    else if (strcmp(command_type, "vp_wave_vu_floor") == 0) {
      vp_set_float_command(command_type, command_data, &VP_WAVEFORM_VU_FLOOR, 0.00f, 1.00f);
    }

    else if (strcmp(command_type, "vp_wave_shift") == 0) {
      vp_set_float_command(command_type, command_data, &VP_WAVEFORM_SHIFT_RATE, 0.00f, 240.00f);
    }

    else {
      return false;  // not a VP-tuning handler — let parse_command's ladder continue
    }

    return true;
}

// ---------------------------------------------------------------------------
// serial_cmd_dispatch_response_gain — the single response_gain handler, lifted
// VERBATIM from parse_command()'s ungated Stage-B branch (serial_menu.h, just
// after serial_cmd_dispatch_reboot_setter). Writes the audio_response_gain inline
// global (globals.h:48) via serial_clamp_float (MIN 0.25, MAX 4.0, DEFAULT 1.0) —
// no save_config, no reboot, and (unlike the pure setters) NO bad_command path
// (atof() fallback: garbage -> 0.0 -> clamp MIN). The `if (false) {}` opener keeps
// the single branch statement-identical. Returns true iff command_type ==
// "response_gain" (the body ran); false routes parse_command to its remaining
// ladder. UNGATED — declared, defined, and called with no #ifdef.
//
// All symbols used are already available in this TU: audio_response_gain /
// DEFAULT_AUDIO_RESPONSE_GAIN / audio_response_gain_clamped() /
// AUDIO_RESPONSE_GAIN_MIN/MAX via globals.h (+ config_types.h), serial_clamp_float
// via serial_parse_helpers.h, tx_begin/tx_end + USBSerial via serial_tx.h/globals.h,
// atof via <stdlib.h>. Gated by the Fα serial_replay golden — it must reproduce
// byte-for-byte after this move (tests/test_golden_master.py + harness_selftest.py).
// ---------------------------------------------------------------------------
bool serial_cmd_dispatch_response_gain(const char* command_type, char* command_data) {
    if (false) {}

    else if (strcmp(command_type, "response_gain") == 0) {
      if (strcmp(command_data, "default") == 0) {
        audio_response_gain = DEFAULT_AUDIO_RESPONSE_GAIN;
      } else {
        // NaN passes serial_clamp_float and reaches the core-0 sample path
        // (float-to-int16 per sample); validate before committing.
        float value = 0.0f;
        if (!vp_parse_float_clamped(command_data, AUDIO_RESPONSE_GAIN_MIN, AUDIO_RESPONSE_GAIN_MAX, &value)) {
          bad_command(command_type, command_data);
          return true;
        }
        audio_response_gain = value;
      }

      tx_begin();
      USBSerial.print("AUDIO_RESPONSE_GAIN: ");
      USBSerial.println(audio_response_gain_clamped(), 6);
      tx_end();
    }

    else {
      return false;  // not the response_gain handler — let parse_command's ladder continue
    }

    return true;
}

// ---------------------------------------------------------------------------
// serial_cmd_dispatch_queue — the effects-queue / transition family (5 handlers),
// lifted VERBATIM from parse_command()'s ungated Stage-B ladder (serial_menu.h
// spec §4 block): queue_mode, transition_style, transition_dip_ms,
// transition_xfade_ms, commit_quantise. Each calls the k1_queue_* subsystem
// (k1_effect_queue.h) — a host-stubbed FUNCTION-CALL family the replay oracle is
// blind to. The `if (false) {}` opener keeps every branch statement-identical.
// Returns true iff command_type matched one of the five; false routes parse_command
// to its remaining ladder. UNGATED — decl/def/call-site carry no #ifdef.
//
// Behaviour-preservation is proven by the STRUCTURAL-CONTRACT gate (oracle_serial_
// struct.py): the normalized body + dispatch-routing are pinned in serial_struct.
// golden and must reproduce byte-for-byte after this verbatim lift (TRIZ #13/#22 —
// the stubbed k1_queue_* sees a byte-identical call, so its behaviour is irrelevant
// to the proof). All symbols are available in this TU: k1_queue_* + K1_QUEUE_* enums
// via k1_effect_queue.h, tx_begin/tx_end/bad_command via serial_tx.h, USBSerial via
// globals.h, atoi via <stdlib.h>.
// ---------------------------------------------------------------------------
bool serial_cmd_dispatch_queue(const char* command_type, char* command_data) {
    if (false) {}

    else if (strcmp(command_type, "queue_mode") == 0) {
      if (strcmp(command_data, "on") == 0) {
        k1_queue_set_mode_enabled(true);
        tx_begin();
        USBSerial.println("QUEUE_MODE: on");
        tx_end();
      } else if (strcmp(command_data, "off") == 0) {
        k1_queue_set_mode_enabled(false);
        tx_begin();
        USBSerial.println("QUEUE_MODE: off");
        tx_end();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "transition_style") == 0) {
      if (strcmp(command_data, "dip") == 0) {
        k1_queue_set_transition_style(K1_QUEUE_TRANSITION_DIP);
        tx_begin();
        USBSerial.println("TRANSITION_STYLE: dip");
        tx_end();
      } else if (strcmp(command_data, "xfade") == 0) {
        k1_queue_set_transition_style(K1_QUEUE_TRANSITION_XFADE);
        tx_begin();
        USBSerial.println("TRANSITION_STYLE: xfade");
        tx_end();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "transition_dip_ms") == 0) {
      if (k1_queue_set_dip_ms((uint32_t)atoi(command_data))) {
        tx_begin();
        USBSerial.print("TRANSITION_DIP_MS: ");
        USBSerial.println(k1_queue_dip_ms());
        tx_end();
      } else {
        bad_command(command_type, command_data);  // valid range 60..1000
      }
    }

    else if (strcmp(command_type, "transition_xfade_ms") == 0) {
      if (k1_queue_set_xfade_ms((uint32_t)atoi(command_data))) {
        tx_begin();
        USBSerial.print("TRANSITION_XFADE_MS: ");
        USBSerial.println(k1_queue_xfade_ms());
        tx_end();
      } else {
        bad_command(command_type, command_data);  // valid range 100..3000
      }
    }

    else if (strcmp(command_type, "commit_quantise") == 0) {
      if (strcmp(command_data, "off") == 0) {
        k1_queue_set_commit_quantise(K1_QUEUE_QUANTISE_OFF);
        tx_begin();
        USBSerial.println("COMMIT_QUANTISE: off");
        tx_end();
      } else if (strcmp(command_data, "beat") == 0) {
        k1_queue_set_commit_quantise(K1_QUEUE_QUANTISE_BEAT);
        tx_begin();
        USBSerial.println("COMMIT_QUANTISE: beat");
        tx_end();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else {
      return false;  // not a queue/transition handler — let parse_command's ladder continue
    }

    return true;
}

// ---------------------------------------------------------------------------
// serial_menu.h-local helpers (EXTERNAL linkage; defined in serial_menu.h, included
// only by the .ino TU in firmware and the driver TU in the replay oracle) that the
// smart/edge dispatchers call. Forward-declared here (same pattern as the vivid
// helpers); resolved cross-TU at link. K1EdgeMixerMode comes from k1_edgemixer.h
// (included above), so k1_parse_edge_mode's prototype is valid here.
// ---------------------------------------------------------------------------
void k1_print_smart_status();
void k1_print_edge_status();
bool k1_apply_smart_scene(const char* scene);
bool k1_parse_edge_mode(const char* text, K1EdgeMixerMode* out_mode);
bool k1_parse_edge_rotation(const char* text, K1EdgeMixerRotationSpace* out_space);
bool k1_parse_edge_dual(const char* text, K1EdgeMixerDualEdge* out_dual);
bool k1_parse_edge_uniform(const char* text, bool* out_uniform);
void k1_edge_echo_if_coerced(const K1EdgeMixerConfig& e);

// ---------------------------------------------------------------------------
// serial_cmd_dispatch_smart_director — smart-director control (smart_assist /
// smart_switching / smart_confidence_floor / smart_scene), lifted VERBATIM from
// parse_command()'s ungated ladder. Calls k1_smart_director_* (director TU) +
// k1_mode_selection_init + the external serial_menu.h helpers. Behaviour-preservation
// proven by the serial_struct structural-contract golden (reproduces after this move).
// ---------------------------------------------------------------------------
bool serial_cmd_dispatch_smart_director(const char* command_type, char* command_data) {
    if (false) {}

    else if (strcmp(command_type, "smart_assist") == 0) {
      bool value = false;
      if (vp_parse_bool(command_data, &value)) {
        K1SmartDirectorConfig config = k1_smart_director_config();
        config.enabled = value;
        if (!value) {
          config.assist_switching_enabled = false;
          config.director_autonomy_enabled = false;
        }
        k1_smart_director_set_config(config);
        k1_print_smart_status();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "smart_switching") == 0) {
      bool value = false;
      if (vp_parse_bool(command_data, &value)) {
        K1SmartDirectorConfig config = k1_smart_director_config();
        config.enabled = config.enabled || value;
        config.assist_switching_enabled = value;
        k1_smart_director_set_config(config);
        k1_mode_selection_init(CONFIG.LIGHTSHOW_MODE, millis());
        k1_print_smart_status();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "smart_confidence_floor") == 0) {
      float value = 0.0f;
      if (vp_parse_float(command_data, &value)) {
        K1SmartDirectorConfig config = k1_smart_director_config();
        config.confidence_floor = constrain(value, 0.0f, 1.0f);
        k1_smart_director_set_config(config);
        k1_print_smart_status();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "smart_scene") == 0) {
      if (k1_apply_smart_scene(command_data)) {
        k1_print_smart_status();
        k1_print_edge_status();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else {
      return false;  // not a smart-director handler — let parse_command's ladder continue
    }

    return true;
}

// ---------------------------------------------------------------------------
// serial_cmd_dispatch_smart_visual — visual-hooks toggle (smart_hooks), lifted
// VERBATIM. Calls k1_visual_hooks_* (director TU) + k1_print_smart_status. Ungated.
// ---------------------------------------------------------------------------
bool serial_cmd_dispatch_smart_visual(const char* command_type, char* command_data) {
    if (false) {}

    else if (strcmp(command_type, "smart_hooks") == 0) {
      bool value = false;
      if (vp_parse_bool(command_data, &value)) {
        K1VisualHookConfig config = k1_visual_hooks_config();
        config.enabled = value;
        k1_visual_hooks_set_config(config);
        k1_print_smart_status();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else {
      return false;  // not the smart-visual handler — let parse_command's ladder continue
    }

    return true;
}

// ---------------------------------------------------------------------------
// serial_cmd_dispatch_edge_mixer — edge-mixer control (edge_enabled / edge_mode /
// edge_strength), lifted VERBATIM. Calls k1_edgemixer_* (director TU) +
// k1_parse_edge_mode + k1_print_edge_status. Ungated.
// ---------------------------------------------------------------------------
bool serial_cmd_dispatch_edge_mixer(const char* command_type, char* command_data) {
    if (false) {}

    else if (strcmp(command_type, "edge_enabled") == 0) {
      bool value = false;
      if (vp_parse_bool(command_data, &value)) {
        K1EdgeMixerConfig config = k1_edgemixer_config();
        config.enabled = value;
        k1_edgemixer_set_config(config);
        k1_print_edge_status();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "edge_mode") == 0) {
      K1EdgeMixerMode mode = K1_EDGE_MIXER_OFF;
      if (k1_parse_edge_mode(command_data, &mode)) {
        K1EdgeMixerConfig config = k1_edgemixer_config();
        config.mode = mode;
        // Same rule as hotkey G (serial_edge_cycle_mode): a colour mode is
        // visible, off is disabled. Until 23 Nov 2026 a colour mode left the
        // mixer off after edge_mode=off (vp-audit VP-SIM-RESULTS fault 1).
        config.enabled = (mode != K1_EDGE_MIXER_OFF);
        k1_edgemixer_set_config(config);
        k1_print_edge_status();
        k1_edge_echo_if_coerced(config);
      } else {
        bad_command(command_type, command_data);
      }
    }

#ifdef K1_STM
    else if (strcmp(command_type, "edge_stm") == 0) {
      // Named `edge_stm` (not `stm`) so it passes the serial_menu edge-command
      // prefix gate (strncmp(command_type, "edge_", 5)) that routes here.
      // Artefact-boundary readout of the live STM producer (bench K1_STM builds
      // only). Confirms the Core-0 producer emits real spectral-temporal modulation
      // from the mic: ready + non-zero energies under audio, ready=0 / zeros in
      // silence. The native replay test exercises the algorithm on SYNTHETIC
      // spectra; this proves the live spectrogram[] -> k1_stm_process -> snapshot
      // wiring on the real IM73D input.
      K1StmResult stm = k1_stm_read();
      tx_begin();
      USBSerial.print("[STM] ready=");
      USBSerial.print(stm.ready ? 1 : 0);
      USBSerial.print(" tE=");
      USBSerial.print(stm.temporal_energy, 4);
      USBSerial.print(" sE=");
      USBSerial.print(stm.spectral_energy, 4);
      USBSerial.print(" sp[0/10/20/30/39]=");
      USBSerial.print(stm.spectral[0], 3);  USBSerial.print('/');
      USBSerial.print(stm.spectral[10], 3); USBSerial.print('/');
      USBSerial.print(stm.spectral[20], 3); USBSerial.print('/');
      USBSerial.print(stm.spectral[30], 3); USBSerial.print('/');
      USBSerial.println(stm.spectral[39], 3);
      tx_end();
    }
#endif

    else if (strcmp(command_type, "edge_strength") == 0) {
      float value = 0.0f;
      if (vp_parse_float(command_data, &value)) {
        K1EdgeMixerConfig config = k1_edgemixer_config();
        config.strength = constrain(value, 0.0f, 1.0f);
        k1_edgemixer_set_config(config);
        k1_print_edge_status();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "edge_spread") == 0) {
      float value = 0.0f;
      if (vp_parse_float(command_data, &value)) {
        K1EdgeMixerConfig config = k1_edgemixer_config();
        config.spreadDegrees = (uint8_t)constrain(value, 0.0f, 60.0f);
        k1_edgemixer_set_config(config);
        k1_print_edge_status();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "edge_rotation") == 0) {
      K1EdgeMixerRotationSpace space = K1_EDGE_ROTATION_SUM_PRESERVING;
      if (k1_parse_edge_rotation(command_data, &space)) {
        K1EdgeMixerConfig config = k1_edgemixer_config();
        config.rotationSpace = space;
        k1_edgemixer_set_config(config);
        k1_print_edge_status();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "edge_dual") == 0) {
      // Symmetric dual-edge (A lane): one_sided | split | mirror. Scriptable
      // counterpart to the 'y' hotkey — set the dual mode non-interactively for
      // reproducible VP_PERF / capture sweeps.
      K1EdgeMixerDualEdge dual = K1_EDGE_DUAL_ONE_SIDED;
      if (k1_parse_edge_dual(command_data, &dual)) {
        K1EdgeMixerConfig config = k1_edgemixer_config();
        config.dualEdge = dual;
        k1_edgemixer_set_config(config);
        k1_print_edge_status();
        k1_edge_echo_if_coerced(config);
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "edge_uniform") == 0) {
      // Spatial weighting (ref E): uniform | masked. Scriptable counterpart to the
      // 'm' hotkey — set non-interactively for reproducible demo / capture.
      bool uniform = false;
      if (k1_parse_edge_uniform(command_data, &uniform)) {
        K1EdgeMixerConfig config = k1_edgemixer_config();
        config.spatialUniform = uniform;
        k1_edgemixer_set_config(config);
        k1_print_edge_status();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "edge_bench") == 0) {
      // Dev-only worst-case micro-benchmark (OKLab perf gate). Times
      // k1_edgemixer_apply on a synthetic FULLY-LIT 160-px strip so the
      // near-black passthrough never fires — the true per-strip worst case,
      // measured on-device (not extrapolated). spatialUniform=true forces
      // amount=1 on every pixel. Restores the prior config afterwards.
      static CRGB16 bench_buf[NATIVE_RESOLUTION];
      const K1EdgeMixerConfig saved = k1_edgemixer_config();
      const int R = 100;
      const K1EdgeMixerRotationSpace spaces[3] = {
        K1_EDGE_ROTATION_SUM_PRESERVING,
        K1_EDGE_ROTATION_LUMA_PRESERVING,
        K1_EDGE_ROTATION_OKLAB
      };
      const char* names[3] = {"faithful", "luma", "oklab"};
      tx_begin();
      USBSerial.print("EDGE_BENCH: px=");
      USBSerial.print((int)NATIVE_RESOLUTION);
      USBSerial.print(" iters=");
      USBSerial.println(R);
      for (int s = 0; s < 3; ++s) {
        K1EdgeMixerConfig cfg;
        cfg.enabled = true;
        cfg.mode = K1_EDGE_MIXER_COMPLEMENTARY;
        cfg.strength = 1.0f;
        cfg.spreadDegrees = 30;
        cfg.rotationSpace = spaces[s];
        cfg.spatialUniform = true;  // amount = 1 on every pixel (worst case)
        k1_edgemixer_set_config(cfg);
        for (uint16_t i = 0; i < NATIVE_RESOLUTION; ++i) {
          bench_buf[i].r = SQ15x16(0.75f);
          bench_buf[i].g = SQ15x16(0.20f);
          bench_buf[i].b = SQ15x16(0.05f);
        }
        const unsigned long t0 = micros();
        for (int r = 0; r < R; ++r) {
          k1_edgemixer_apply(bench_buf, NATIVE_RESOLUTION, cfg);
        }
        const unsigned long dt = micros() - t0;
        USBSerial.print("EDGE_BENCH ");
        USBSerial.print(names[s]);
        USBSerial.print(": us_per_call=");
        USBSerial.println((double)dt / (double)R, 1);
      }
      k1_edgemixer_set_config(saved);
      tx_end();
    }

    else if (strcmp(command_type, "edge_xform") == 0) {
      // Dev-only colour-transform ORACLE. Transforms ONE input colour through the
      // REAL on-device fixed-point EdgeMixer rotation for a given rotation space +
      // harmony mode (full strength, uniform amount) and prints the output. In/out
      // are 0..65535 (= SQ15x16 * 65535). space: 0=faithful 1=luma 2=oklab.
      // mode: 1=analogous 2=complementary 3=split 4=veil 5=triadic 6=tetradic.
      // The host sweeps inputs + does the CIELAB analysis. Restores prior config.
      int space = 0, modei = 2, ri = 0, gi = 0, bi = 0;
      if (sscanf(command_data, "%d,%d,%d,%d,%d", &space, &modei, &ri, &gi, &bi) == 5) {
        const K1EdgeMixerConfig saved = k1_edgemixer_config();
        K1EdgeMixerRotationSpace rs =
            (space == 2) ? K1_EDGE_ROTATION_OKLAB :
            (space == 1) ? K1_EDGE_ROTATION_LUMA_PRESERVING :
                           K1_EDGE_ROTATION_SUM_PRESERVING;
        K1EdgeMixerConfig cfg;
        cfg.enabled = true;
        cfg.mode = (K1EdgeMixerMode)modei;   // set_config sanitises out-of-range
        cfg.strength = 1.0f;
        cfg.spreadDegrees = 30;
        cfg.rotationSpace = rs;
        cfg.spatialUniform = true;           // amount = 1 on the single pixel
        k1_edgemixer_set_config(cfg);
        static CRGB16 one[1];
        one[0].r = SQ15x16((float)ri / 65535.0f);
        one[0].g = SQ15x16((float)gi / 65535.0f);
        one[0].b = SQ15x16((float)bi / 65535.0f);
        k1_edgemixer_apply(one, 1, cfg);
        auto q16 = [](SQ15x16 v) -> int {
          float f = (float)v.getInternal() / 65536.0f;
          if (f < 0.0f) f = 0.0f;
          if (f > 1.0f) f = 1.0f;
          return (int)(f * 65535.0f + 0.5f);
        };
        tx_begin();
        USBSerial.print("XFORM,");
        USBSerial.print(space);           USBSerial.print(',');
        USBSerial.print(modei);           USBSerial.print(',');
        USBSerial.print(q16(one[0].r));   USBSerial.print(',');
        USBSerial.print(q16(one[0].g));   USBSerial.print(',');
        USBSerial.println(q16(one[0].b));
        tx_end();
        k1_edgemixer_set_config(saved);
      } else {
        bad_command(command_type, command_data);
      }
    }

    else {
      return false;  // not an edge-mixer handler — let parse_command's ladder continue
    }

    return true;
}

// ---------------------------------------------------------------------------
// serial_cmd_dispatch_preset — the "Set CONFIG preset" handler, lifted VERBATIM
// from parse_command()'s ungated ladder (serial_menu.h "Set CONFIG preset"). The
// single "preset" command validates command_data against theme and pairing names, then calls
// set_preset() (presets.h, forward-declared extern above) + save_config_delayed().
// The `if (false) {}` opener keeps the branch a statement-identical
// `else if (strcmp(command_type, "<name>") == 0)`. Returns true iff matched; false
// routes parse_command to its remaining ladder. UNGATED, facade-free.
// Behaviour-preservation across the verbatim lift is proven by the serial_struct
// structural-contract golden (reproduces byte-for-byte after this move).
// ---------------------------------------------------------------------------
bool serial_cmd_dispatch_preset(const char* command_type, char* command_data) {
    if (false) {}

    else if (strcmp(command_type, "preset") == 0) {
      bool good = false;

      if      (strcmp(command_data, "default")      == 0) { good = true; }
      else if (strcmp(command_data, "tinted_bulbs") == 0) { good = true; }
      else if (strcmp(command_data, "incandescent") == 0) { good = true; }
      else if (strcmp(command_data, "white")        == 0) { good = true; }
      else if (strcmp(command_data, "classic")      == 0) { good = true; }
      else if (strcmp(command_data, "harmony_rhythm") == 0) { good = true; }
      else if (strcmp(command_data, "deep_flow")     == 0) { good = true; }
      else if (strcmp(command_data, "beat_theatre")  == 0) { good = true; }
      else if (strcmp(command_data, "club")          == 0) { good = true; }

      else { // Bad preset name
        bad_command(command_type, command_data);
      }

      if (good) {
        set_preset(command_data); // presets.h

        save_config_delayed();
        tx_begin();
        USBSerial.print("ENABLED PRESET: ");
        USBSerial.println(command_data);
        tx_end();
      }
    }

    else {
      return false;  // not the preset handler — let parse_command's ladder continue
    }

    return true;
}

// ---------------------------------------------------------------------------
// serial_cmd_dispatch_secondary — the 14 pure secondary-channel setters, lifted
// VERBATIM from parse_command()'s ladder (serial_menu.h secondary_* block). Each
// writes a SECONDARY_*/ENABLE_SECONDARY_LEDS/secondaryMode inline global (globals.h:
// 796-823) + echoes; NO save_config, NO reboot, NO subsystem calls. The `if (false) {}`
// opener keeps every branch a statement-identical `else if (strcmp(command_type,
// "<name>") == 0)`. Returns true iff matched; false routes parse_command to its
// remaining ladder. UNGATED, facade-free. Behaviour-preservation across the verbatim
// lift is proven by the serial_replay behaviour-lock (golden reproduces byte-for-byte).
// secondary_mode (function-call + #ifdef K1_EFFECT_REGISTRY_V1) and secondary_status
// (read-only) are NOT extracted — they stay inline in parse_command. paletteNames /
// strcpy_P / pgm_read_ptr (the secondary_palette_index echo) + gGradientPaletteCount are
// reachable via globals.h -> Palettes.h (already included by this TU).
// ---------------------------------------------------------------------------
bool serial_cmd_dispatch_secondary(const char* command_type, char* command_data) {
    if (false) {}

    else if (strcmp(command_type, "secondary_auto_color_shift") == 0) {
      // Former '2' hotkey covered the SECONDARY channel via the space target;
      // the typed auto_color_shift= only reaches PRIMARY, so this twin keeps
      // the secondary reachable.
      bool good = false;
      if (strcmp(command_data, "true") == 0) {
        SECONDARY_AUTO_COLOR_SHIFT = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        SECONDARY_AUTO_COLOR_SHIFT = false;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }
      if (good) {
        tx_begin();
        USBSerial.print("SECONDARY_AUTO_COLOR_SHIFT: ");
        USBSerial.println(SECONDARY_AUTO_COLOR_SHIFT ? "true" : "false");
        tx_end();
      }
    }

    else if (strcmp(command_type, "secondary_incandescent_mode") == 0) {
      // Former '4' hotkey covered the SECONDARY channel via the space target.
      bool good = false;
      if (strcmp(command_data, "true") == 0) {
        SECONDARY_INCANDESCENT_MODE = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        SECONDARY_INCANDESCENT_MODE = false;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }
      if (good) {
        tx_begin();
        USBSerial.print("SECONDARY_INCANDESCENT_MODE: ");
        USBSerial.println(SECONDARY_INCANDESCENT_MODE ? "true" : "false");
        tx_end();
      }
    }

    // Secondary LED Controls ----------------------------
    else if (strcmp(command_type, "secondary_enabled") == 0) {
      bool good = false;
      if (strcmp(command_data, "true") == 0) {
        ENABLE_SECONDARY_LEDS = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        ENABLE_SECONDARY_LEDS = false;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        tx_begin();
        USBSerial.print("SECONDARY_ENABLED: ");
        USBSerial.println(ENABLE_SECONDARY_LEDS);
        tx_end();
      }
    }

    else if (strcmp(command_type, "secondary_photons") == 0) {
      // Arduino constrain() passes NaN through, and the render path converts
      // these to SQ15x16; reject non-numeric/non-finite text like the primary setters.
      float value = 0.0f;
      if (!vp_parse_float_clamped(command_data, 0.0f, 1.0f, &value)) {
        bad_command(command_type, command_data);
        return true;
      }
      SECONDARY_PHOTONS = value;

      tx_begin();
      USBSerial.print("SECONDARY_PHOTONS: ");
      USBSerial.println(SECONDARY_PHOTONS, 6);
      tx_end();
    }

    else if (strcmp(command_type, "secondary_chroma") == 0) {
      float value = 0.0f;
      if (!vp_parse_float_clamped(command_data, 0.0f, 1.0f, &value)) {
        bad_command(command_type, command_data);
        return true;
      }
      SECONDARY_CHROMA = value;

      tx_begin();
      USBSerial.print("SECONDARY_CHROMA: ");
      USBSerial.println(SECONDARY_CHROMA, 6);
      tx_end();
    }

    else if (strcmp(command_type, "secondary_mood") == 0) {
      float value = 0.0f;
      if (!vp_parse_float_clamped(command_data, 0.0f, 1.0f, &value)) {
        bad_command(command_type, command_data);
        return true;
      }
      SECONDARY_MOOD = value;

      tx_begin();
      USBSerial.print("SECONDARY_MOOD: ");
      USBSerial.println(SECONDARY_MOOD, 6);
      tx_end();
    }

    else if (strcmp(command_type, "secondary_saturation") == 0) {
      float value = 0.0f;
      if (!vp_parse_float_clamped(command_data, 0.0f, 1.0f, &value)) {
        bad_command(command_type, command_data);
        return true;
      }
      SECONDARY_SATURATION = value;

      tx_begin();
      USBSerial.print("SECONDARY_SATURATION: ");
      USBSerial.println(SECONDARY_SATURATION, 6);
      tx_end();
    }

    // Lower-edge contrast (decision 2, 2026-11-24): the lower edge's own square_iter.
    // RAM until save_show, like every secondary setting.
    else if (strcmp(command_type, "secondary_square_iter") == 0) {
      int32_t value = 0;
      if (!vp_parse_i32(command_data, &value)) {
        bad_command(command_type, command_data);
        return true;
      }
      SECONDARY_SQUARE_ITER = constrain(value, 0, 10);
      tx_begin();
      USBSerial.print("SECONDARY_SQUARE_ITER: ");
      USBSerial.println(SECONDARY_SQUARE_ITER);
      tx_end();
    }

    else if (strcmp(command_type, "secondary_prism_count") == 0) {
      float value = 0.0f;
      if (!vp_parse_float_clamped(command_data, 0.0f, 10.0f, &value)) {
        bad_command(command_type, command_data);
        return true;
      }
      SECONDARY_PRISM_COUNT = value;

      tx_begin();
      USBSerial.print("SECONDARY_PRISM_COUNT: ");
      USBSerial.println(SECONDARY_PRISM_COUNT, 2);
      tx_end();
    }

    // BRINGUP ONLY (USB serial). NOT a product control.
    // Mirror purged from BLE/Deck 2026-08-09 — NEVER reintroduce on BLE/Deck.
    else if (strcmp(command_type, "secondary_mirror_enabled") == 0) {
      bool good = false;
      if (strcmp(command_data, "true") == 0) {
        SECONDARY_MIRROR_ENABLED = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        SECONDARY_MIRROR_ENABLED = false;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        tx_begin();
        USBSerial.print("SECONDARY_MIRROR_ENABLED: ");
        USBSerial.println(SECONDARY_MIRROR_ENABLED);
        tx_end();
      }
    }

    else if (strcmp(command_type, "secondary_reverse_order") == 0) {
      bool good = false;
      if (strcmp(command_data, "true") == 0) {
        SECONDARY_REVERSE_ORDER = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        SECONDARY_REVERSE_ORDER = false;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        tx_begin();
        USBSerial.print("SECONDARY_REVERSE_ORDER: ");
        USBSerial.println(SECONDARY_REVERSE_ORDER);
        tx_end();
      }
    }

    // Add command to toggle secondaryMode (which channel encoders control)
    else if (strcmp(command_type, "secondary_control") == 0) {
      bool good = false;
      if (strcmp(command_data, "true") == 0) {
        secondaryMode = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        secondaryMode = false;
        good = true;
      } else if (strcmp(command_data, "toggle") == 0) {
        secondaryMode = !secondaryMode;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        tx_begin();
        USBSerial.print("SECONDARY_CONTROL: ");
        USBSerial.println(secondaryMode ? "ENABLED (encoders control secondary channel)" : "DISABLED (encoders control primary channel)");
        tx_end();
      }
    }

    else if (strcmp(command_type, "secondary_palette_mode") == 0) {
      bool good = false;
      if (strcmp(command_data, "true") == 0) {
        SECONDARY_PALETTE_MODE_ENABLED = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        SECONDARY_PALETTE_MODE_ENABLED = false;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        tx_begin();
        USBSerial.print("SECONDARY_PALETTE_MODE_ENABLED: ");
        USBSerial.println(SECONDARY_PALETTE_MODE_ENABLED ? "true" : "false");
        tx_end();
      }
    }

    else if (strcmp(command_type, "secondary_palette_index") == 0) {
      int index = atoi(command_data);
      if (index >= 0 && index < gGradientPaletteCount) {
        SECONDARY_PALETTE_INDEX = index;
        // Choosing a palette switches palette mode on, as palette_index does for
        // the primary (23 Nov 2026; before, the choice did nothing while the
        // lower edge's palette mode was off).
        SECONDARY_PALETTE_MODE_ENABLED = true;
        tx_begin();
        USBSerial.print("SECONDARY_PALETTE_INDEX: ");
        USBSerial.print(SECONDARY_PALETTE_INDEX);
        char buffer[32];
        strcpy_P(buffer, (const char *)pgm_read_ptr(&(paletteNames[SECONDARY_PALETTE_INDEX])));
        USBSerial.print(" ("); USBSerial.print(buffer); USBSerial.println(")");
        tx_end();
      } else {
        bad_command(command_type, command_data);
      }
    }

    else if (strcmp(command_type, "secondary_base_coat") == 0) {
      bool good = false;
      if (strcmp(command_data, "true") == 0) {
        SECONDARY_BASE_COAT = true;
        good = true;
      } else if (strcmp(command_data, "false") == 0) {
        SECONDARY_BASE_COAT = false;
        good = true;
      } else {
        bad_command(command_type, command_data);
      }

      if (good) {
        tx_begin();
        USBSerial.print("SECONDARY_BASE_COAT: ");
        USBSerial.println(SECONDARY_BASE_COAT);
        tx_end();
      }
    }

    else {
      return false;  // not a secondary-channel setter — let parse_command's ladder continue
    }

    return true;
}

// ---------------------------------------------------------------------------
// serial_cmd_dispatch_mode — set_mode + secondary_mode, lifted VERBATIM from
// parse_command()'s else-if ladder (gated-families lane, Increment A). The
// `if (false) {}` opener keeps each real branch's original
// `else if (strcmp(command_type, "<name>") == 0)` text (statement-identical to
// serial_menu.h@HEAD). Both are UNGATED; their bodies carry an INTERNAL
// #ifdef K1_EFFECT_REGISTRY_V1 (registry dense-index path vs legacy
// light_mode_next_enabled) that rides verbatim with the lifted body. set_mode's real
// CONFIG.LIGHTSHOW_MODE write is DEFERRED to led_utilities.h's transition FSM (untouched).
// Returns true iff command_type matched (the body ran); false routes parse_command back
// to its remaining ladder + bad_command. Behaviour-preservation proven by the
// structural-contract golden (oracle_serial_struct.py).
// ---------------------------------------------------------------------------
bool serial_cmd_dispatch_mode(const char* command_type, char* command_data) {
    if (false) {}

    // Set Mode Number ----------------------------------------
    else if (strcmp(command_type, "set_mode") == 0) {
      // Stage D (10 Nov 2026): the destination is computed first and posted as
      // one complete request; the render task's fade takes it in one exchange.
      int16_t destination;
#ifdef K1_EFFECT_REGISTRY_V1
      // Input is the gap-free DENSE menu index (0..registry_dense_count()-1),
      // which also reaches the native effects. Map it to the real persisted
      // ordinal here; storage still holds the ordinal (presets unaffected).
      if (k1::effects::framework::registry_is_healthy()) {
        const long dense_max = (long)k1::effects::framework::registry_dense_count() - 1;
        const uint16_t dense = (uint16_t)constrain(atol(command_data), 0, dense_max);
        destination = (uint8_t)k1::effects::framework::registry_dense_to_ordinal(dense);
      } else {
        destination = light_mode_next_enabled(constrain(atol(command_data), 0, NUM_MODES - 1), 1);
      }
#else
      destination = light_mode_next_enabled(constrain(atol(command_data), 0, NUM_MODES - 1), 1);
#endif
      k1_mode_request_post(destination);

      save_config_delayed();
      tx_begin();
      // CONFIG.LIGHTSHOW_MODE is the raw persisted ordinal (storage truth /
      // tooling-stable); the MODE line shows the dense menu index + name.
      USBSerial.print("CONFIG.LIGHTSHOW_MODE: ");
      USBSerial.println(destination);
#ifdef K1_EFFECT_REGISTRY_V1
      serial_print_mode_line("MODE", destination);
#endif
      tx_end();
    }

    else if (strcmp(command_type, "secondary_mode") == 0) {
#ifdef K1_EFFECT_REGISTRY_V1
      // Input is the gap-free DENSE menu index (same numbering as set_mode);
      // map it to the real persisted ordinal. Storage stays the ordinal.
      const long sec_requested = atoi(command_data);
      bool sec_good = false;
      uint8_t sec_target = SECONDARY_LIGHTSHOW_MODE;
      if (k1::effects::framework::registry_is_healthy()) {
        if (sec_requested >= 0 &&
            sec_requested < (long)k1::effects::framework::registry_dense_count()) {
          sec_target = (uint8_t)k1::effects::framework::registry_dense_to_ordinal(
              (uint16_t)sec_requested);
          sec_good = true;
        }
      } else if (sec_requested >= 0 && sec_requested < NUM_MODES) {
        sec_target = light_mode_next_enabled((uint8_t)sec_requested, 1);
        sec_good = true;
      }
      if (sec_good) {
        uint8_t previous_mode = SECONDARY_LIGHTSHOW_MODE;
        SECONDARY_LIGHTSHOW_MODE = sec_target;

        tx_begin();
        serial_print_mode_line("SECONDARY_MODE", SECONDARY_LIGHTSHOW_MODE);
        tx_end();

        if (debug_mode) {
          USBSerial.print("SECONDARY MODE CHANGED: from ");
          USBSerial.print(previous_mode);
          USBSerial.print(" (");
          USBSerial.print(serial_mode_name(previous_mode));
          USBSerial.print(") to ");
          USBSerial.print(SECONDARY_LIGHTSHOW_MODE);
          USBSerial.print(" (");
          USBSerial.print(serial_mode_name(SECONDARY_LIGHTSHOW_MODE));
          USBSerial.println(")");
        }

        ENABLE_SECONDARY_LEDS = true;
      } else {
        bad_command(command_type, command_data);
      }
#else
      uint8_t mode = atoi(command_data);
      if (mode < NUM_MODES) {
        uint8_t previous_mode = SECONDARY_LIGHTSHOW_MODE; // Store previous mode
        SECONDARY_LIGHTSHOW_MODE = light_mode_next_enabled(mode, 1);

        tx_begin();
        USBSerial.print("SECONDARY_MODE: ");
        USBSerial.print(SECONDARY_LIGHTSHOW_MODE);
        USBSerial.print(" (");
        USBSerial.print(serial_mode_name(SECONDARY_LIGHTSHOW_MODE));
        USBSerial.println(")");
        tx_end();

        if (debug_mode) {
          USBSerial.print("SECONDARY MODE CHANGED: from ");
          USBSerial.print(previous_mode);
          USBSerial.print(" (");
          USBSerial.print(serial_mode_name(previous_mode));
          USBSerial.print(") to ");
          USBSerial.print(SECONDARY_LIGHTSHOW_MODE);
          USBSerial.print(" (");
          USBSerial.print(serial_mode_name(SECONDARY_LIGHTSHOW_MODE));
          USBSerial.println(")");
        }

        // Enable secondary LEDs if they aren't already
        ENABLE_SECONDARY_LEDS = true;
      } else {
        bad_command(command_type, command_data);
      }
#endif
    }

    else {
      return false;  // not set_mode / secondary_mode — let parse_command's ladder continue
    }

    return true;
}

#ifdef K1_EFFECT_FRAMEWORK_V1
// ---------------------------------------------------------------------------
// serial_cmd_dispatch_beat_director — the beat_director toggle, lifted VERBATIM from
// parse_command()'s #ifdef K1_EFFECT_FRAMEWORK_V1 block (serial_menu.h ~3076-3095). The
// `if (false) {}` opener keeps the real branch's original
// `else if (strcmp(command_type, "<name>") == 0)` text (statement-identical to
// serial_menu.h@HEAD). GATE-MATCHED: the decl (handlers.h), this def, and the call-site
// (serial_menu.h) are ALL behind #ifdef K1_EFFECT_FRAMEWORK_V1 — production-OFF, never
// folded under a different/combined gate (the tempo_stream straddle scar). Calls the
// framework-env subsystem bad_director_set_enabled() + the framework-gated free fn
// serial_print_beat_director_status(). Behaviour-preservation proven by oracle_serial_struct.
// ---------------------------------------------------------------------------
bool serial_cmd_dispatch_beat_director(const char* command_type, char* command_data) {
    if (false) {}

    else if (strcmp(command_type, "beat_director") == 0) {
      if (strcmp(command_data, "status") == 0) {
        tx_begin();
        serial_print_beat_director_status();
        tx_end();
      } else {
        bool value = false;
        if (vp_parse_bool(command_data, &value)) {
          bad_director_set_enabled(value);
          tx_begin();
          serial_print_beat_director_status();
          tx_end();
        } else {
          bad_command(command_type, command_data);
        }
      }
    }

    else {
      return false;  // not beat_director — let parse_command's ladder continue
    }

    return true;
}
#endif  // K1_EFFECT_FRAMEWORK_V1

#ifdef ENABLE_GDFT_HARNESS
// ---------------------------------------------------------------------------
// serial_cmd_dispatch_gdft_harness — the 3 GDFT synthetic-probe commands, lifted VERBATIM
// from parse_command()'s #ifdef ENABLE_GDFT_HARNESS block (serial_menu.h ~2630-2689). The
// `if (false) {}` opener keeps each real branch's original
// `else if (strcmp(command_type, "<name>") == 0)` text (statement-identical to
// serial_menu.h@HEAD). GATE-MATCHED: the decl (handlers.h), this def, the guarded
// #include "gdft_harness.h" (top of file), and the call-site (serial_menu.h) are ALL behind
// #ifdef ENABLE_GDFT_HARNESS — production-OFF, never folded under a different/combined gate
// (the tempo_stream straddle scar). Read-only diagnostic: each command calls its inline backing
// fn (gdft_run_single/sweep/agc_probe), which snapshot/halt/restore GDFT state and run
// process_GDFT() UNMODIFIED. Returns true iff a branch matched; false routes parse_command back
// to its remaining ladder + bad_command. Behaviour-preservation proven by oracle_serial_struct.py;
// the GDFTP/GDFTP5/GDFTAGC output schema by tests/test_gdft_harness_schema_static.py.
// ---------------------------------------------------------------------------
bool serial_cmd_dispatch_gdft_harness(const char* command_type, char* command_data) {
    if (false) {}

    // gdft_probe=<freq_hz> — inject a pure synthetic sine into the GDFT
    // integration buffer and emit one GDFTP line with the argmax bin / chroma
    // bin / peak magnitude. Deterministic; no mic, no audio, no calibration.
    // process_GDFT() is run UNMODIFIED. State is halted/snapshotted/restored
    // (see gdft_harness.h). Item 22.
    else if (strcmp(command_type, "gdft_probe") == 0) {
      if (command_data && command_data[0] != '\0') {
        float f = strtof(command_data, nullptr);
        if (isfinite(f) && f > 0.0f) {
          gdft_run_single(f);
        } else {
          bad_command(command_type, command_data);
        }
      } else {
        bad_command(command_type, command_data);
      }
    }
    // gdft_sweep=<f0>,<f1>,<steps> — run gdft_probe across a frequency range,
    // one GDFTP line per step, wrapped in GDFTP,event=start/end. A rising sweep
    // must move the argmax bin monotonically upward (the correctness invariant
    // gdft_check.py asserts). Item 22.
    else if (strcmp(command_type, "gdft_sweep") == 0) {
      if (command_data && command_data[0] != '\0') {
        char buf[64];
        strncpy(buf, command_data, sizeof(buf) - 1);
        buf[sizeof(buf) - 1] = '\0';
        char* tok_f0 = strtok(buf, ",");
        char* tok_f1 = strtok(nullptr, ",");
        char* tok_st = strtok(nullptr, ",");
        if (tok_f0 && tok_f1 && tok_st) {
          float f0 = strtof(tok_f0, nullptr);
          float f1 = strtof(tok_f1, nullptr);
          int   st = atoi(tok_st);
          if (isfinite(f0) && isfinite(f1) && f0 > 0.0f && f1 > 0.0f && st >= 1) {
            gdft_run_sweep(f0, f1, st);
          } else {
            bad_command(command_type, command_data);
          }
        } else {
          bad_command(command_type, command_data);
        }
      } else {
        bad_command(command_type, command_data);
      }
    }
    // gdft_agc_probe[=<amp_scale>] — inject a 3-tone synthetic at known relative
    // amplitudes (strong/mid/weak), converge the broadband AGC to steady state,
    // and emit one GDFTAGC line comparing pre-AGC vs post-AGC inter-note level
    // ratios. Quantifies AGC contrast compression (the milky-colour mechanism).
    // Optional arg = amplitude scale (default 1.0). Item 22.
    else if (strcmp(command_type, "gdft_agc_probe") == 0) {
      float amp = 1.0f;
      if (command_data && command_data[0] != '\0') {
        float v = strtof(command_data, nullptr);
        if (isfinite(v) && v > 0.0f) amp = v;
      }
      gdft_run_agc_probe(amp);
    }

    else {
      return false;  // not a gdft_* probe — let parse_command's ladder continue
    }

    return true;
}
#endif  // ENABLE_GDFT_HARNESS

#ifdef K1_VIVID_PRECOMP_V1
// ---------------------------------------------------------------------------
// serial_cmd_dispatch_vivid — the 4 vivid pre-comp handlers, lifted VERBATIM
// from parse_command()'s #ifdef K1_VIVID_PRECOMP_V1 block (serial_menu.h
// lines 2521-2574). The `if (false) {}` opener keeps every real branch as a
// statement-identical `else if (strcmp(command_type, "<name>") == 0)`. Each
// writes VP_VIVID_* inline globals — no save_config, no reboot.
// Returns true iff a branch matched; false routes parse_command to its remaining
// ladder + bad_command. Gated by the Fα serial_replay golden — it must reproduce
// byte-for-byte after this move (tests/test_golden_master.py + harness_selftest.py).
//
// Vivid helpers called here are external-linkage free functions defined in
// serial_menu.h (within #ifdef K1_VIVID_PRECOMP_V1):
//   serial_ensure_vivid_defaults()           serial_menu.h:420
//   serial_set_vivid_level(float)            serial_menu.h:427
//   serial_update_vivid_enabled_from_levels() serial_menu.h:416
//   serial_print_vivid_precomp_status()      serial_menu.h:434
// Forward-declared below (same pattern as serial_print_palette_line and
// vp_set_flag/float_command above). vp_parse_bool / vp_parse_float are already
// available via serial_parse_helpers.h (included at top of this TU).
// constrain is an Arduino macro pulled in transitively through globals.h.
// ---------------------------------------------------------------------------
void serial_ensure_vivid_defaults();
void serial_set_vivid_level(float value);
void serial_update_vivid_enabled_from_levels();
void serial_print_vivid_precomp_status();

bool serial_cmd_dispatch_vivid(const char* command_type, char* command_data) {
    if (false) {}

	    else if (strcmp(command_type, "vivid") == 0) {
	      bool value = false;
	      if (vp_parse_bool(command_data, &value)) {
	        VP_VIVID_PRECOMP = value;
	        if (VP_VIVID_PRECOMP) {
	          serial_ensure_vivid_defaults();
	        }
	        tx_begin();
	        serial_print_vivid_precomp_status();
	        tx_end();
	      } else {
	        bad_command(command_type, command_data);
	      }
	    }

	    else if (strcmp(command_type, "vivid_level") == 0) {
	      float value = 0.0f;
	      if (vp_parse_float(command_data, &value)) {
	        serial_set_vivid_level(value);
	        tx_begin();
	        serial_print_vivid_precomp_status();
	        tx_end();
	      } else {
	        bad_command(command_type, command_data);
	      }
	    }

	    else if (strcmp(command_type, "vivid_chroma") == 0) {
	      float value = 0.0f;
	      if (vp_parse_float(command_data, &value)) {
	        VP_VIVID_CHROMA_LEVEL = constrain(value, 0.0f, 1.0f);
	        serial_update_vivid_enabled_from_levels();
	        tx_begin();
	        serial_print_vivid_precomp_status();
	        tx_end();
	      } else {
	        bad_command(command_type, command_data);
	      }
	    }

	    else if (strcmp(command_type, "vivid_black") == 0) {
	      float value = 0.0f;
	      if (vp_parse_float(command_data, &value)) {
	        VP_VIVID_BLACK_LEVEL = constrain(value, 0.0f, 1.0f);
	        serial_update_vivid_enabled_from_levels();
	        tx_begin();
	        serial_print_vivid_precomp_status();
	        tx_end();
	      } else {
	        bad_command(command_type, command_data);
	      }
	    }

    else {
      return false;  // not a vivid handler — let parse_command's ladder continue
    }

    return true;
}
#endif // K1_VIVID_PRECOMP_V1
