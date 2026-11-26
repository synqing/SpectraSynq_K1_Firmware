

// FIRMWARE_VERSION lives in constants.h (40103). Try "V" on the Serial port for this!


// Lightshow modes by name -----------------------------------------------------------
// PIO-SPIKE2 (2026-05-25): the `enum lightshow_modes { ... NUM_MODES }` definition
// moved to constants.h (included above at line 92, before globals.h). It was inline
// here only because the single-TU include order made it visible to the headers that
// reference LIGHT_MODE_*/NUM_MODES. Header-visibility is required to relocate CONFIG's
// aggregate initialiser (which uses LIGHT_MODE_GDFT) into globals_config.cpp.

// External dependencies -------------------------------------------------------------
#include <esp_random.h>   // RNG Functions
#include <FastLED.h>      // Handles LED color data and display
#include <FS.h>           // Filesystem functions (bridge_fs.h below)
#include <LittleFS.h>     // LittleFS implementation
#include <Ticker.h>       // Scheduled tasks library
#include <USB.h>          // USB Connection handling
#include <FirmwareMSC.h>  // Allows firmware updates via USB MSC
#include <FixedPoints.h>
#include <FixedPointsCommon.h>
#include <Wire.h>
#include "esp_task_wdt.h"  // N2: raw Task-WDT API (esp_task_wdt_reconfigure/_add/_reset/_status) + esp_task_wdt_config_t
#include "m5rotate8.h"

#ifndef K1_TASK_WDT_TIMEOUT_MS
#define K1_TASK_WDT_TIMEOUT_MS 5000  // N2: task-watchdog timeout (>> worst-case legit block: render flash window <1s, DMA 7.5ms)
#endif

// Include K1 firmware files, sorted high to low, by boringness ;) -------
#include "user_config.h"      // Nothing for now
#include "constants.h"        // Global constants
#include "globals.h"          // Global variables
#include "k1_trace.h"         // Developer-only MabuTrace wrapper (no-op outside trace_dev)
#include "presets.h"          // Configuration presets by name
#include "bridge_fs.h"        // Filesystem access (save/load configuration)
#include "utilities.h"        // Misc. math and other functions
#include "i2s_audio.h"        // I2S Microphone audio capture
#ifdef K1_SCHEDULING_TRACE_V1
#include "k1_scheduling_trace_telemetry.h"  // Gate-1 bounded RMT completion trace
#endif
#include "led_utilities.h"    // LED color/transform utility functions
#include "noise_cal.h"        // Background noise removal
#include "buttons.h"          // Watch the status of buttons
#include "knobs.h"            // Watch the status of knobs...
#include "serial_menu.h"      // Watch the Serial port... *sigh*
#include "system.h"           // Watch how fast I can check if settings were updated... yada yada..
#include "GDFT.h"             // Conversion to (and post-processing of) frequency data! (hey, something cool!)
#include "k1_audio_snapshot.h" // Smart Visual Engine AP snapshot (post-VU/GDFT/novelty)
#include "k1_authored_source.h" // PRSM authored ingress (one snapshot writer)
#include "k1_onset_beat.h"    // Smart Visual Engine AP onset/beat event lane
#ifdef K1_AUDIO_FRAME_V1
#include "k1_audio_frame.h"
#include "k1_vp_audio_access.h"
#endif
#ifdef K1_COMMAND_CHANNELS_V1
#include "k1_command_channels.h"
#endif
#include "k1_startup_ratchet.h"
#include "k1_persistence_request.h"
#include "k1_musical_saliency.h"  // Smart Visual Engine AP saliency state and events
#include "k1_tempo.h"         // Smart Visual Engine AP tempo / beat-phase tracker (Core-0)
#include "k1_smart_director.h" // Smart Visual Engine Assist mode intent + render modulation
#include "k1_edgemixer.h" // Smart Visual Engine secondary colour differentiation
#include "k1_visual_hooks.h"  // Smart Visual Engine event-gated visual hooks
#include "k1_effect_queue.h"  // Effects queuing + preset slots (frame-boundary commit engine)
#ifdef K1_WIRELESS_ENABLED
#include "k1_wireless.h"   // K1 AP-only WebSocket command ingress
#endif
#ifdef K1_BLE_REMOTED
#include "ble_remoted_central.h"  // Remoted dial BLE-MIDI central (gated; interference A/B)
#endif
#ifdef SB_K1_SYNC_PROBE
#include "network/k1_sync_link.h"  // Dual-K1 sync transport probe (Phase 0, gated; non-shippable)
#endif
#if ENABLE_VPAB_PROBE
#include "vpab_capture.h"     // Harness-only final-byte evidence context
#endif
#ifdef K1_PIN_EVIDENCE_V1
#include "k1_pin_evidence.h"  // Harness-only loud-pinning AP/VP/final-byte evidence
#endif
#ifdef ENABLE_GDFT_HARNESS
#include "gdft_harness.h"     // Item 22 — synthetic sine/sweep Goertzel probe (harness env only; needs process_GDFT from GDFT.h)
#endif
#ifdef ENABLE_MOTION_PROBE
#include "motion_probe.h"     // Apparent-motion perceptual test harness (motion-probe env only; needs show_leds from led_utilities.h)
#endif
#ifdef ENABLE_VP_MOTION_LAB
#include "vp_motion_lab.h"    // NON-SHIPPABLE VP Motion Lab built-in preview harness
#endif
#include "lightshow_modes.h"  // --- FINALLY, the FUN STUFF!
#ifdef K1_EFFECT_FRAMEWORK_V1
#include "LegacyEffectAdapter.h"  // P3: route render path through IEffect dispatch (flag-gated)
#include "TransitionOverlay.h"    // P4: centre-origin TransitionEngine on the xfade seam (flag-gated)
#include "beat_aware_director.h"  // P6: K1-native beat-aware director (flag-gated, opt-in)
#ifdef K1_EFFECT_REGISTRY_V1
#include "EffectRegistry.h"       // R2-core: route dispatch through the single-source-of-truth registry
#endif
#endif
#include "encoders.h"         // M5Stack Rotate8 encoder handling

#ifdef K1_BOOTLOOP_GUARD_V1
#include "k1_bootloop_guard.h"  // N2b: boot-loop crash-streak guard (pure core host-proven)
// The crash counter lives in RTC_NOINIT memory: it survives a crash/panic/WDT/brownout
// reset and is re-seeded on a clean power-on. Defined here in exactly ONE translation
// unit — never in the header, which would multiply the global across TUs.
RTC_NOINIT_ATTR K1BootloopState k1_bootloop_rtc;
#endif

// Define benchmark state variables (declared extern in serial_menu.h)
bool benchmark_running = false;
uint32_t benchmark_start_time = 0;
uint32_t system_fps_sum = 0;
uint32_t led_fps_sum = 0;
uint32_t benchmark_sample_count = 0;

// Add at the top of the file, near other global variables
uint32_t last_frame_us = 0;
M5ROTATE8 rotate8; // Global M5Rotate8 object - Defined here, declared extern in encoders.h

#ifndef K1_LED_TASK_CORE
#define K1_LED_TASK_CORE 1
#endif

#ifndef K1_ACQUISITION_ONLY_PROBE
#define K1_ACQUISITION_ONLY_PROBE 0
#endif

// Non-shippable one-variable perturbation flag. The scalar APCAD control still
// times the complete AP loop, GDFT, novelty and publication freshness. Only the
// intermediate attribution endpoints compile when this flag is explicitly on.
#if K1_AP_STAGE_ATTRIBUTION_DETAIL && !(ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG)
#error "K1_AP_STAGE_ATTRIBUTION_DETAIL requires the non-shippable APCAD probe surface"
#endif

#define K1_AP_STAGE_FULL 0
#define K1_AP_STAGE_ACQUISITION 1
#define K1_AP_STAGE_GDFT 2
#define K1_AP_STAGE_NOVELTY 3
#define K1_AP_STAGE_SNAPSHOT 4
#define K1_AP_STAGE_ONSET 5
#define K1_AP_STAGE_SALIENCY 6
#define K1_AP_STAGE_TEMPO 7

#ifndef K1_AP_STAGE_PROBE_STOP_STAGE
#define K1_AP_STAGE_PROBE_STOP_STAGE K1_AP_STAGE_FULL
#endif

#if defined(K1_HARDWARE) && defined(ARDUINO_RUNNING_CORE) && (ARDUINO_RUNNING_CORE == K1_LED_TASK_CORE) && !defined(K1_ALLOW_AP_VP_SAME_CORE_FOR_PROBE)
#error "K1 timing invariant violation: AP loop and VP/render task must not share a core"
#endif

#if K1_ACQUISITION_ONLY_PROBE && !(ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG)
#error "K1_ACQUISITION_ONLY_PROBE requires ENABLE_TEMPO_STREAM and ENABLE_AP_FRONTEND_DEBUG"
#endif

#if K1_AP_STAGE_PROBE_STOP_STAGE && !(ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG)
#error "K1_AP_STAGE_PROBE_STOP_STAGE requires ENABLE_TEMPO_STREAM and ENABLE_AP_FRONTEND_DEBUG"
#endif

#if K1_ACQUISITION_ONLY_PROBE && K1_AP_STAGE_PROBE_STOP_STAGE
#error "K1_ACQUISITION_ONLY_PROBE and K1_AP_STAGE_PROBE_STOP_STAGE are mutually exclusive"
#endif

#if K1_AP_STAGE_PROBE_STOP_STAGE > K1_AP_STAGE_TEMPO
#error "Unsupported K1_AP_STAGE_PROBE_STOP_STAGE"
#endif

#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
static volatile int8_t k1_ap_cadence_vp_core_id = -1;
#endif

// Encoder state globals (must be defined exactly once)
bool g_rotate8_available = false;
uint32_t g_next_recovery_attempt = 0;
uint32_t encoder3_button_hold_start = 0;
bool encoder3_in_contrast_mode = false;

struct RenderChannelState {
  CRGB16* history;
  CRGB16* output;
  bool seed_history_before_render;
  CRGB16* waveform_fast_last_color;
  float* waveform_fast_peak_scaled_last;
  float* waveform_fast_shift_accum;
  uint32_t* waveform_fast_last_frame_ms;
  CRGB16* waveform_last_color;
  float* waveform_peak_scaled_last;
  float* waveform_shift_accum;
  uint32_t* waveform_last_frame_ms;
  CRGB16* waveform_hybrid_last_color;
  float* waveform_hybrid_peak_scaled_last;
  float* waveform_hybrid_shift_accum;
  uint32_t* waveform_hybrid_last_frame_ms;
  SQ15x16* vu_level_smooth;
  SQ15x16* vu_max_level;
  ChannelEffectState* effect;
};

struct RenderRuntimeSnapshot {
  // RenderParams core: the secondary render pass no longer mutates global
  // CONFIG, so CONFIG is no longer captured/restored here (the 9 SECONDARY_*
  // overrides now flow through the RenderParams stack). The remaining fields
  // are still-global render state that the secondary pass touches.
  SQ15x16 hue_position;
  SQ15x16 chroma_val;
  bool chromatic_mode;
  SQ15x16 hue_shifting_mix;
  SQ15x16 base_coat_width;
  SQ15x16 base_coat_width_target;
  bool vp_render_secondary_channel;
};

RenderChannelState make_primary_channel() {
  RenderChannelState channel;
  channel.history = leds_16_prev;
  channel.output = leds_16;
  channel.seed_history_before_render = false;
  channel.waveform_fast_last_color = &waveform_fast_last_color_primary;
  channel.waveform_fast_peak_scaled_last = &waveform_fast_peak_scaled_last_primary;
  channel.waveform_fast_shift_accum = &waveform_fast_shift_accum_primary;
  channel.waveform_fast_last_frame_ms = &waveform_fast_last_frame_ms_primary;
  channel.waveform_last_color = &waveform_last_color_primary;
  channel.waveform_peak_scaled_last = &waveform_peak_scaled_last_primary;
  channel.waveform_shift_accum = &waveform_shift_accum_primary;
  channel.waveform_last_frame_ms = &waveform_last_frame_ms_primary;
  channel.waveform_hybrid_last_color = &waveform_hybrid_last_color_primary;
  channel.waveform_hybrid_peak_scaled_last = &waveform_hybrid_peak_scaled_last_primary;
  channel.waveform_hybrid_shift_accum = &waveform_hybrid_shift_accum_primary;
  channel.waveform_hybrid_last_frame_ms = &waveform_hybrid_last_frame_ms_primary;
  channel.vu_level_smooth = &vu_level_smooth_primary;
  channel.vu_max_level = &vu_max_level_primary;
  channel.effect = &effect_state_primary;
  return channel;
}

RenderChannelState make_secondary_channel() {
  RenderChannelState channel;
  channel.history = leds_16_prev_secondary;
  channel.output = leds_16_secondary;
  channel.seed_history_before_render = true;
  channel.waveform_fast_last_color = &waveform_fast_last_color_secondary;
  channel.waveform_fast_peak_scaled_last = &waveform_fast_peak_scaled_last_secondary;
  channel.waveform_fast_shift_accum = &waveform_fast_shift_accum_secondary;
  channel.waveform_fast_last_frame_ms = &waveform_fast_last_frame_ms_secondary;
  channel.waveform_last_color = &waveform_last_color_secondary;
  channel.waveform_peak_scaled_last = &waveform_peak_scaled_last_secondary;
  channel.waveform_shift_accum = &waveform_shift_accum_secondary;
  channel.waveform_last_frame_ms = &waveform_last_frame_ms_secondary;
  channel.waveform_hybrid_last_color = &waveform_hybrid_last_color_secondary;
  channel.waveform_hybrid_peak_scaled_last = &waveform_hybrid_peak_scaled_last_secondary;
  channel.waveform_hybrid_shift_accum = &waveform_hybrid_shift_accum_secondary;
  channel.waveform_hybrid_last_frame_ms = &waveform_hybrid_last_frame_ms_secondary;
  channel.vu_level_smooth = &vu_level_smooth_secondary;
  channel.vu_max_level = &vu_max_level_secondary;
  channel.effect = &effect_state_secondary;
  return channel;
}

RenderRuntimeSnapshot capture_render_runtime() {
  RenderRuntimeSnapshot snapshot;
  snapshot.hue_position = hue_position;
  snapshot.chroma_val = chroma_val;
  snapshot.chromatic_mode = chromatic_mode;
  snapshot.hue_shifting_mix = hue_shifting_mix;
  snapshot.base_coat_width = base_coat_width;
  snapshot.base_coat_width_target = base_coat_width_target;
  snapshot.vp_render_secondary_channel = vp_render_secondary_channel;
  return snapshot;
}

void restore_render_runtime(const RenderRuntimeSnapshot& snapshot) {
  hue_position = snapshot.hue_position;
  chroma_val = snapshot.chroma_val;
  chromatic_mode = snapshot.chromatic_mode;
  hue_shifting_mix = snapshot.hue_shifting_mix;
  base_coat_width = snapshot.base_coat_width;
  base_coat_width_target = snapshot.base_coat_width_target;
  vp_render_secondary_channel = snapshot.vp_render_secondary_channel;
}

// apply_secondary_render_config() removed (RenderParams core): the secondary
// render pass no longer mutates global CONFIG. The 9 SECONDARY_* overrides now
// flow through build_secondary_render_params() / the RenderParams stack.

// Mode-keyed legacy lightshow dispatch. This is the ORIGINAL if/else body,
// extracted verbatim from render_lightshow_for_channel() so both the legacy
// caller and the K1_EFFECT_FRAMEWORK_V1 LegacyEffectAdapter execute the same
// code path. `history_seeded` reports whether the seed-before-render prologue
// already copied this channel's history into leds_16 (waveform-family modes
// re-seed lazily if it has not). Behaviour is identical to the prior inline
// chain; nothing about the per-mode orchestration changed.
#ifdef K1_FE_BLOOM_PITCH_PULSE
bool render_fe_bloom_motion(ChannelEffectState& edge, CRGB16* history, bool response);
#endif
#ifdef K1_BLOOM_HYBRID_V1
bool render_fe_bloom_hybrid(ChannelEffectState& edge, CRGB16* history);
#endif
void dispatch_legacy_lightshow(uint8_t mode, RenderChannelState& channel, bool history_seeded) {
  #ifdef K1_FE_BLOOM_PITCH_PULSE
#ifdef K1_BLOOM_HYBRID_V1
  if (mode == LIGHT_MODE_BLOOM_HYBRID) {
    // Bloom with the Hybrid motion; outside the motion's conditions it is Bloom's own fallback.
    if (render_fe_bloom_hybrid(*channel.effect, channel.history)) return;
    channel.effect->bloom_motion.active = false;
    light_mode_bloom(channel.history);
    return;
  }
#endif
  if (mode == LIGHT_MODE_BLOOM || mode == LIGHT_MODE_BLOOM_RESPONSE) {
    const bool response = mode == LIGHT_MODE_BLOOM_RESPONSE;
    if (render_fe_bloom_motion(*channel.effect, channel.history, response)) return;
    if (response) {
      channel.effect->bloom_motion.active = false;
      light_mode_bloom(channel.history, SQ15x16(1.0), true);
      return;
    }
  }
  channel.effect->bloom_motion.active = false;
#endif
  if (mode == LIGHT_MODE_GDFT) {
    light_mode_gdft();
  } else if (mode == LIGHT_MODE_GDFT_CHROMAGRAM) {
    light_mode_chromagram_gradient();
  } else if (mode == LIGHT_MODE_GDFT_CHROMAGRAM_DOTS) {
    light_mode_chromagram_dots();
  } else if (mode == LIGHT_MODE_BLOOM) {
    light_mode_bloom(channel.history);
  } else if (mode == LIGHT_MODE_BLOOM_FAST) {
    light_mode_bloom_fast(channel.history);
  } else if (mode == LIGHT_MODE_VU_DOT) {
    light_mode_vu_dot(*channel.effect);
  } else if (mode == LIGHT_MODE_KALEIDOSCOPE) {
    light_mode_kaleidoscope(*channel.effect);
  } else if (mode == LIGHT_MODE_QUANTUM_COLLAPSE) {
    light_mode_quantum_collapse();
  } else if (mode == LIGHT_MODE_WAVEFORM_FAST) {
    if (!history_seeded) {
      {
        K1_TRACE_SCOPE("vp_channel_seed_history");
        memcpy(leds_16, channel.history, sizeof(CRGB16) * NATIVE_RESOLUTION);
      }
    }
    {
      K1_TRACE_SCOPE("vp_waveform_fast_body");
      light_mode_waveform_fast(channel.history, *channel.waveform_fast_last_color, *channel.waveform_fast_peak_scaled_last,
                               *channel.waveform_fast_shift_accum, *channel.waveform_fast_last_frame_ms);
    }
    {
      K1_TRACE_SCOPE("vp_waveform_fast_history_store");
      memcpy(channel.history, leds_16, sizeof(CRGB16) * NATIVE_RESOLUTION);
    }
  } else if (mode == LIGHT_MODE_WAVEFORM) {
    if (!history_seeded) {
      memcpy(leds_16, channel.history, sizeof(CRGB16) * NATIVE_RESOLUTION);
    }
    light_mode_waveform(channel.history, *channel.waveform_last_color, *channel.waveform_peak_scaled_last,
                        *channel.waveform_shift_accum, *channel.waveform_last_frame_ms);
    memcpy(channel.history, leds_16, sizeof(CRGB16) * NATIVE_RESOLUTION);
  } else if (mode == LIGHT_MODE_WAVEFORM_HYBRID) {
    if (!history_seeded) {
      memcpy(leds_16, channel.history, sizeof(CRGB16) * NATIVE_RESOLUTION);
    }
    light_mode_waveform_hybrid(channel.history, *channel.waveform_hybrid_last_color, *channel.waveform_hybrid_peak_scaled_last,
                               *channel.waveform_hybrid_shift_accum, *channel.waveform_hybrid_last_frame_ms);
    memcpy(channel.history, leds_16, sizeof(CRGB16) * NATIVE_RESOLUTION);
  } else if (mode == LIGHT_MODE_VU) {
    light_mode_vu(*channel.vu_level_smooth, *channel.vu_max_level);
  } else if (mode == LIGHT_MODE_AURORA) {
    light_mode_aurora(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_COMET) {
    if (!history_seeded) {
      memcpy(leds_16, channel.history, sizeof(CRGB16) * NATIVE_RESOLUTION);
    }
    light_mode_comet(*channel.effect);
    memcpy(channel.history, leds_16, sizeof(CRGB16) * NATIVE_RESOLUTION);
  } else if (mode == LIGHT_MODE_SPECTRUM_RIVER) {
    light_mode_spectrum_river(channel.history);
  } else if (mode == LIGHT_MODE_SPECTRUM_RIVER_V2) {
    light_mode_spectrum_river_v2(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_EMBER) {
    light_mode_ember(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_EMBER_V2) {
    light_mode_ember_v2(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_WAVEFORM_TEMPO) {
    // WAVEFORM-family scroll transport: seed leds_16 from this channel's history,
    // render the tempo-locked scroll, then store the result back (mirrors Comet).
    if (!history_seeded) {
      memcpy(leds_16, channel.history, sizeof(CRGB16) * NATIVE_RESOLUTION);
    }
    light_mode_waveform_tempo(*channel.effect);
    memcpy(channel.history, leds_16, sizeof(CRGB16) * NATIVE_RESOLUTION);
  } else if (mode == LIGHT_MODE_TEMPO_RIVER) {
    // Transport (Spectrum-River lineage): manages its own leds_16/history internally.
    light_mode_tempo_river(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_TEMPO_COMET) {
    // Particle (Comet lineage): trail lives in leds_16 — seed from history, render, store back.
    if (!history_seeded) {
      memcpy(leds_16, channel.history, sizeof(CRGB16) * NATIVE_RESOLUTION);
    }
    light_mode_tempo_comet(*channel.effect);
    memcpy(channel.history, leds_16, sizeof(CRGB16) * NATIVE_RESOLUTION);
  } else if (mode == LIGHT_MODE_DENSE_FORGE) {
    light_mode_dense_forge(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_SNAPWAVE) {
    light_mode_snapwave(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_PULSE_PRISM) {
    light_mode_pulse_prism(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_DENSE_FORGE_CHORD) {
    light_mode_dense_forge_chord(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_CHROMA_CONSTELLATION) {
    light_mode_chroma_constellation(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_PERCUSSION_BURST) {
    light_mode_percussion_burst(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_TEMPO_COMET_ANTICIPATE) {
    // Particle (Comet lineage): trail lives in leds_16 — seed from history, render, store back.
    if (!history_seeded) {
      memcpy(leds_16, channel.history, sizeof(CRGB16) * NATIVE_RESOLUTION);
    }
    light_mode_tempo_comet_anticipate(*channel.effect);
    memcpy(channel.history, leds_16, sizeof(CRGB16) * NATIVE_RESOLUTION);
  } else if (mode == LIGHT_MODE_RIVER_SURGE) {
    light_mode_river_surge(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_TEMPO_RIVER_WALK) {
    light_mode_tempo_river_walk(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_BEAT_PULSE) {
    // Tombstone ID reserve 30 — unselectable; no render body on this branch.
  } else if (mode == LIGHT_MODE_BLOOM_BT) {
    // Tombstone ID reserve 31 — unselectable; no render body on this branch.
  } else if (mode == LIGHT_MODE_WAVEFORM_HYBRID_K1) {
    // Waveform Hybrid K1: bouncing dot + trail, self-managed history.
    light_mode_waveform_hybrid_k1(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_WFHYB_K1_FLUX) {
    // Mode-32 comparison pack (33–37): same self-managed-history contract as 32.
    light_mode_wfhyb_k1_flux(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_WFHYB_K1_NOTE) {
    light_mode_wfhyb_k1_note(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_WFHYB_K1_WIDE) {
    light_mode_wfhyb_k1_wide(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_WFHYB_K1_SUM) {
    light_mode_wfhyb_k1_sum(channel.history, *channel.effect);
  } else if (mode == LIGHT_MODE_WFHYB_K1_STEP) {
    light_mode_wfhyb_k1_step(channel.history, *channel.effect);
  }
#ifdef K1_SB320_BLOOM_V1
  // Sensory Bridge 3.2.0 Bloom: owns its 8-bit canvas, prism and mirror.
  // The flag tells the output stage to apply warm filter 0.80 on this edge.
  k1_sb320_active[vp_render_secondary_channel ? 1 : 0] = (mode == LIGHT_MODE_SB320_BLOOM);
  if (mode == LIGHT_MODE_SB320_BLOOM) {
    light_mode_sb320_bloom();
  }
#endif
}

// Seed-prologue + dispatch. Unchanged contract: callers pass the resolved mode
// and the per-channel state; the secondary channel seeds its history into
// leds_16 up front (seed_history_before_render). The body delegates to
// dispatch_legacy_lightshow() so the K1 effect-framework adapter can reuse the
// identical code path (see effects/framework/LegacyEffectAdapter).
void render_lightshow_for_channel(uint8_t mode, RenderChannelState& channel) {
#if FEATURE_MABUTRACE && FEATURE_TRACE_RENDER
  k1_trace_saturated_pixels = 0;
#endif
  K1_TRACE_COUNTER(channel.seed_history_before_render
                       ? "vp_secondary_mode" : "vp_primary_mode", mode);
  // Static labels survive the buffered export; release builds compile this out.
  K1_TRACE_SCOPE(channel.seed_history_before_render
                     ? "vp_secondary_effect_body" : "vp_primary_effect_body");
  bool history_seeded = false;
  if (channel.seed_history_before_render) {
    {
      K1_TRACE_SCOPE("vp_channel_seed_history");
      memcpy(leds_16, channel.history, sizeof(CRGB16) * NATIVE_RESOLUTION);
    }
    history_seeded = true;
  }
  dispatch_legacy_lightshow(mode, channel, history_seeded);
#if FEATURE_MABUTRACE && FEATURE_TRACE_RENDER
  K1_TRACE_COUNTER(channel.seed_history_before_render
                       ? "vp_secondary_saturated_pixels" : "vp_primary_saturated_pixels",
                   k1_trace_saturated_pixels);
#endif
}

#ifdef K1_EFFECT_FRAMEWORK_V1
// ── K1 effect-framework dispatch (flag-gated; default build never sees this) ──
// Renders a channel through IEffect::render() instead of calling the legacy
// dispatch directly. The wrapped effect is a LegacyEffectAdapter that forwards to
// dispatch_legacy_lightshow() with the SAME inputs, so on-plate output is
// byte-identical to render_lightshow_for_channel(). This is the proof-of-seam for
// the framework: same looks, new spine.
//
// We replicate render_lightshow_for_channel()'s seed-before-render prologue here
// (so the adapter sees the correct history_seeded state) and bind the live audio
// snapshot + this channel's CRGB16 strips + real frame dt into the EffectContext.
void render_channel_via_framework(uint8_t mode, RenderChannelState& channel) {
  using namespace k1::effects::framework;

  // Same seed prologue as the legacy path (identical memcpy under the same gate).
  bool history_seeded = false;
  if (channel.seed_history_before_render) {
    {
      K1_TRACE_SCOPE("vp_channel_seed_history");
      memcpy(leds_16, channel.history, sizeof(CRGB16) * NATIVE_RESOLUTION);
    }
    history_seeded = true;
  }

  // Live audio surface (read-only adapter over K1's own snapshot + onset event).
  static K1AudioSnapshot fw_audio_snapshot;
  static K1OnsetBeatEvent fw_beat_event;
  fw_audio_snapshot = k1_vp_audio_snapshot_read();
  fw_beat_event = k1_vp_onset_beat_read();

  // Real frame delta (P2 NEXT item): measured µs since the last VP frame.
#ifdef K1_EMU_FIXTURE
  const int64_t now_us = (int64_t)k1_emu_fixture_app_us();  // frame app time (producer blocked)
#else
  const int64_t now_us = esp_timer_get_time();
#endif
  const int64_t dt_us = (last_frame_us > 0) ? (now_us - (int64_t)last_frame_us) : 8000;
  const float dt_s = (dt_us > 0) ? (float)dt_us / 1000000.0f : 0.008f;

  EffectContext ctx;
  ctx.audio.bind(&fw_audio_snapshot, &fw_beat_event);
  ctx.k1Buffer.bind(leds_16, leds_16_secondary, NATIVE_RESOLUTION);
  ctx.deltaTimeMs = (uint32_t)(dt_us / 1000);
  ctx.deltaTimeSeconds = dt_s;
  ctx.rawDeltaTimeMs = ctx.deltaTimeMs;
  ctx.rawDeltaTimeSeconds = dt_s;

  // Legacy-bridge fields: hand the adapter the live channel + resolved mode.
  ctx.legacyChannel = &channel;
  ctx.legacyMode = mode;
  ctx.legacyHistorySeeded = history_seeded;

#ifdef K1_EFFECT_REGISTRY_V1
  // R2-core: resolve the renderer through the EffectRegistry — the single
  // source of truth. The runtime ordinal covers both the legacy modes
  // (< NUM_MODES, ordinal aliases the stable id) AND the appended native
  // ordinals (NUM_MODES..registry_mode_count()-1, which reach the v3 IEffects
  // that have no legacy ordinal). The legacy adapter still forwards to the
  // identical dispatch_legacy_lightshow() for legacy rows, so on-plate output
  // for those is byte-identical to the non-registry path. Fail-safe: if the
  // boot self-check failed, or no row owns this ordinal, drop to the legacy
  // adapter (which clamps an out-of-range mode to its fallback). The native
  // ordinals carry their own stable id in ctx.legacyMode is irrelevant — native
  // IEffects ignore the legacy-bridge fields.
  IEffect* effect = nullptr;
  if (registry_is_healthy()) {
    const EffectEntry* entry = entry_for_runtime_ordinal(mode);
    if (entry != nullptr) {
      effect = entry->effect;
    }
  }
  if (effect == nullptr) {
    effect = legacy_effect_for_mode(mode);  // fail-safe to the legacy spine
  }
  effect->render(ctx);
#else
  IEffect* effect = legacy_effect_for_mode(mode);
  effect->render(ctx);  // → LegacyEffectAdapter → dispatch_legacy_lightshow(mode, channel, seeded)
#endif  // K1_EFFECT_REGISTRY_V1
}
#endif  // K1_EFFECT_FRAMEWORK_V1

void store_render_channel_output(RenderChannelState& channel) {
  if (channel.output != leds_16) {
    memcpy(channel.output, leds_16, sizeof(CRGB16) * NATIVE_RESOLUTION);
  }
}

// Effects-queue CROSSFADE overlay (spec §2): while a channel is crossfading,
// render the INCOMING state a second time on the dedicated TRANSITION SCRATCH
// block (never the live block) and blend it equal-power into leds_16 over the
// outgoing frame. Runs inside the channel's own render pass, so the shared
// k1_queue_xfade_out_buf snapshot is never contended between channels. The
// params stack is depth-2: primary overlay pushes at depth 0; secondary
// overlay pushes above the already-pushed secondary params.
void render_queue_xfade_overlay(bool secondary) {
  float gain_out = 1.0f;
  float gain_in = 0.0f;
  K1ChannelPreset incoming;
  const uint32_t now_ms = uint32_t(esp_timer_get_time() / 1000);
  if (!k1_queue_xfade_overlay_begin(secondary, now_ms, &gain_out, &gain_in,
                                    &incoming)) {
    return;
  }

  // Snapshot the outgoing frame, then render the incoming state into leds_16.
  memcpy(k1_queue_xfade_out_buf, leds_16, sizeof(CRGB16) * NATIVE_RESOLUTION);

  K1QueueXfadeScratch* scratch = k1_queue_xfade_scratch(secondary);
  RenderChannelState channel;
  channel.history = scratch->history;
  channel.output = leds_16;  // blended in place; the live pass stores afterwards
  channel.seed_history_before_render = secondary;  // mirrors the live channels
  channel.waveform_fast_last_color = &scratch->wf_fast_last_color;
  channel.waveform_fast_peak_scaled_last = &scratch->wf_fast_peak_scaled_last;
  channel.waveform_fast_shift_accum = &scratch->wf_fast_shift_accum;
  channel.waveform_fast_last_frame_ms = &scratch->wf_fast_last_frame_ms;
  channel.waveform_last_color = &scratch->wf_last_color;
  channel.waveform_peak_scaled_last = &scratch->wf_peak_scaled_last;
  channel.waveform_shift_accum = &scratch->wf_shift_accum;
  channel.waveform_last_frame_ms = &scratch->wf_last_frame_ms;
  channel.waveform_hybrid_last_color = &scratch->wf_hybrid_last_color;
  channel.waveform_hybrid_peak_scaled_last = &scratch->wf_hybrid_peak_scaled_last;
  channel.waveform_hybrid_shift_accum = &scratch->wf_hybrid_shift_accum;
  channel.waveform_hybrid_last_frame_ms = &scratch->wf_hybrid_last_frame_ms;
  channel.vu_level_smooth = &scratch->vu_level_smooth;
  channel.vu_max_level = &scratch->vu_max_level;
  channel.effect = &scratch->effect;

  // Incoming controls belong to this render pass alone.
  const RenderParams xfade_params = build_xfade_render_params(incoming);
  push_render_params(&xfade_params);
  render_lightshow_for_channel(incoming.lightshow_mode, channel);
  if (!VP_FIX_PRISM_DEFAULT_OFF && incoming.prism_count > 0
#ifdef K1_FE_BLOOM_PITCH_PULSE
          && !channel.effect->bloom_motion.active
#endif
         ) {
    apply_prism_effect(incoming.prism_count, 0.25,
                       secondary ? CONFIG.SATURATION : incoming.saturation);
  }
  pop_render_params();

#ifdef K1_EFFECT_FRAMEWORK_V1
  // P4: centre-origin TransitionEngine drives the crossfade. Source = outgoing
  // snapshot, target = incoming frame (just rendered into leds_16), output =
  // leds_16 (blended in place). The queue's xfade duration is honoured; the
  // equal-power gains are no longer used on this path. If the engine is not ready
  // (PSRAM alloc failed at boot) we fall through to the legacy equal-power blend.
  if (k1::effects::framework::transitionBlendChannel(
          secondary, k1_queue_xfade_out_buf, leds_16, leds_16,
          k1_queue_xfade_ms())) {
    return;
  }
#endif

  // Equal-power blend: outgoing snapshot + incoming frame.
  const SQ15x16 g_out = SQ15x16(gain_out);
  const SQ15x16 g_in = SQ15x16(gain_in);
  for (uint16_t i = 0; i < NATIVE_RESOLUTION; i++) {
    leds_16[i].r = k1_queue_xfade_out_buf[i].r * g_out + leds_16[i].r * g_in;
    leds_16[i].g = k1_queue_xfade_out_buf[i].g * g_out + leds_16[i].g * g_in;
    leds_16[i].b = k1_queue_xfade_out_buf[i].b * g_out + leds_16[i].b * g_in;
  }
}

void attempt_rotate8_init(bool verbose) {
#if K1_HAS_ROTATE8
  bool rotate8_initialized = false;
  const int max_attempts = verbose ? 3 : 1;
  for (int attempt = 0; attempt < max_attempts && !rotate8_initialized; attempt++) {
    if (verbose) {
      USBSerial.print("Attempting to initialize M5Rotate8 (Attempt ");
      USBSerial.print(attempt + 1);
      USBSerial.print("/");
      USBSerial.print(max_attempts);
      USBSerial.println(")...");
    }
    Wire.end();
    delay(50);
    Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);
    delay(50);
    rotate8_initialized = rotate8.begin();
    if (rotate8_initialized) {
      g_rotate8_available = true;
      if (verbose) {
        USBSerial.println("M5Rotate8 Initialized Successfully.");
        uint8_t version = rotate8.getVersion();
        USBSerial.print("Firmware Version: ");
        USBSerial.println(version);
      } else {
        USBSerial.println("M5Rotate8 recovered successfully!");
      }
      for (uint8_t i = 0; i < 9; i++) {
        rotate8.writeRGB(i, 0, 0, 0);
      }
    } else {
      g_rotate8_available = false;
      if (verbose) {
        USBSerial.println("M5Rotate8 Initialization FAILED. Retrying...");
      }
      delay(200);
    }
  }
  if (!rotate8_initialized) {
    if (verbose) {
      USBSerial.println("WARNING: M5Rotate8 failed to initialize after multiple attempts!");
      USBSerial.println("System will continue in fallback mode without encoders.");
      USBSerial.println("Encoders will be checked periodically for reconnection.");
    }
    g_next_recovery_attempt = millis() + 10000;
  }
#else
  (void)verbose;
  g_rotate8_available = false;
  g_next_recovery_attempt = 0;
#endif
}

// Setup, runs only one time ---------------------------------------------------------
void setup() {
#ifdef K1_EMU_UART0
  Serial0.begin(115200);
#endif
#ifdef K1_EMU_FIXTURE
  // Read the run-owned scenario first: it selects the pre-audio clock policy
  // that every millis()/micros() call in setup observes.
  k1_emu_fixture_begin();
#endif
#ifdef K1_BOOTLOOP_GUARD_V1
  // N2b boot-loop guard: evaluate the crash streak BEFORE the first heap alloc below
  // (which can itself crash) and BEFORE init_system()/load_config() consume safe mode.
  // USBSerial is not up yet here (init_serial runs inside init_system); the visible
  // BOOT_LOOP_GUARD line is emitted just after init_system() returns.
  {
    const esp_reset_reason_t k1_rr = esp_reset_reason();
    const int k1_is_poweron = (k1_rr == ESP_RST_POWERON || k1_rr == ESP_RST_UNKNOWN);
    const int k1_is_crash = k1_bootloop_reason_is_crash(k1_rr);
    k1_boot_safe_mode =
        (k1_bootloop_eval(&k1_bootloop_rtc, k1_is_poweron, k1_is_crash,
                          K1_BOOTLOOP_THRESHOLD) == K1_BOOT_SAFE_MODE);
  }
#endif
  const size_t wh_bytes = sizeof(short) * 4 * 1024;
  waveform_history = (short(*)[1024])heap_caps_malloc(wh_bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  if (!waveform_history) {
    waveform_history = (short(*)[1024])malloc(wh_bytes);
  }
  if (waveform_history) {
    memset(waveform_history, 0, wh_bytes);
  }

  ENABLE_SECONDARY_LEDS = true;  // Dual-channel default; a saved show can override it.
  init_system();  // (system.h) Initialize all hardware and arrays
  prepare_config_save_file();  // Open once before the render task starts.
#ifdef K1_COLOUR_LAB_V1
  k1_colour_lab_boot();
#endif
#ifdef K1_BOOTLOOP_GUARD_V1
  // N2b: report the boot-loop decision now that init_serial() (inside init_system)
  // has brought USBSerial up. The eval ran at the top of setup(); load_config() has
  // already honoured safe mode during init_fs().
  USBSerial.print("BOOT_LOOP_GUARD: reset_reason=");
  USBSerial.print((int)esp_reset_reason());
  USBSerial.print(" fail_count=");
  USBSerial.print(k1_bootloop_rtc.fail_count);
  USBSerial.print(" safe_mode=");
  USBSerial.println(k1_boot_safe_mode ? 1 : 0);
#endif
  k1_tempo_init(); // (k1_tempo.h) compute tempo Goertzel coeffs once — REQUIRED or tempo never locks

  // Snap any saved-but-disabled light mode to the nearest enabled one (2026-06-02:
  // GDFT/VU_DOT/KALEIDOSCOPE/QUANTUM_COLLAPSE/VU removed as unfit for purpose).
  CONFIG.LIGHTSHOW_MODE = light_mode_next_enabled(CONFIG.LIGHTSHOW_MODE, 1);
  SECONDARY_LIGHTSHOW_MODE = light_mode_next_enabled(SECONDARY_LIGHTSHOW_MODE, 1);
  K1_TRACE_INIT(64);

  // Compute the EdgeMixer colour maps for the shipping default at boot. The static
  // k1_edge_config bypasses k1_edgemixer_set_config() — which builds the OKLab fused
  // map + harmony matrix — so enable-by-default would otherwise render the first frames
  // through identity/uncomputed maps. This one call makes the boot render correct from
  // frame 1 (gate-3 enable-by-default, Captain 2026-07-09).
  k1_edgemixer_set_config(k1_edgemixer_config());

  USBSerial.print("WAVEFORM_HISTORY: ");
  if (waveform_history) {
    USBSerial.print("OK @ 0x");
    USBSerial.println((uint32_t)waveform_history, HEX);
  } else {
    USBSerial.println("FAIL (alloc returned NULL — feature disabled)");
  }

#if K1_HAS_ROTATE8
  init_encoders();
#else
  g_rotate8_available = false;
#endif

#ifdef K1_FE_BOARD_V1
  k1_fe_publish_shift_switches(CONFIG.AUTO_COLOR_SHIFT, SECONDARY_AUTO_COLOR_SHIFT);
#endif
  init_secondary_leds();
#ifdef K1_PLATFORM_P4
  ENABLE_SECONDARY_LEDS = true;  // Two separate 160-px WS2812 strips (GPIO4/5)
  // Persisted secondary mode 18 (WAVEFORM TEMPO) leaves the second canvas
  // almost empty while primary mode 3 fills ~145 px. Clone the live primary
  // so both SPI lanes carry the same occupancy on this lab board.
  SECONDARY_LIGHTSHOW_MODE = CONFIG.LIGHTSHOW_MODE;
#endif
#ifdef K1_SCHEDULING_TRACE_V1
  // Establish a non-zero trace epoch before the bootstrap show creates the two
  // RMT channels. Capture remains disarmed until the typed start request lands.
  k1_scheduling_trace_initialise();
#endif
#ifdef K1_WIRELESS_ENABLED
  k1_wireless_begin();
#endif
#if defined(SB_K1_SYNC_PROBE) && defined(K1_SYNC_ROLE_LEADER)
  k1_sync::begin();
#endif
#ifdef K1_BLE_REMOTED
  k1_ble_remoted_begin();
#endif
#if defined(SB_K1_SYNC_PROBE) && defined(K1_SYNC_ROLE_FOLLOWER)
  k1_sync::begin();
#endif

#if ENABLE_FASTLED_COLOR_CORRECTION
  // Phase 1 Change 2: apply WS2812 channel correction globally (both strips)
  // after both addLeds<> registrations have run. TypicalLEDStrip scales channels
  // to compensate WS2812B's brighter green channel — "white" becomes warm.
  FastLED.setCorrection(TypicalLEDStrip);
#endif

#if K1_RMT_ALLOC_ON_VP_CORE_V1
  // Do not show() from setup: the first loadPixelData pins RMT refill IRQs
  // on this core (AP). Intro moves to led_thread on K1_LED_TASK_CORE.
  // See 20260819T-fps-agc-probe-9087 RESULT.
#else
  if (CONFIG.BOOT_ANIMATION == true) {
    intro_animation();
  }
#endif

  for (uint16_t x = 0; x < CONFIG.LED_COUNT; x++) {
    leds_out[x] = CRGB(0, 0, 0);
  }
  for (uint16_t x = 0; x < SECONDARY_LED_COUNT; x++) {
    leds_out_secondary[x] = CRGB(0, 0, 0);
  }
#if defined(K1_PLATFORM_P4)
  k1_led_emit_show(leds_out, CONFIG.LED_COUNT,
                   leds_out_secondary, SECONDARY_LED_COUNT);
#endif
#if !K1_RMT_ALLOC_ON_VP_CORE_V1
#ifndef K1_PLATFORM_P4
  FastLED.show();
#endif
#endif

#ifdef K1_EMU_FIXTURE
  // Startup, mode, brightness and current budget are left exactly as the
  // product sets them; the scenario changes state only through scheduled
  // production commands (k1_emu_fixture_poll).
#endif
  // Create thread specifically for LED updates
  BaseType_t led_task_create_result = xTaskCreatePinnedToCore(
    led_thread, "led_task", 8192, NULL, tskIDLE_PRIORITY + 1, &led_task, K1_LED_TASK_CORE);
  const int ap_core = xPortGetCoreID();
  const bool ledTaskCreated = (led_task_create_result == pdPASS);
  k1_startup_ratchet_reset();
  k1_startup_ratchet_require(K1_STARTUP_TASK_LED);
  k1_startup_ratchet_note_created(K1_STARTUP_TASK_LED, ledTaskCreated ? 1 : 0);
  k1_startup_ratchet_validate_handle(K1_STARTUP_TASK_LED, led_task);
  if (k1_startup_ratchet_is_degraded()) {
    USBSerial.print("STARTUP_RATCHET: degraded missing=");
    USBSerial.println(k1_startup_ratchet_missing_name());
  }
  const bool timingOk = (CONFIG.SAMPLE_RATE == DEFAULT_SAMPLE_RATE)
    && (CONFIG.SAMPLES_PER_CHUNK == DEFAULT_SAMPLES_PER_CHUNK);
  const bool coreOk = ledTaskCreated && (ap_core != K1_LED_TASK_CORE);
  USBSerial.print("RUNTIME_TIMING_GUARD: timing_ok=");
  USBSerial.print(timingOk ? 1 : 0);
  USBSerial.print(" sample_rate=");
  USBSerial.print(CONFIG.SAMPLE_RATE);
  USBSerial.print(" samples_per_chunk=");
  USBSerial.print(CONFIG.SAMPLES_PER_CHUNK);
  USBSerial.print(" tempo_decim=");
  USBSerial.print((uint16_t)K1_TEMPO_NOVELTY_DECIMATION);
  USBSerial.print(" declared_ap_hz=");
  USBSerial.print((float)CONFIG.SAMPLE_RATE / (float)CONFIG.SAMPLES_PER_CHUNK, 3);
  USBSerial.print(" declared_nov_hz=");
  USBSerial.print(((float)CONFIG.SAMPLE_RATE / (float)CONFIG.SAMPLES_PER_CHUNK) / (float)K1_TEMPO_NOVELTY_DECIMATION, 3);
  USBSerial.print(" response_gain=");
  USBSerial.print(audio_response_gain_clamped(), 3);
  USBSerial.print(" dma_desc=");
  USBSerial.print(K1_I2S_DMA_DESC_NUM);
  USBSerial.print(" ap_core=");
  USBSerial.print(ap_core);
  USBSerial.print(" vp_core=");
  USBSerial.print(K1_LED_TASK_CORE);
  USBSerial.print(" core_ok=");
  USBSerial.print(coreOk ? 1 : 0);
  USBSerial.print(" vp_task_created=");
  USBSerial.println(ledTaskCreated ? 1 : 0);

#ifdef K1_AUDIO_FREEZE_GUARD_V1
  // N2: pin the task-watchdog timeout (IDF auto-inits TWDT at boot; reconfigure
  // makes our 5s contract explicit + independent of the arduino default, keeping
  // the stock core-0 idle check), then subscribe the audio loopTask. led_thread
  // subscribes itself at entry.
  {
    esp_task_wdt_config_t k1_wdt_cfg = { K1_TASK_WDT_TIMEOUT_MS, 0x1u, true }; // {timeout_ms, idle_core_mask, trigger_panic}
    esp_task_wdt_reconfigure(&k1_wdt_cfg);
  }
  enableLoopWDT();  // subscribe loopTask (core 0, audio) to the TWDT
#endif
}

#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
static void k1_ap_cadence_capture_frame(uint32_t t_now,
                                        uint32_t frame_index,
                                        uint32_t gdft_elapsed_us,
                                        uint32_t novelty_elapsed_us,
                                        uint8_t stage,
                                        const APCadenceStageTiming& stage_timing) {
  // Capture activation is latched at frame entry, so an arm command observed
  // partway through this iteration cannot publish an incomplete timing row.
  // The scalar baseline is valid without intermediate attribution endpoints.
  if (stage_timing.valid) {
    APCadenceStageTiming completed_timing = stage_timing;
    if (completed_timing.loop_tail_end_us == 0) {
      completed_timing.loop_tail_end_us = (uint64_t)esp_timer_get_time();
    }
    APCadenceFrameInput ap_cadence_frame = {};
    ap_cadence_frame.boot_ms = t_now;
    ap_cadence_frame.frame_index = frame_index;
    ap_cadence_frame.frame_ms = t_now;
    ap_cadence_frame.gdft_elapsed_us = gdft_elapsed_us;
    ap_cadence_frame.novelty_elapsed_us = novelty_elapsed_us;
    ap_cadence_frame.total_ap_loop_elapsed_us =
        (uint32_t)(completed_timing.loop_tail_end_us - completed_timing.loop_start_us);
    ap_cadence_frame.stage = stage;
    ap_cadence_frame.ap_core_id = (int8_t)xPortGetCoreID();
    ap_cadence_frame.vp_core_id = k1_ap_cadence_vp_core_id;
    ap_cadence_frame.stage_timing = completed_timing;
    ap_cadence_frame.i2s = k1_audio_i2s_read_debug_read();
    ap_cadence_frame.tempo = k1_tempo_debug_read();
    ap_cad_capture_tick(ap_cadence_frame);
    ap_cad_soak_tick(ap_cadence_frame);
  }
}
#endif

// Loop, runs forever after setup() --------------------------------------------------
// Prepared-show playback: the auto colour-shift phase follows the live
// microphone, so it is parked at its defined rest value for the whole show and
// the live phase is put back afterwards. Every show therefore starts, and
// stays, on the same palette phase whatever the room did before. Called on the
// audio core at the point the snapshot writer is chosen, before this hop's
// frame is published, so the first prepared frame is already rendered parked.
#ifndef K1_FE_BOARD_V1
static void k1_prepared_colour_phase_hold(bool prepared) {
#ifdef K1_AB_BENCH_V1
  // A/B bench: Core 1 parks each edge's phase in k1_ab_load_channel_phase();
  // the audio core must not write the shared colour globals.
  (void)prepared;
  return;
#endif
  static bool parked = false;
  static SQ15x16 live_hue_position = 0;
  static SQ15x16 live_hue_shifting_mix = 0;
  if (prepared) {
    if (!parked) {
      live_hue_position = hue_position;
      live_hue_shifting_mix = hue_shifting_mix;
      parked = true;
    }
    hue_position = 0;
    hue_shifting_mix = -0.35;
  } else if (parked) {
    hue_position = live_hue_position;
    hue_shifting_mix = live_hue_shifting_mix;
    parked = false;
  }
}

#endif

void loop() {
#ifdef K1_AUDIO_FREEZE_GUARD_V1
  feedLoopWDT();  // N2: feed the audio-loop watchdog every iteration (~133 Hz << 5s)
#endif
#ifdef K1_EMU_FIXTURE
  k1_emu_fixture_poll();
#endif
  uint32_t t_now_us = micros();        // Timestamp for this loop, used by some core functions
  uint32_t t_now = millis();         // Independent 32-bit ms clock; micros wraps every 71 minutes
#ifdef K1_EMU_FIXTURE
  // Hop-end application time of the hop staged by k1_emu_fixture_poll().
  t_now_us = k1_emu_fixture_time_us();
  t_now = k1_emu_fixture_time_ms();
#endif
#ifdef K1_BOOTLOOP_GUARD_V1
  // N2b: once the device has run K1_BOOTLOOP_STABLE_MS without crashing, this boot is
  // "good" — clear the crash streak so the next reboot starts clean. Fires once, and
  // never on the first tick (clearing too early would defeat the guard).
  static bool k1_bootloop_marked_stable = false;
  if (!k1_bootloop_marked_stable && t_now > K1_BOOTLOOP_STABLE_MS) {
    k1_bootloop_mark_stable(&k1_bootloop_rtc);
    k1_bootloop_marked_stable = true;
    USBSerial.println("BOOT_LOOP_GUARD: stable_clear=1");
  }
#endif
#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
  static uint32_t ap_cadence_frame_index = 0;
  const uint32_t ap_cadence_frame_index_now = ap_cadence_frame_index++;
  const bool ap_cadence_timing_active = ap_cad_timing_active();
  APCadenceStageTiming ap_cadence_stage_timing;
  ap_cadence_stage_timing.valid = false;
  if (ap_cadence_timing_active) {
    ap_cadence_stage_timing = {};
    ap_cadence_stage_timing.valid = true;
    ap_cadence_stage_timing.detail_enabled = (K1_AP_STAGE_ATTRIBUTION_DETAIL != 0);
    ap_cadence_stage_timing.loop_start_us = (uint64_t)esp_timer_get_time();
  }
  uint32_t ap_cadence_gdft_us = 0;
  uint32_t ap_cadence_novelty_us = 0;
  int64_t ap_cadence_stage_start_us = 0;
#endif

  function_id = 0;     // These are for debug_function_timing() in system.h to see what functions take up the most time
  check_knobs(t_now);  // (knobs.h)
  // Check if the knobs have changed

  function_id = 1;
  check_buttons(t_now);  // (buttons.h)
  // Check if the buttons have changed

  function_id = 2;
  check_settings(t_now);  // (system.h)
  k1_persist_service_stub_once();
  // Check if the settings have changed

  function_id = 3;
  check_serial(t_now);  // (serial_menu.h)
  // Check if UART commands are available
#ifdef K1_WIRELESS_ENABLED
  k1_wireless_poll(t_now);
#endif
#ifdef K1_BLE_REMOTED
  k1_ble_remoted_poll(t_now);
#endif
#ifdef K1_FE_BOARD_V1
  k1_fe_board_poll(t_now);  // FE jack switch + 20 V power policy (system/k1_fe_board.h)
#endif
#ifdef SB_K1_SYNC_PROBE
  k1_sync::poll();
#endif

  function_id = 5;
#if ENABLE_VP_PERF_AUDIT
  int64_t vp_perf_stage_start_us = vp_perf.running ? esp_timer_get_time() : 0;
#endif
#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG && K1_AP_STAGE_ATTRIBUTION_DETAIL
  if (ap_cadence_timing_active) {
    ap_cadence_stage_timing.pre_i2s_end_us = (uint64_t)esp_timer_get_time();
  }
#endif
  service_noise_cal_start_request();  // (noise_cal.h) audio-owned reset, between hops
  acquire_sample_chunk(t_now);  // (i2s_audio.h)
#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG && K1_AP_STAGE_ATTRIBUTION_DETAIL
  if (ap_cadence_timing_active) {
    ap_cadence_stage_timing.i2s_end_us = (uint64_t)esp_timer_get_time();
  }
#endif
#if ENABLE_VP_PERF_AUDIT
  if (vp_perf.running && vp_perf_stage_start_us != 0) {
    vp_perf_record(vp_perf.audio_acq, uint32_t(esp_timer_get_time() - vp_perf_stage_start_us));
  }
#endif
  // Capture a frame of I2S audio (holy crap, FINALLY something about sound)

  function_id = 6;
  run_sweet_spot();  // (led_utilities.h)
  // Based on the current audio volume, alter the Sweet Spot indicator LEDs

  // Calculates audio loudness (VU) using RMS, adjusting for noise floor based on calibration
#if ENABLE_VP_PERF_AUDIT
  vp_perf_stage_start_us = vp_perf.running ? esp_timer_get_time() : 0;
#endif
  calculate_vu();
#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG && K1_AP_STAGE_ATTRIBUTION_DETAIL
  if (ap_cadence_timing_active) {
    ap_cadence_stage_timing.post_i2s_frontend_end_us = (uint64_t)esp_timer_get_time();
  }
#endif
#if ENABLE_VP_PERF_AUDIT
  if (vp_perf.running && vp_perf_stage_start_us != 0) {
    vp_perf_record(vp_perf.vu, uint32_t(esp_timer_get_time() - vp_perf_stage_start_us));
  }
#endif

#if K1_ACQUISITION_ONLY_PROBE && ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
  k1_ap_cadence_capture_frame(t_now,
                              ap_cadence_frame_index_now,
                              0,
                              0,
                              K1_AP_STAGE_ACQUISITION,
                              ap_cadence_stage_timing);
  vTaskDelay(1);
  return;
#endif

  function_id = 7;
#if ENABLE_VP_PERF_AUDIT
  vp_perf_stage_start_us = vp_perf.running ? esp_timer_get_time() : 0;
#endif
#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
  if (ap_cadence_timing_active) {
    ap_cadence_stage_start_us = esp_timer_get_time();
    ap_cadence_stage_timing.gdft_start_us = (uint64_t)ap_cadence_stage_start_us;
  }
#endif
  process_GDFT();  // (GDFT.h)
#if K1_PCM1808_SHADOW
  k1_pcm1808_pair_hop_end();
#endif
#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
  if (ap_cadence_timing_active) {
    const int64_t stage_end_us = esp_timer_get_time();
    ap_cadence_gdft_us = (uint32_t)(stage_end_us - ap_cadence_stage_start_us);
    ap_cadence_stage_timing.gdft_end_us = (uint64_t)stage_end_us;
  }
#endif
#if K1_AUDIO_SOURCE_MIC
#ifdef K1_LOUD_GUARD_V1
#if K1_PCM1808_LINE_SWITCH
  // Loud guard trims the microphone; the P6 line-in path never ran it.
  if (!k1_fe_audio_line_active())
#endif
  k1_loud_guard_update(t_now);
#endif
#ifdef K1_MIC_AUTO_SENSE_V1
  // Slow supervisor: update AFTER loud-guard publishes this frame's duties/trims.
  // Applied scale is consumed on the NEXT acquire_sample_chunk via effective sensitivity.
#ifdef K1_MIC_AUTO_SENSE_V1
  k1_mic_auto_sense_update_frame(t_now);
  k1_mic_auto_sense_update(t_now);
#endif
#endif
#endif
#ifdef K1_PIN_EVIDENCE_V1
  k1_pin_evidence_set_ap_metrics(t_now);
#endif
#if ENABLE_VP_PERF_AUDIT
  if (vp_perf.running && vp_perf_stage_start_us != 0) {
    vp_perf_record(vp_perf.gdft, uint32_t(esp_timer_get_time() - vp_perf_stage_start_us));
  }
#endif
#if K1_AP_STAGE_PROBE_STOP_STAGE == K1_AP_STAGE_GDFT && ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
  k1_ap_cadence_capture_frame(t_now,
                              ap_cadence_frame_index_now,
                              ap_cadence_gdft_us,
                              0,
                              K1_AP_STAGE_GDFT,
                              ap_cadence_stage_timing);
  vTaskDelay(1);
  return;
#endif
  // Execute GDFT and post-process
  // (If you're wondering about that weird acronym, check out the source file)

  // Send AGC debug data if enabled
  stream_agc_data(t_now);
  stream_vp_data(t_now);
#if ENABLE_VP_PERF_AUDIT
  // FreeRTOS derives this watermark by scanning untouched stack-fill bytes.
  // Sample at 1 Hz so the evidence does not become per-frame AP service work.
  static uint32_t vp_perf_ap_stack_last_ms = 0;
  if (!vp_perf.running) {
    vp_perf_ap_stack_last_ms = 0;
  } else if (vp_perf_ap_stack_last_ms == 0 ||
             (uint32_t)(t_now - vp_perf_ap_stack_last_ms) >= 1000UL) {
    vp_perf_note_ap_stack((uint32_t)uxTaskGetStackHighWaterMark(NULL));
    vp_perf_ap_stack_last_ms = t_now;
  }
#endif
  stream_vp_perf_data(t_now);
#ifdef ENABLE_AP_STREAM
  ap_capture_tick();   // PIO-APCAP: sample windowed AP capture here — post-GDFT, spectrogram/chromagram fresh
#endif

  // Watches the rate of change in the Goertzel bins to guide decisions for auto-colour shifting.
#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
  if (ap_cadence_timing_active) {
    ap_cadence_stage_start_us = esp_timer_get_time();
    ap_cadence_stage_timing.novelty_start_us = (uint64_t)ap_cadence_stage_start_us;
  }
#endif
  calculate_novelty(t_now);
#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
  if (ap_cadence_timing_active) {
    const int64_t stage_end_us = esp_timer_get_time();
    ap_cadence_novelty_us = (uint32_t)(stage_end_us - ap_cadence_stage_start_us);
    ap_cadence_stage_timing.novelty_end_us = (uint64_t)stage_end_us;
  }
#endif
#if K1_AP_STAGE_PROBE_STOP_STAGE == K1_AP_STAGE_NOVELTY && ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
  k1_ap_cadence_capture_frame(t_now,
                              ap_cadence_frame_index_now,
                              ap_cadence_gdft_us,
                              ap_cadence_novelty_us,
                              K1_AP_STAGE_NOVELTY,
                              ap_cadence_stage_timing);
  vTaskDelay(1);
  return;
#endif
  K1SmartDirectorConfig ap_smart_config = k1_smart_director_config();
  K1VisualHookConfig ap_hook_config = k1_visual_hooks_config();
  // Always refresh the AP snapshot + onset/beat stream so onset-driven effects
  // (e.g. Comet) work even when the Smart-Director/hooks are disabled. Cost is
  // negligible; the director still only READS this stream when enabled.
  (void)ap_smart_config;
  (void)ap_hook_config;
  {
#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG && K1_AP_STAGE_ATTRIBUTION_DETAIL
    if (ap_cadence_timing_active) {
      ap_cadence_stage_timing.snapshot_start_us = (uint64_t)esp_timer_get_time();
    }
#endif
    k1_authored_tick(t_now);
#ifndef K1_FE_BOARD_V1
    k1_prepared_colour_phase_hold(k1_authored_suppresses_live_update());
#endif
    if (k1_authored_suppresses_live_update()) {
      k1_authored_intent_t authored;
      if (k1_authored_intent(&authored)) {
        K1AudioSnapshot next = {};
        next.frame_ms = authored.frame_ms;
        next.peak_scaled = authored.peak_scaled;
        next.vu_level = authored.vu_level;
        next.novelty = authored.novelty;
        next.spectral_energy = authored.spectral_energy;
        next.low_energy = authored.low_energy;
        next.mid_energy = authored.mid_energy;
        next.high_energy = authored.high_energy;
        next.chroma_strength = 0.0f;
        next.silence = authored.silence;
        k1_audio_snapshot_publish(next);
      }
    } else {
      k1_audio_snapshot_update(t_now);
    }
    const K1AudioSnapshot k1_audio_snapshot = k1_audio_snapshot_read();
#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG && K1_AP_STAGE_ATTRIBUTION_DETAIL
    if (ap_cadence_timing_active) {
      ap_cadence_stage_timing.snapshot_end_us = (uint64_t)esp_timer_get_time();
    }
#endif
#if K1_AP_STAGE_PROBE_STOP_STAGE == K1_AP_STAGE_SNAPSHOT && ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
    k1_ap_cadence_capture_frame(t_now,
                                ap_cadence_frame_index_now,
                                ap_cadence_gdft_us,
                                ap_cadence_novelty_us,
                                K1_AP_STAGE_SNAPSHOT,
                                ap_cadence_stage_timing);
    vTaskDelay(1);
    return;
#endif
    k1_onset_beat_update(k1_audio_snapshot);
    const K1OnsetBeatEvent k1_onset_beat_event = k1_onset_beat_read();
#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG && K1_AP_STAGE_ATTRIBUTION_DETAIL
    if (ap_cadence_timing_active) {
      ap_cadence_stage_timing.onset_end_us = (uint64_t)esp_timer_get_time();
    }
#endif
#if K1_AP_STAGE_PROBE_STOP_STAGE == K1_AP_STAGE_ONSET && ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
    k1_ap_cadence_capture_frame(t_now,
                                ap_cadence_frame_index_now,
                                ap_cadence_gdft_us,
                                ap_cadence_novelty_us,
                                K1_AP_STAGE_ONSET,
                                ap_cadence_stage_timing);
    vTaskDelay(1);
    return;
#endif
    k1_musical_saliency_update(k1_audio_snapshot, &k1_onset_beat_event);
#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG && K1_AP_STAGE_ATTRIBUTION_DETAIL
    if (ap_cadence_timing_active) {
      ap_cadence_stage_timing.saliency_end_us = (uint64_t)esp_timer_get_time();
    }
#endif
#if K1_AP_STAGE_PROBE_STOP_STAGE == K1_AP_STAGE_SALIENCY && ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
    k1_ap_cadence_capture_frame(t_now,
                                ap_cadence_frame_index_now,
                                ap_cadence_gdft_us,
                                ap_cadence_novelty_us,
                                K1_AP_STAGE_SALIENCY,
                                ap_cadence_stage_timing);
    vTaskDelay(1);
    return;
#endif
    k1_tempo_update(k1_audio_snapshot);  // beat/tempo-phase tracker (Core-0; self-clocks to 50 Hz, read-only consumer of novelty)
#ifdef K1_AUDIO_FRAME_V1
    {
      static uint32_t s_af_generation = 0;
      static uint32_t s_onset_sequence = 0;
      static uint32_t s_beat_sequence = 0;
      static uint32_t s_onset_epoch = 1;
      static uint32_t s_beat_epoch = 1;
      static uint32_t s_last_onset_us = 0;
      static float s_last_onset_strength = 0.0f;
      static uint32_t s_last_beat_us = 0;
      K1AudioFrame producer_next = {};
      producer_next.boot_epoch = 1;
      producer_next.ap_generation = ++s_af_generation;
      producer_next.capture_sequence = k1_audio_capture_timing.sequence;
      const uint32_t now_us = (uint32_t)esp_timer_get_time();
      producer_next.i2s_read_return_us = k1_audio_capture_timing.read_return_us;
      producer_next.newest_sample_estimate_us = k1_audio_capture_timing.newest_us;
      producer_next.oldest_sample_estimate_us = k1_audio_capture_timing.oldest_us;
      producer_next.sample_time_assumption_id = k1_audio_capture_timing.assumption;
      if (k1_onset_beat_event.onset) {
        s_onset_sequence++;
        s_last_onset_us = now_us;
        s_last_onset_strength = k1_onset_beat_event.onset_strength;
      }
      producer_next.last_onset_time_us = s_last_onset_us;
      producer_next.last_onset_strength = s_last_onset_strength;
      producer_next.onset_epoch = s_onset_epoch;
      producer_next.onset_sequence_total = s_onset_sequence;
      const K1TempoEvent tempo_ev = k1_tempo_read();
      if (tempo_ev.beat_tick) {
        s_beat_sequence++;
        s_last_beat_us = now_us;
      }
      producer_next.last_beat_time_us = s_last_beat_us;
      producer_next.beat_epoch = s_beat_epoch;
      producer_next.beat_sequence_total = s_beat_sequence;
#ifdef K1_SEMANTIC_STATE
      audio_semantic_read(&producer_next.semantic);
#endif
      {
        // Same decision that chose this hop's snapshot writer above.
        k1_authored_status_t prepared_status;
        k1_authored_status(&prepared_status);
        if (k1_authored_suppresses_live_update()) {
          producer_next.prepared.active = 1;
          producer_next.prepared.epoch = prepared_status.epoch;
          producer_next.prepared.seq = prepared_status.applied_seq;
          producer_next.prepared.t_us_lo = (uint32_t)prepared_status.applied_t_us;
          producer_next.prepared.t_us_hi = (uint32_t)(prepared_status.applied_t_us >> 32);
          producer_next.prepared.applied_ms = prepared_status.applied_ms;
          producer_next.prepared.hz = prepared_status.applied_hz;
        }
      }
#ifdef K1_FE_BOARD_V1
      k1_fe_palette_phase_publish(producer_next, producer_next.prepared.active != 0);
#endif
      producer_next.ap_publish_us = (uint32_t)esp_timer_get_time();
#ifdef K1_EMU_FIXTURE
      k1_emu_fixture_note_publication(producer_next);
#endif
      k1_audio_frame_publish(producer_next);
#ifdef K1_EMU_FIXTURE
      k1_emu_fixture_wait_shown(producer_next.ap_generation);
#endif
    }
#endif
#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
    // Truthful probe timestamp: the complete current AP transaction is visible
    // only after snapshot, onset, saliency and tempo have all published.
    const uint64_t ap_publish_mark_us = (uint64_t)esp_timer_get_time();
    k1_audio_i2s_debug_note_ap_publish(ap_publish_mark_us);
    if (ap_cadence_timing_active) {
      ap_cadence_stage_timing.tempo_end_us = ap_publish_mark_us;
    }
#endif
#if K1_AP_STAGE_PROBE_STOP_STAGE == K1_AP_STAGE_TEMPO && ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
    k1_ap_cadence_capture_frame(t_now,
                                ap_cadence_frame_index_now,
                                ap_cadence_gdft_us,
                                ap_cadence_novelty_us,
                                K1_AP_STAGE_TEMPO,
                                ap_cadence_stage_timing);
    vTaskDelay(1);
    return;
#endif
#if ENABLE_TEMPO_STREAM
    stream_tempo_data(t_now);   // NON-SHIPPABLE: post-update tempo-lock proof CSV (k1_tempo_probe only)
#endif
#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
    stream_ap_frontend_debug(t_now);  // NON-SHIPPABLE: full-rate accepted novelty + same-frame AP/AGC/tempo state
#endif
  }

#ifndef K1_FE_BOARD_V1
  if (!k1_authored_suppresses_live_update()) {
#ifdef K1_AB_BENCH_V1
    // A/B bench: each edge runs its own colour shift (led_utilities.h).
    k1_ab_colour_shift_tick(CONFIG.AUTO_COLOR_SHIFT, SECONDARY_AUTO_COLOR_SHIFT);
#else
    if (CONFIG.AUTO_COLOR_SHIFT == true) {  // Automatically cycle colour or palette phase based on spectral changes
      // Use the "novelty" findings of the above function to affect colour shifting when auto-colour shifts are enabled
      process_color_shift();
    } else {
      hue_position = 0;
      hue_shifting_mix = -0.35;
    }
#endif
  }

#endif

  function_id = 8;
  //lookahead_smoothing();  // (GDFT.h)
  // Peek at upcoming frames to study/prevent flickering

  function_id = 8;
  log_fps(t_now_us);  // (system.h)
  // Log the audio system FPS

  // --- BENCHMARK LOGIC --- 
  if (benchmark_running) {
    uint32_t current_time = millis();
    if (current_time - benchmark_start_time < benchmark_duration) {
      // Accumulate FPS data
      system_fps_sum += SYSTEM_FPS; // Assumes SYSTEM_FPS is updated before this point
      led_fps_sum += LED_FPS;       // Assumes LED_FPS is updated before this point
      benchmark_sample_count++;
    } else {
      // Benchmark finished
      benchmark_running = false;
      float avg_system_fps = (benchmark_sample_count > 0) ? (float)system_fps_sum / benchmark_sample_count : 0.0f;
      float avg_led_fps = (benchmark_sample_count > 0) ? (float)led_fps_sum / benchmark_sample_count : 0.0f;
      
      tx_begin(); // Use the tx_begin/end functions from serial_menu.h for formatted output
      USBSerial.println("Benchmark Complete!");
      USBSerial.print("  Average System FPS: ");
      USBSerial.println(avg_system_fps, 2);
      USBSerial.print("  Average LED FPS: ");
      USBSerial.println(avg_led_fps, 2);
      USBSerial.print("  Samples collected: ");
      USBSerial.println(benchmark_sample_count);
      tx_end();

      // Reset sums and count for next run
      system_fps_sum = 0;
      led_fps_sum = 0;
      benchmark_sample_count = 0;
    }
  }
  // --- END BENCHMARK LOGIC ---

#if K1_HAS_ROTATE8
  check_encoders(t_now); // Check wired encoders
  update_encoder_leds(); // Update wired encoder LEDs
#endif

  if (debug_mode == true) {
    function_id = 31;
    debug_function_timing(t_now);
  }

#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
  if (ap_cadence_timing_active) {
    // Complete Core-0 service endpoint: include benchmark, optional encoder
    // service and debug timing; exclude only the deliberate scheduler wait.
    ap_cadence_stage_timing.loop_tail_end_us = (uint64_t)esp_timer_get_time();
    k1_ap_cadence_capture_frame(t_now,
                                ap_cadence_frame_index_now,
                                ap_cadence_gdft_us,
                                ap_cadence_novelty_us,
                                K1_AP_STAGE_FULL,
                                ap_cadence_stage_timing);
  }
#endif

  // N2c: give CPU0's IDLE task a real FreeRTOS slot. yield() can immediately
  // reschedule loopTask and does not reliably feed the watched IDLE0 task.
  vTaskDelay(1);
}

// Run the lights in their own thread! -------------------------------------------------------------
// Prepared-show playback, render side. Called once per render frame after the
// audio frame is acquired.
//  - New epoch (playback start or seek): the admitted effects' state and both
//    edges' trail history are cleared, so what follows depends only on the
//    prepared frames from this point on, never on what was showing before.
//  - Each time the applied frame's show time enters a new whole second, the
//    sub-pixel scroll carries are zeroed. A carry is the one piece of effect
//    state that never forgets on its own; pinning it to the show clock makes
//    continuous play and a seek agree again within one second (cost: less than
//    one pixel of scroll per second).
void k1_prepared_render_begin_frame() {
#ifdef K1_AUDIO_FRAME_V1
  static bool was_active = false;
  static uint32_t last_epoch = 0;
  static uint64_t last_second = 0;
  const K1PreparedPlayback& prepared = k1_vp_prepared();
  if (!prepared.active) {
    was_active = false;
    return;
  }
  const uint64_t second = k1_prepared_t_us(prepared) / 1000000ULL;
  if (!was_active || prepared.epoch != last_epoch) {
    effect_state_primary = ChannelEffectState{0, 0, 0.01f, 0, 0, 0, 0, 0, 0};
    effect_state_secondary = ChannelEffectState{0, 0, 0.01f, 0, 0, 0, 0, 0, 0};
    memset(leds_16, 0, sizeof(CRGB16) * NATIVE_RESOLUTION);
    memset(leds_16_prev, 0, sizeof(leds_16_prev));
    memset(leds_16_prev_secondary, 0, sizeof(leds_16_prev_secondary));
    memset(leds_16_secondary, 0, sizeof(CRGB16) * NATIVE_RESOLUTION);
  } else if (second != last_second) {
    effect_state_primary.wfhyb_scroll_accum = 0.0f;
    effect_state_secondary.wfhyb_scroll_accum = 0.0f;
    effect_state_primary.tempo_scroll_accum = 0.0f;
    effect_state_secondary.tempo_scroll_accum = 0.0f;
  }
  was_active = true;
  last_epoch = prepared.epoch;
  last_second = second;
#endif
}

void led_thread(void* arg) {
#if ENABLE_TEMPO_STREAM && ENABLE_AP_FRONTEND_DEBUG
  k1_ap_cadence_vp_core_id = (int8_t)xPortGetCoreID();
#endif
#ifdef K1_EFFECT_FRAMEWORK_V1
  // P4: allocate the two per-channel TransitionEngine instances + CRGB scratch
  // ONCE, here on the render task before the frame loop, after init_system() has
  // brought up PSRAM. If allocation fails the overlay reports not-ready and the
  // crossfade seam keeps the legacy equal-power blend (graceful degrade).
  k1::effects::framework::transitionOverlayInit(NATIVE_RESOLUTION);
#ifdef K1_EFFECT_REGISTRY_V1
  // R2-core: bind + self-check the EffectRegistry ONCE on the render task before
  // the frame loop. registry_boot() latches the health result; on failure
  // registry_is_healthy() stays false and render_channel_via_framework() drops
  // to the legacy adapter spine (fail-safe, no crash). Logged for evidence.
  {
    const bool registry_ok = k1::effects::framework::registry_boot();
    USBSerial.print("K1_EFFECT_REGISTRY_V1 boot self-check: ");
    USBSerial.println(registry_ok ? "PASS" : "FAIL (legacy fallback)");
  }
#endif
#endif
#if K1_RMT_ALLOC_ON_VP_CORE_V1
  // First show() on this core allocates RMT. Play the boot bounce here so it
  // is visible without pinning refill IRQs on AP. Before TWDT subscribe:
  // 112 frames of dual-DIN show can exceed the freeze-guard timeout.
  if (CONFIG.BOOT_ANIMATION == true) {
    USBSerial.println("INTRO: vp_core");
    intro_animation();
  }
#endif
#ifdef K1_AUDIO_FREEZE_GUARD_V1
  if (esp_task_wdt_status(NULL) != ESP_OK) {
    esp_task_wdt_add(NULL);  // N2: subscribe led_task (core 1) to the TWDT
  }
#endif
#ifdef K1_EMU_FIXTURE
  k1_emu_fixture_note_render_loop();  // startup done; the replay may stage hop 0
#endif
  while (true) {
#ifdef K1_AUDIO_FREEZE_GUARD_V1
    esp_task_wdt_reset();  // N2: feed the render-task watchdog each frame
#endif
#ifdef K1_LED_PARK_V1
    // CL-1 ack-barrier: when the flash/preset path requests a halt, park here at
    // frame-top and publish the acknowledgement BEFORE touching any PSRAM.
    // Render (and framework PSRAM) faults during a flash-write cache-disable
    // window; parking guarantees we are idle for that window. G7B compiles this
    // on shipping k1_hardware via K1_PERSIST_PARK_V1 without the effect framework.
    // Self-heal watchdog: a missed unlock_leds() (e.g. an early-return on the
    // flash path) must NEVER freeze the show. If parked far longer than any
    // legitimate flash-write window, force-resume — no LittleFS/NVS write runs
    // anywhere near this long, so the residual fault window is negligible.
    static int64_t led_park_start_us = 0;
    if (led_thread_halt == true) {
      render_thread_parked = true;
      // Stage E: a fresh acknowledgement per parked iteration (diagnostics wait
      // for it), and no 1 s self-heal while a diagnostic holds the park.
      k1_render_park_acks.fetch_add(1, std::memory_order_acq_rel);
      const int64_t park_now_us = esp_timer_get_time();
      if (led_park_start_us == 0) {
        led_park_start_us = park_now_us;
      } else if (k1_render_park_should_self_heal(park_now_us - led_park_start_us)) {  // 1 s self-heal (10 s under a diagnostic hold)
        led_thread_halt = false;  // force-resume; a stuck halt must not freeze the plate
        led_park_start_us = 0;
      }
      if (led_thread_halt == true) {
        vTaskDelay(1);
        continue;
      }
    }
    led_park_start_us = 0;
    render_thread_parked = false;
    // F1: order the store above before the halt re-check below (RISC-V may
    // otherwise let the re-check read an old value while the store waits).
    std::atomic_thread_fence(std::memory_order_seq_cst);
#endif
    if (led_thread_halt == false) {
#ifdef K1_EMU_FIXTURE
      uint32_t k1_emu_show_generation = 0;
#endif
      int64_t vp_frame_start_us = esp_timer_get_time();
      int64_t vp_render_start_us = vp_frame_start_us;
      K1_TRACE_COUNTER("vp_frame_start_us", uint32_t(vp_frame_start_us));
#ifdef K1_FE_BOARD_V1
      k1_fe_heartbeat_tick(vp_frame_start_us);  // OI-19: 1 Hz from the render task
#endif
#ifdef K1_AUDIO_FRAME_V1
      {
        K1AudioFrame vp_frame = {};
        const bool k1_af_got = k1_audio_frame_acquire(&vp_frame);
        if (k1_af_got) {
          k1_vp_bundle_begin_frame(vp_frame);
        }
#ifdef K1_EMU_FIXTURE
        // One show per published hop. A repeat of the generation already shown
        // would make the emulator and the lamp disagree once FastLED.show takes time.
        if (!k1_af_got || vp_frame.ap_generation == 0 ||
            vp_frame.ap_generation == k1_emu_fixture_shown()) {
          vTaskDelay(1);
          continue;
        }
        k1_emu_fixture_note_consumed(vp_frame);
        k1_emu_show_generation = vp_frame.ap_generation;
        // Application-time seam for functional frame timing (directors, effects
        // queue, LED_FPS dt correction). Sampled here, after the new generation
        // is accepted, while the producer is blocked in k1_emu_fixture_wait_shown():
        // it is exactly the hop-end time of this frame's hop. Perf counters keep
        // the emulator timer (vp_render_start_us).
        vp_frame_start_us = (int64_t)k1_emu_fixture_app_us();
#endif
      }
#endif
#ifdef K1_COMMAND_CHANNELS_V1
      {
        K1CmdScene scene = {};
        if (k1_cmd_scene_acquire(&scene)) {
          static uint32_t s_vp_scene_gen = 0;
          if (scene.generation != s_vp_scene_gen) {
            s_vp_scene_gen = scene.generation;
            SECONDARY_LIGHTSHOW_MODE = scene.secondary_mode;
            if (!mode_transition_queued) {
              CONFIG.LIGHTSHOW_MODE = scene.primary_mode;
            }
          }
        }
      }
#endif
#if ENABLE_VP_PERF_AUDIT
      static int64_t vp_perf_vp_stack_last_us = 0;
      if (vp_perf.running) {
        vp_perf_note_frame_start(uint32_t(vp_frame_start_us));
        if (vp_perf_vp_stack_last_us == 0 ||
            vp_frame_start_us - vp_perf_vp_stack_last_us >= 1000000LL) {
          vp_perf_note_vp_stack((uint32_t)uxTaskGetStackHighWaterMark(NULL));
          vp_perf_vp_stack_last_us = vp_frame_start_us;
        }
      } else {
        vp_perf_vp_stack_last_us = 0;
      }
#endif

      // Stage E: :identify is drawn by the render task on its own frames (the
      // serial/audio loop only posted the request). Like the motion probe below
      // it owns the frame while active: pattern into leds_16, the canonical
      // show path, then yield (no new clock reads: frame time is the seam).
      // Same two flashes as the old blocking_flash().
      if (k1_identify_render_frame((uint32_t)(vp_frame_start_us / 1000), leds_16,
                                   (uint16_t)NATIVE_RESOLUTION, CRGB16{1.00, 0.25, 0.00},
                                   CRGB16{0, 0, 0})) {
        show_leds();
        vTaskDelay(1);
        continue;
      }

#ifdef ENABLE_MOTION_PROBE
      // NON-SHIPPING: apparent-motion test harness. When armed it OWNS the frame
      // — it writes the stimulus into leds_16[] and reuses the SAME canonical
      // show path (show_leds) as the normal render, then yields. The shipping
      // visual roster is never reached while the probe is active.
      if (mp_active) {
        motion_probe_render_frame();
        show_leds();
        LED_FPS = 0.95 * LED_FPS + 0.05 * (1000000.0 / (esp_timer_get_time() - last_frame_us));
        last_frame_us = esp_timer_get_time();
        vTaskDelay(1);
        continue;
      }
#endif

#ifdef ENABLE_VP_MOTION_LAB
      // NON-SHIPPABLE: VP Motion Lab built-in preview harness. It owns the frame
      // only while armed, writes both VP buffers, sets VPAB context, then uses the
      // canonical show path. The shipping visual roster is skipped for that frame.
      if (vpml_is_active()) {
        vpml_render_frame();

        uint32_t vpml_render_elapsed_us = (uint32_t)(esp_timer_get_time() - vp_render_start_us);
        vp_render_us_last = vpml_render_elapsed_us;
        if (vpml_render_elapsed_us > vp_render_us_max) {
          vp_render_us_max = vpml_render_elapsed_us;
        }
        vp_render_us_avg = (vp_render_us_avg == 0) ? vpml_render_elapsed_us : ((vp_render_us_avg * 15) + vpml_render_elapsed_us) / 16;

        vpml_set_vpab_context();
        show_leds();
#if ENABLE_VP_PERF_AUDIT
        if (vp_perf.running) {
          vp_perf_note_frame_total(uint32_t(esp_timer_get_time() - vp_frame_start_us));
        }
#endif
        LED_FPS = 0.95 * LED_FPS + 0.05 * (1000000.0 / (esp_timer_get_time() - last_frame_us));
        last_frame_us = esp_timer_get_time();
        vTaskDelay(1);
        continue;
      }
#endif

      if (mode_transition_queued == true || noise_transition_queued == true) {
        run_transition_fade();
      }

      // Effects-queue frame-boundary engine: consumes commit requests armed by
      // the serial side, advances dip/crossfade transitions, and lands all
      // committed per-channel field swaps BEFORE channel construction — never
      // mid-frame (mode_transition_queued precedent).
      k1_effect_queue_frame_tick(uint32_t(vp_frame_start_us / 1000));

#if ENABLE_VP_PERF_AUDIT || FEATURE_TRACE_RENDER
      int64_t vp_perf_stage_start_us = 0;
#if FEATURE_TRACE_RENDER
      vp_perf_stage_start_us = esp_timer_get_time();
#else
      vp_perf_stage_start_us = vp_perf.running ? esp_timer_get_time() : 0;
#endif
#endif
      k1_prepared_render_begin_frame();
      if (k1_vp_prepared_active()) {
        /* Prepared show: no live chroma reaches colour. Both the gated chroma
         * and the pre-gate copy the palette engine reads are held at zero
         * (the pre-gate copy used to keep its last live value for the whole show). */
        memset(chromagram_smooth, 0, sizeof(chromagram_smooth));
        memset(chromagram_pregate, 0, sizeof(chromagram_pregate));
      } else {
        get_smooth_spectrogram();
        make_smooth_chromagram();
      }
#if ENABLE_VP_PERF_AUDIT
      if (vp_perf.running && vp_perf_stage_start_us != 0) {
        vp_perf_record(vp_perf.smooth, uint32_t(esp_timer_get_time() - vp_perf_stage_start_us));
      }
#endif

      // Render primary channel through the shared channel dispatcher.
      vp_render_secondary_channel = false;
#ifdef K1_FE_BOARD_V1
      k1_fe_load_colour_phase(false);
#endif
#if ENABLE_VP_PERF_AUDIT || FEATURE_TRACE_RENDER
      vp_perf_stage_start_us = 0;
#if FEATURE_TRACE_RENDER
      vp_perf_stage_start_us = esp_timer_get_time();
#else
      vp_perf_stage_start_us = vp_perf.running ? esp_timer_get_time() : 0;
#endif
#endif
#ifdef K1_AB_BENCH_V1
		      k1_ab_load_channel_phase(false, k1_vp_prepared_active());  // edge A's own colour phase
#endif
		      RenderChannelState primary_channel = make_primary_channel();
		      K1VisualHookOutput visual_hook_output = { 1.0f, 1.0f, 1.0f, false };
		      K1SmartDirectorConfig smart_director_config = k1_smart_director_config();
		      K1VisualHookConfig visual_hook_config = k1_visual_hooks_config();
		      uint8_t vpab_primary_render_mode = CONFIG.LIGHTSHOW_MODE;
#ifdef K1_EDGEMIXER_AB_DEMO
		      // BENCH-ONLY: force + cycle the EdgeMixer mode BEFORE the config read
		      // below, so vpab_edge_base_config picks up the forced config. The only
		      // later mutation (k1_visual_hooks_apply_edge_config) scales strength
		      // only, so the forced mode/spread reach k1_edgemixer_apply intact.
		      k1_edgemixer_ab_demo_tick();
#endif
		      K1EdgeMixerConfig vpab_edge_base_config = k1_edgemixer_config();
		      K1EdgeMixerConfig vpab_edge_effective_config = vpab_edge_base_config;
#ifdef K1_EFFECT_FRAMEWORK_V1
		      // P6: when the K1-native beat-aware director is enabled (flag-ON,
		      // opt-in) it OWNS primary mode selection. It un-whitelists across the
		      // full enabled-mode set and, on a beat-quantised switch, arms the
		      // effects queue in XFADE style so render_queue_xfade_overlay() drives
		      // the centre-origin TransitionEngine with tempo-derived timing. The
		      // queue's frame tick (already called above) lands the swap; we render
		      // the director's current mode here. Falls through to SmartDirector /
		      // legacy when disabled (default), keeping flag-OFF byte-unchanged.
		      if (bad_director_enabled()) {
		        uint32_t bad_now_ms = uint32_t(vp_frame_start_us / 1000);
		        uint8_t bad_primary_mode = bad_director_tick(bad_now_ms);
		        vpab_primary_render_mode = bad_primary_mode;
		        RenderParams bad_pp = build_primary_render_params();
#ifdef K1_FE_BOARD_V1
		        k1_fe_publish_shift_switches(bad_pp.AUTO_COLOR_SHIFT, SECONDARY_AUTO_COLOR_SHIFT);
#endif
		        push_render_params(&bad_pp);
		        render_channel_via_framework(bad_primary_mode, primary_channel);
		        pop_render_params();
		      } else
#endif
		      if (smart_director_config.enabled || visual_hook_config.enabled) {
	        K1AudioSnapshot smart_audio = {};
	        K1OnsetBeatEvent smart_event = {};
	        {
	          K1_TRACE_SCOPE("vp_bus_read");
	          smart_audio = k1_vp_audio_snapshot_read();
	          smart_event = k1_vp_onset_beat_read();
	        }
	        uint32_t smart_now_ms = uint32_t(vp_frame_start_us / 1000);
	        K1SmartDirectorOutput smart_output = k1_smart_director_tick(smart_audio, smart_now_ms, &smart_event);
	        {
	          K1_TRACE_SCOPE("vp_visual_hooks_tick");
	          visual_hook_output = k1_visual_hooks_tick(smart_event, smart_now_ms);
	        }
        bool smart_boundary_gate_required = visual_hook_config.enabled &&
                                            !smart_director_config.director_autonomy_enabled;
        if (smart_boundary_gate_required && !visual_hook_output.confirm_switch_boundary) {
          smart_output.mode_intent.wants_switch = false;
        }
	        uint8_t smart_primary_mode = k1_mode_selection_resolve(
	          smart_output.mode_intent,
	          k1_smart_director_mode_selection_config(smart_now_ms),
	          CONFIG.LIGHTSHOW_MODE,
	          smart_now_ms
	        );
	        vpab_primary_render_mode = smart_primary_mode;
	        RenderParams pp = build_primary_render_params();
        k1_smart_director_apply_render_params(smart_output, &pp);
        k1_visual_hooks_apply_render_params(visual_hook_output, &pp);
#ifdef K1_FE_BOARD_V1
        k1_fe_publish_shift_switches(pp.AUTO_COLOR_SHIFT, SECONDARY_AUTO_COLOR_SHIFT);
#endif
        push_render_params(&pp);
#ifdef K1_EFFECT_FRAMEWORK_V1
        render_channel_via_framework(smart_primary_mode, primary_channel);
#else
        render_lightshow_for_channel(smart_primary_mode, primary_channel);
#endif
        pop_render_params();
      } else {
        RenderParams primary_params = build_primary_render_params();
#ifdef K1_FE_BOARD_V1
        k1_fe_publish_shift_switches(primary_params.AUTO_COLOR_SHIFT, SECONDARY_AUTO_COLOR_SHIFT);
#endif
        push_render_params(&primary_params);
#ifdef K1_EFFECT_FRAMEWORK_V1
        render_channel_via_framework(CONFIG.LIGHTSHOW_MODE, primary_channel);
#else
        render_lightshow_for_channel(CONFIG.LIGHTSHOW_MODE, primary_channel);
#endif
        pop_render_params();
      }

      if (!VP_FIX_PRISM_DEFAULT_OFF && CONFIG.PRISM_COUNT > 0
#ifdef K1_FE_BLOOM_PITCH_PULSE
          && !primary_channel.effect->bloom_motion.active
#endif
#ifdef K1_SB320_BLOOM_V1
          && !k1_sb320_active[0]  // 3.2.0 Bloom applies its own prism before its mirror
#endif
         ) {
        apply_prism_effect(CONFIG.PRISM_COUNT, 0.25);
      }

      // Effects-queue crossfade: blend the incoming primary state over the
      // outgoing frame while a primary crossfade is active (no-op otherwise).
      render_queue_xfade_overlay(false);

      if (CONFIG.BULB_OPACITY > 0.00) {
        render_bulb_cover();
      }
#if ENABLE_VP_PERF_AUDIT
      if (vp_perf.running && vp_perf_stage_start_us != 0) {
        vp_perf_record(vp_perf.primary_render, uint32_t(esp_timer_get_time() - vp_perf_stage_start_us));
      }
#endif
#if FEATURE_TRACE_RENDER
      K1_TRACE_COUNTER("vp_primary_render_us", uint32_t(esp_timer_get_time() - vp_perf_stage_start_us));
#endif
      
      // Render secondary channel with its own state and restore primary runtime afterwards.
      const bool vp_secondary_on = ENABLE_SECONDARY_LEDS;  // read once: the upper-edge pass below needs the same answer
      if (vp_secondary_on) {
#if ENABLE_VP_PERF_AUDIT || FEATURE_TRACE_RENDER
        int64_t vp_perf_secondary_start_us = 0;
#if FEATURE_TRACE_RENDER
        vp_perf_secondary_start_us = esp_timer_get_time();
#else
        vp_perf_secondary_start_us = vp_perf.running ? esp_timer_get_time() : 0;
#endif
#endif
        RenderRuntimeSnapshot render_snapshot;
        RenderChannelState secondary_channel;
        RenderParams sp;

        {
          K1_TRACE_SCOPE("vp_secondary_snapshot");
          render_snapshot = capture_render_runtime();
          memcpy(leds_16_primary_snapshot, leds_16, sizeof(CRGB16) * NATIVE_RESOLUTION);
#ifdef K1_AB_BENCH_V1
          // Edge B's own colour phase; restore_render_runtime() puts A's back.
          k1_ab_load_channel_phase(true, k1_vp_prepared_active());
#endif
        }

        {
          K1_TRACE_SCOPE("vp_secondary_effect");
          secondary_channel = make_secondary_channel();
          // RenderParams core: secondary render reads its params through the
          // params stack instead of mutating global CONFIG. The modes pull the
          // 9 SECONDARY_* overrides (and primary values for everything else) from
          // active_render_params().
#ifdef K1_FE_BOARD_V1
          k1_fe_load_colour_phase(true);
#endif
          sp = build_secondary_render_params();
          push_render_params(&sp);
          vp_render_secondary_channel = true;
          // The lower edge's force-hue state from its own chroma (decision 2,
          // 2026-11-24); restore_render_runtime() puts the primary's back after the pass.
          chromatic_mode = SECONDARY_CHROMA >= 0.95f;
          chroma_val = chromatic_mode ? SQ15x16(1.0f) : SQ15x16(SECONDARY_CHROMA * 1.05263157f);
#ifdef K1_EFFECT_FRAMEWORK_V1
          render_channel_via_framework(SECONDARY_LIGHTSHOW_MODE, secondary_channel);
#else
          render_lightshow_for_channel(SECONDARY_LIGHTSHOW_MODE, secondary_channel);
#endif

          if (!VP_FIX_PRISM_DEFAULT_OFF && SECONDARY_PRISM_COUNT > 0
#ifdef K1_FE_BLOOM_PITCH_PULSE
          && !secondary_channel.effect->bloom_motion.active
#endif
#ifdef K1_SB320_BLOOM_V1
          && !k1_sb320_active[1]  // 3.2.0 Bloom applies its own prism before its mirror
#endif
         ) {
            // The lower edge's prism uses its own saturation (decision 2, 2026-11-24).
            apply_prism_effect(SECONDARY_PRISM_COUNT, 0.25, SECONDARY_SATURATION);
          }

          // Effects-queue crossfade: blend the incoming secondary state over
          // the outgoing frame while a secondary crossfade is active.
          render_queue_xfade_overlay(true);
#ifdef K1_AB_BENCH_V1
          // Edge B's own Bulb (edge A keeps CONFIG.BULB_OPACITY, applied above).
          if (SECONDARY_BULB_OPACITY > 0.0f) {
            k1_ab_render_bulb_cover(SECONDARY_BULB_OPACITY);
          }
#endif
        }

        {
	          K1_TRACE_SCOPE("vp_secondary_store_clip");
	          store_render_channel_output(secondary_channel);
	          K1EdgeMixerConfig edge_config = vpab_edge_base_config;
	          if (edge_config.enabled) {
	            edge_config = k1_visual_hooks_apply_edge_config(visual_hook_output, edge_config);
	            vpab_edge_effective_config = edge_config;
	            k1_edgemixer_apply(leds_16_secondary, NATIVE_RESOLUTION, edge_config);
	          }
          clip_led_values(leds_16_secondary); // Clip the secondary buffer values
        }

        {
          K1_TRACE_SCOPE("vp_secondary_restore");
          pop_render_params();
          memcpy(leds_16, leds_16_primary_snapshot, sizeof(CRGB16) * NATIVE_RESOLUTION);
          restore_render_runtime(render_snapshot);
        }

#if ENABLE_VP_PERF_AUDIT
        if (vp_perf.running && vp_perf_secondary_start_us != 0) {
          vp_perf_record(vp_perf.secondary_render, uint32_t(esp_timer_get_time() - vp_perf_secondary_start_us));
        }
#endif
#if FEATURE_TRACE_RENDER
	        K1_TRACE_COUNTER("vp_secondary_render_us", uint32_t(esp_timer_get_time() - vp_perf_secondary_start_us));
#endif
	      }

      // Symmetric dual-edge (A lane): apply the PRIMARY-edge transform to leds_16
      // (restored above when the secondary rendered) — making BOTH edges shift
      // about the 79/80 centre. Gated on the dual-edge mode (ONE_SIDED = primary
      // untouched = byte-inert default) and on the edge being enabled. NEVER
      // touches leds_16_secondary; uses the SAME frozen colour transform baked at
      // the mirrored primary angle, with the same hook strength scaling the
      // secondary got (vpab_edge_effective_config). 23 Nov 2026: moved out of the
      // secondary block so it also runs with the lower edge switched off (it used
      // to need the lower edge enabled; vp-audit D12). With the lower edge on, the
      // operations and their order are unchanged; its cost now lands in the total
      // vp_render_us frame time only, not the secondary_render bucket.
      if (!vp_secondary_on && vpab_edge_base_config.enabled) {
        vpab_edge_effective_config = k1_visual_hooks_apply_edge_config(visual_hook_output, vpab_edge_base_config);
      }
      bool k1_stm_needs_primary = false;
#ifdef K1_STM
      // STM modes modulate BOTH strips (STM_DUAL: primary <- temporal energy);
      // they run even under ONE_SIDED, so the primary transform must fire for
      // them independently of the dual-edge gate.
      k1_stm_needs_primary =
          (vpab_edge_effective_config.mode == K1_EDGE_MIXER_STM_DUAL ||
           vpab_edge_effective_config.mode == K1_EDGE_MIXER_STM_SPECTRAL_MAP);
#endif
      if (vpab_edge_effective_config.enabled &&
          (vpab_edge_effective_config.dualEdge != K1_EDGE_DUAL_ONE_SIDED ||
           k1_stm_needs_primary)) {
        K1_TRACE_SCOPE("vp_primary_edge");
        k1_edgemixer_apply_primary(leds_16, NATIVE_RESOLUTION, vpab_edge_effective_config);
        clip_led_values(leds_16);
      }

#if ENABLE_VPAB_PROBE
	      VPABRenderContext vpab_context = {
	        vpab_primary_render_mode,
	        uint8_t(CONFIG.LIGHTSHOW_MODE),
	        uint8_t(SECONDARY_LIGHTSHOW_MODE),
	        smart_director_config.enabled ? uint8_t(1) : uint8_t(0),
	        visual_hook_config.enabled ? uint8_t(1) : uint8_t(0),
	        vpab_edge_effective_config.enabled ? uint8_t(1) : uint8_t(0),
	        uint8_t(vpab_edge_effective_config.mode),
	        k1_smart_director_manual_owner_active(uint32_t(vp_frame_start_us / 1000)) ? uint8_t(1) : uint8_t(0),
	        uint16_t(constrain(vpab_edge_base_config.strength, 0.0f, 1.0f) * 1000.0f),
	        uint16_t(constrain(vpab_edge_effective_config.strength, 0.0f, 1.0f) * 1000.0f),
		        uint8_t(vpab_edge_effective_config.dualEdge),
		        (vpab_edge_effective_config.enabled &&
		         vpab_edge_effective_config.dualEdge != K1_EDGE_DUAL_ONE_SIDED) ? uint8_t(1) : uint8_t(0),
	      };
	      vpab_capture_set_render_context(vpab_context);
#endif
	      
	      uint32_t vp_render_elapsed_us = (uint32_t)(esp_timer_get_time() - vp_render_start_us);
      vp_render_us_last = vp_render_elapsed_us;
      if (vp_render_elapsed_us > vp_render_us_max) {
        vp_render_us_max = vp_render_elapsed_us;
      }
      vp_render_us_avg = (vp_render_us_avg == 0) ? vp_render_elapsed_us : ((vp_render_us_avg * 15) + vp_render_elapsed_us) / 16;

#ifdef ENABLE_FRAME_DUMP
      frame_dump_tick();   // PIO-FDUMP: sample primary render (leds_16) before display transform
#endif
#if K1_SHOW_SKIP_DISCRIMINATOR_V1
      if (k1_show_skip_until_ms == 0 || millis() >= k1_show_skip_until_ms) {
        show_leds();
      }
#else
      show_leds();
#endif
#ifdef K1_EMU_FIXTURE
      k1_emu_fixture_note_shown(k1_emu_show_generation);
#endif
#if ENABLE_VP_PERF_AUDIT
      if (vp_perf.running) {
        vp_perf_note_frame_total(uint32_t(esp_timer_get_time() - vp_frame_start_us));
      }
#endif
      
#ifdef K1_EMU_FIXTURE
      // Same seam: one frame per hop, so the measured rate is the replay rate.
      LED_FPS = 0.95 * LED_FPS + 0.05 * (1000000.0 / (double)(vp_frame_start_us - (int64_t)last_frame_us));
      last_frame_us = (uint32_t)vp_frame_start_us;
#else
      LED_FPS = 0.95 * LED_FPS + 0.05 * (1000000.0 / (esp_timer_get_time() - last_frame_us));
      last_frame_us = esp_timer_get_time();
#endif
    }
    vTaskDelay(1);
  }
}

// // Add this new function to update encoder LEDs - REMOVED
// void update_encoder_leds() {
//   // ... function body ...
// }

// External functions from other files
extern void run_sweet_spot();
extern void show_leds();
extern void stream_agc_data(uint32_t t_now); // Add declaration for AGC debug visualization
extern void stream_vp_data(uint32_t t_now);
