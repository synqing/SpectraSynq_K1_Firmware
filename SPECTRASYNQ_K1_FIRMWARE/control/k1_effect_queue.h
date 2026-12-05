#pragma once

// k1_effect_queue.h
// ============================================================================
// Effects Queuing + Preset Slots (Captain-approved spec 2026-06-11,
// _scratch/effects-queue/01-spec.md).
//
// THREADING CONTRACT (mirrors the mode_transition_queued precedent):
//   - The serial/hotkey side (AP loop core) ONLY writes pending/arm state,
//     transition config and the commit-request flag. It NEVER touches the live
//     per-channel fields for queued operations.
//   - Core 1 (render task) applies committed state at the frame boundary via
//     k1_effect_queue_frame_tick(), called before channel construction in
//     led_thread(). Mode/palette/field swaps never happen mid-frame.
//   - Preset-slot file IO (LittleFS) runs on the serial/loop core only; the
//     render task reads RAM state exclusively.
//
// TRANSITIONS:
//   - DIP (default): per-channel scalar ramps 1 -> 0 over dip_ms, the full
//     15-field swap lands at black, INSTANT relight (drop-cut aesthetic).
//     The scalar COMPOSES with drop_cut_scale by multiplication at the same
//     application points (apply_brightness / apply_brightness_secondary in
//     led_utilities.h) — it never replaces or reorders existing factors.
//     Monotonic down + instant up only: strobe-safe by construction.
//   - CROSSFADE: the fading channel renders twice (outgoing live state +
//     incoming state on a dedicated static TRANSITION SCRATCH block), blended
//     equal-power (sqrt ramps) over xfade_ms. On completion the scratch state
//     is copied into the live channel block at the frame boundary.
// ============================================================================

#include <stdint.h>
#include <stddef.h>

#include "globals.h"  // CRGB16, ChannelEffectState, CONFIG, SECONDARY_*, NATIVE_RESOLUTION

// --- Transition styles / commit quantise -------------------------------------
#define K1_QUEUE_TRANSITION_DIP 0
#define K1_QUEUE_TRANSITION_XFADE 1

#define K1_QUEUE_QUANTISE_OFF 0
#define K1_QUEUE_QUANTISE_BEAT 1

// SNAPPY defaults (spec §2); serial-tunable within the spec ranges.
#define K1_QUEUE_DIP_MS_DEFAULT 120U
#define K1_QUEUE_DIP_MS_MIN 60U
#define K1_QUEUE_DIP_MS_MAX 1000U
#define K1_QUEUE_XFADE_MS_DEFAULT 400U
#define K1_QUEUE_XFADE_MS_MIN 100U
#define K1_QUEUE_XFADE_MS_MAX 3000U
#define K1_QUEUE_QUANTISE_TIMEOUT_MS 2000U

// --- Preset slot file constants (spec §3, cal_profile.bin pattern) -----------
#define K1_PRESET_SLOTS_FILE "/PRESETS_V1.BIN"
#define K1_PRESET_SLOTS_MAGIC 0x53504253UL  // 'SBPS' little-endian
#define K1_PRESET_SLOTS_VERSION 1U
#define K1_PRESET_SLOT_COUNT 10

// --- The 15 per-channel visual fields (recon §1 list; NO audio/cal fields) ---
struct K1ChannelPreset {
  uint8_t lightshow_mode;       //  1 CONFIG.LIGHTSHOW_MODE      / SECONDARY_LIGHTSHOW_MODE
  bool    mirror_enabled;       //  2 CONFIG.MIRROR_ENABLED      / SECONDARY_MIRROR_ENABLED
  float   photons;              //  3 CONFIG.PHOTONS             / SECONDARY_PHOTONS
  float   chroma;               //  4 CONFIG.CHROMA              / SECONDARY_CHROMA
  float   mood;                 //  5 CONFIG.MOOD                / SECONDARY_MOOD
  float   saturation;           //  6 CONFIG.SATURATION          / SECONDARY_SATURATION
  float   prism_count;          //  7 CONFIG.PRISM_COUNT         / SECONDARY_PRISM_COUNT
  float   incandescent_filter;  //  8 CONFIG.INCANDESCENT_FILTER / SECONDARY_INCANDESCENT_FILTER
  bool    incandescent_mode;    //  9 CONFIG.INCANDESCENT_MODE   / SECONDARY_INCANDESCENT_MODE
  bool    base_coat;            // 10 CONFIG.BASE_COAT           / SECONDARY_BASE_COAT
  bool    reverse_order;        // 11 CONFIG.REVERSE_ORDER       / SECONDARY_REVERSE_ORDER
  bool    auto_color_shift;     // 12 CONFIG.AUTO_COLOR_SHIFT    / SECONDARY_AUTO_COLOR_SHIFT
  float   base_coat_intensity;  // 13 CONFIG.BASE_COAT_INTENSITY / SECONDARY_BASE_COAT_INTENSITY
  uint8_t palette_index;        // 14 CONFIG.PALETTE_INDEX       / SECONDARY_PALETTE_INDEX
  bool    palette_mode_enabled; // 15 CONFIG.PALETTE_MODE_ENABLED/ SECONDARY_PALETTE_MODE_ENABLED
};

// --- Crossfade TRANSITION SCRATCH block ---------------------------------------
// The incoming effect during a crossfade renders on this dedicated per-channel
// state (never the live block). One instance per channel so a `\` scene-flip
// (both channels committed in the same frame) can crossfade both at once.
struct K1QueueXfadeScratch {
  CRGB16   history[NATIVE_RESOLUTION];  // incoming channel history buffer
  CRGB16   wf_fast_last_color;
  float    wf_fast_peak_scaled_last;
  float    wf_fast_shift_accum;
  uint32_t wf_fast_last_frame_ms;
  CRGB16   wf_last_color;
  float    wf_peak_scaled_last;
  float    wf_shift_accum;
  uint32_t wf_last_frame_ms;
  CRGB16   wf_hybrid_last_color;
  float    wf_hybrid_peak_scaled_last;
  float    wf_hybrid_shift_accum;
  uint32_t wf_hybrid_last_frame_ms;
  SQ15x16  vu_level_smooth;
  SQ15x16  vu_max_level;
  ChannelEffectState effect;
};

// =============================================================================
// Serial-side API (AP loop core — arms/flags only, never live-field writes)
// =============================================================================

bool k1_queue_mode_enabled();
// Toggling queue mode OFF discards any armed-but-uncommitted state.
void k1_queue_set_mode_enabled(bool on);

// Snapshot the live 15 fields of a channel (primary = CONFIG fields,
// secondary = SECONDARY_* globals).
K1ChannelPreset k1_queue_capture_live(bool secondary);

// Write the 15 fields to the live channel WITHOUT persistence side effects
// (boot restore / show-state apply). Prefer this over apply_preset_live when
// a delayed CONFIG save must not be queued.
void k1_queue_apply_fields(bool secondary, const K1ChannelPreset& preset);

// Begin/continue arming a channel: on first arm the pending struct is seeded
// from the channel's effective value (an untaken commit, else the in-flight
// transition target, else the live fields), so relative stepping starts from
// reality. Returns the CALLING CORE's private draft (Stage D, 10 Nov 2026):
// producers on different cores (serial loop, beat-aware director) never edit
// the same object, and nothing reads a draft until k1_queue_request_commit()
// publishes a complete copy of it.
K1ChannelPreset* k1_queue_arm_begin(bool secondary);
#if !defined(ESP_PLATFORM)
// Host tests only: which producer "core" the calling thread acts as (0 or 1).
void k1_queue_host_set_producer(uint8_t core);
#endif

// Overwrite the whole pending struct (slot load / slot arm).
void k1_queue_arm_preset(bool secondary, const K1ChannelPreset& preset);

bool k1_queue_channel_armed(bool secondary);
bool k1_queue_any_armed();
void k1_queue_disarm_all();

// Request a commit of ALL channels armed by the calling core. The complete
// presets are published to the render task in one locked copy; a channel
// already waiting keeps its request unless this commit replaces it (latest
// wins per channel). Published drafts are disarmed (the next edit re-seeds).
//   cued=true  ('\' hotkey / :commit): honours commit_quantise and the
//              configured transition style.
//   cued=false (queue-mode-OFF immediate path): commits on the next frame
//              boundary and always uses the DIP transition (spec §1).
// Returns false (and publishes nothing) when the caller has nothing armed.
// Policy: a committed preset is the whole 15-field preset as the producer
// last saw it — latest commit wins per channel, including fields another
// producer changed after this draft was seeded (as with any later commit).
bool k1_queue_request_commit(bool cued, uint32_t now_ms);

// Publish only this channel, leaving any draft on the other channel armed.
bool k1_queue_request_immediate_commit(bool secondary, uint32_t now_ms);
bool k1_queue_commit_pending();  // true while a commit request awaits Core 1

// Transition configuration (RAM-only this slice; CONFIG layout untouched).
uint8_t  k1_queue_transition_style();
void     k1_queue_set_transition_style(uint8_t style);
uint16_t k1_queue_dip_ms();
bool     k1_queue_set_dip_ms(uint32_t ms);     // false = out of spec range
uint16_t k1_queue_xfade_ms();
bool     k1_queue_set_xfade_ms(uint32_t ms);   // false = out of spec range
uint8_t  k1_queue_commit_quantise();
void     k1_queue_set_commit_quantise(uint8_t mode);

// --- Preset slots (file IO on the loop core only) ----------------------------
// Fixed-width, little-endian stage-C8 metadata appended after the unchanged V1
// slot records. Previous firmware reads the original slots and ignores the trailer.
struct __attribute__((packed)) K1PairExtras {
  float blend, wave_speed, top_contrast, bottom_contrast;
  uint8_t top_look, bottom_look, streak, secondary_on;
  uint8_t mixer_on, mixer_mode, spread, rotation, uniform, dual;
};
bool k1_preset_pair_save(uint8_t pair, bool top_secondary, const K1PairExtras& extras);
uint32_t k1_queue_request_pair(const K1ChannelPreset& primary, const K1ChannelPreset& secondary,
                               uint32_t now_ms);
uint32_t k1_queue_frame_count();
int k1_queue_pair_result(uint32_t sequence); // -1 superseded, 0 pending, 1 applied
bool k1_preset_pair_extras(uint8_t pair, K1PairExtras* out);
int k1_preset_pair_mask(); // -1 if the stored bank cannot be read
bool k1_preset_slot_save(uint8_t slot_index, bool from_secondary);
bool k1_preset_slot_get(uint8_t slot_index, K1ChannelPreset* out);
bool k1_preset_slot_valid(uint8_t slot_index);

// =============================================================================
// Core-1 API (render task only)
// =============================================================================

// Frame-boundary tick: consumes commit requests (with beat-quantise hold via
// k1_tempo_read() + timeout), starts transitions, advances dip scalars, lands
// dip swaps at black and finalises crossfades (scratch -> live copy).
void k1_effect_queue_frame_tick(uint32_t now_ms);

// Read the incoming preset and equal-power gains for this render pass.
// Live settings are written only at the frame-boundary commit.
bool k1_queue_xfade_overlay_begin(bool secondary, uint32_t now_ms,
                                 float* gain_out, float* gain_in,
                                 K1ChannelPreset* incoming);
K1QueueXfadeScratch* k1_queue_xfade_scratch(bool secondary);

// Shared outgoing-frame snapshot buffer for the crossfade blend. Safe to share
// between channels: the primary and secondary passes run sequentially and each
// blend completes within its own pass.
extern CRGB16 k1_queue_xfade_out_buf[NATIVE_RESOLUTION];

// Per-channel DIP transition scalar (1.0 when idle). Multiplied into the final
// brightness at the same application points as drop_cut_scale — composition by
// multiplication, never replacement.
extern float k1_queue_transition_scale_primary;
extern float k1_queue_transition_scale_secondary;
