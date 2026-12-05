// k1_effect_queue.cpp
// ============================================================================
// Effects Queuing + Preset Slots implementation (spec 2026-06-11).
//
// Threading: see k1_effect_queue.h. Serial side writes pending/arm state and
// the commit-request flag; k1_effect_queue_frame_tick() (Core 1, frame
// boundary) is the ONLY place committed values land on the live per-channel
// fields. This copies the existing tolerated cross-core pattern
// (mode_destination -> mode_transition_queued in globals.h).
//
// Core-0 isolation: this module never touches the audio pipeline. Its only
// audio-adjacent call is k1_tempo_read(), which is documented any-core safe
// (value copy under portMUX) and is used purely to HOLD a commit until the
// next beat tick when commit_quantise=beat.
// ============================================================================

#include "k1_effect_queue.h"
#include "render_params.h"

#include <Arduino.h>
#include <math.h>
#include <string.h>
#if !defined(ESP_PLATFORM)
#include <atomic>  // host-test lock (see queue_lock)
#endif

#include <FS.h>
#include <LittleFS.h>
#include "k1_flash_guard.h"  // N1: render park around flash writes

#include "Palettes.h"   // gGradientPaletteCount (slot-load palette clamp)
#include "k1_tempo.h"   // k1_tempo_read() — any-core-safe value copy
#include "k1_persisted_repair.h"  // Stage C: non-finite repair of saved slots
#ifdef K1_EFFECT_REGISTRY_V1
#include "EffectRegistry.h" // registry_sanitize_persisted() (R2b NVS sanitiser)
#endif

// bridge_fs.h (single-TU .ino header): queue the existing delayed CONFIG save
// after a committed PRIMARY change, mirroring the hotkey behaviour.
void save_config_delayed();

// --- Dip scalars (composed with drop_cut_scale in led_utilities.h) -----------
float k1_queue_transition_scale_primary = 1.0f;
float k1_queue_transition_scale_secondary = 1.0f;

CRGB16 k1_queue_xfade_out_buf[NATIVE_RESOLUTION];

namespace {

constexpr uint8_t K1Q_PRIMARY = 0;
constexpr uint8_t K1Q_SECONDARY = 1;

inline uint8_t channel_index(bool secondary) { return secondary ? K1Q_SECONDARY : K1Q_PRIMARY; }

// --- Request hand-off (Stage D, Modernes C++ next phase, 10 Nov 2026) ----------
// Producers: the serial/hotkey loop (core 0) and the beat-aware director (render
// task, core 1). Consumer: k1_effect_queue_frame_tick() (render task).
//
// Previously both producers edited one shared pending preset in place through
// k1_queue_arm_begin()'s pointer while the render task copied it, and the
// consumer cleared the armed flags and the request flag that a producer could
// be setting again; a request could vanish or a mixed preset be applied and
// saved. Now:
//   * each producer core edits its OWN draft (the pointer arm_begin returns);
//     no other core reads or writes it;
//   * k1_queue_request_commit() publishes the caller's armed drafts, complete,
//     into one mailbox under g_queue_mux (latest wins per channel; channels
//     already waiting in the mailbox keep their request);
//   * the frame tick takes the whole mailbox and clears it in ONE locked copy,
//     then transitions/renders/persists outside the lock;
//   * seeding a new draft reads the mailbox, else the consumer-published
//     in-flight target, else the live fields (stable once no transition is
//     in flight) — under the same lock.
// The lock only guards small struct copies: no waits, allocation, logging,
// file I/O or rendering inside it.
struct ChannelDraft {
  bool armed;
  K1ChannelPreset preset;
};

struct CommitMailbox {
  bool pending;
  bool cued;               // true = honour quantise + style
  uint32_t request_ms;
  uint32_t seq;            // bumped on every publish; guards peek-then-take
  bool armed[2];
  K1ChannelPreset preset[2];
};

struct EffectiveTarget {   // consumer-published: what a channel is heading to
  bool valid;
  K1ChannelPreset preset;
};

ChannelDraft g_draft[2][2] = {};   // [producer core][channel]
CommitMailbox g_mailbox = {};
EffectiveTarget g_effective[2] = {};
uint32_t g_last_taken_seq = 0;
uint32_t g_frame_count = 0;
uint32_t g_mailbox_seq = 0;

#if defined(ARDUINO_ARCH_ESP32) && !defined(ESP_PLATFORM)
#error "k1_effect_queue: ESP_PLATFORM expected on the device build (real lock + core id)"
#endif
#if defined(ESP_PLATFORM)
portMUX_TYPE g_queue_mux = portMUX_INITIALIZER_UNLOCKED;
inline void queue_lock() { portENTER_CRITICAL(&g_queue_mux); }
inline void queue_unlock() { portEXIT_CRITICAL(&g_queue_mux); }
// Drafts are keyed by producer task, not core: the render task (beat-aware
// director) is producer 1, every other caller (serial loop) producer 0. This
// holds even in probe builds that run both on one core.
inline uint8_t producer_slot() {
  return (led_task != nullptr && xTaskGetCurrentTaskHandle() == led_task) ? 1 : 0;
}
#else
std::atomic_flag g_queue_spin = ATOMIC_FLAG_INIT;
thread_local uint8_t t_host_producer = 0;
inline void queue_lock() { while (g_queue_spin.test_and_set(std::memory_order_acquire)) {} }
inline void queue_unlock() { g_queue_spin.clear(std::memory_order_release); }
inline uint8_t producer_slot() { return t_host_producer; }
#endif

bool g_queue_mode = false;  // RAM-only; not persisted (spec §5)

// --- Transition configuration (RAM-only this slice; spec §5) ------------------
uint8_t  g_transition_style = K1_QUEUE_TRANSITION_DIP;
uint16_t g_dip_ms = K1_QUEUE_DIP_MS_DEFAULT;
uint16_t g_xfade_ms = K1_QUEUE_XFADE_MS_DEFAULT;
uint8_t  g_quantise = K1_QUEUE_QUANTISE_OFF;


// --- Per-channel transition runtime (Core 1 only) ------------------------------
enum K1QueueTransitionPhase : uint8_t {
  K1Q_IDLE = 0,
  K1Q_DIP_DOWN,  // scalar ramps 1 -> 0 (monotonic); swap at black; instant relight
  K1Q_XFADE,     // dual render + equal-power blend; scratch -> live on completion
};

struct ChannelTransition {
  K1QueueTransitionPhase phase;
  K1ChannelPreset target;
  uint32_t start_ms;
};

ChannelTransition g_transition[2] = {};

K1QueueXfadeScratch g_xfade_scratch[2];

// --- Field application helpers -------------------------------------------------

// Write the 15 fields to the live channel WITHOUT persistence side effects.
void apply_preset_fields(bool secondary, const K1ChannelPreset& p) {
  if (!secondary) {
    CONFIG.LIGHTSHOW_MODE       = p.lightshow_mode;
    CONFIG.MIRROR_ENABLED       = p.mirror_enabled;
    CONFIG.PHOTONS              = p.photons;
    CONFIG.CHROMA               = p.chroma;
    CONFIG.MOOD                 = p.mood;
    CONFIG.SATURATION           = p.saturation;
    CONFIG.PRISM_COUNT          = p.prism_count;
    CONFIG.INCANDESCENT_FILTER  = p.incandescent_filter;
    CONFIG.INCANDESCENT_MODE    = p.incandescent_mode;
    CONFIG.BASE_COAT            = p.base_coat;
    CONFIG.REVERSE_ORDER        = p.reverse_order;
    CONFIG.AUTO_COLOR_SHIFT     = p.auto_color_shift;
    CONFIG.BASE_COAT_INTENSITY  = p.base_coat_intensity;
    CONFIG.PALETTE_INDEX        = p.palette_index;
    CONFIG.PALETTE_MODE_ENABLED = p.palette_mode_enabled;
  } else {
    SECONDARY_LIGHTSHOW_MODE       = p.lightshow_mode;
    SECONDARY_MIRROR_ENABLED       = p.mirror_enabled;
    SECONDARY_PHOTONS              = p.photons;
    SECONDARY_CHROMA               = p.chroma;
    SECONDARY_MOOD                 = p.mood;
    SECONDARY_SATURATION           = p.saturation;
    SECONDARY_PRISM_COUNT          = p.prism_count;
    SECONDARY_INCANDESCENT_FILTER  = p.incandescent_filter;
    SECONDARY_INCANDESCENT_MODE    = p.incandescent_mode;
    SECONDARY_BASE_COAT            = p.base_coat;
    SECONDARY_REVERSE_ORDER        = p.reverse_order;
    SECONDARY_AUTO_COLOR_SHIFT     = p.auto_color_shift;
    SECONDARY_BASE_COAT_INTENSITY  = p.base_coat_intensity;
    SECONDARY_PALETTE_INDEX        = p.palette_index;
    SECONDARY_PALETTE_MODE_ENABLED = p.palette_mode_enabled;
  }
}

// Frame-boundary commit application: fields + persistence parity with the
// existing hotkeys (primary edits queue the delayed save; secondary edits are
// never persisted — unchanged behaviour, recon §3).
void apply_preset_live(bool secondary, const K1ChannelPreset& p) {
  apply_preset_fields(secondary, p);
  if (!secondary) {
    save_config_delayed();
  }
}

void reset_xfade_scratch(uint8_t ch) {
  memset(&g_xfade_scratch[ch], 0, sizeof(K1QueueXfadeScratch));
  // Mirror the live ChannelEffectState boot init (globals.h): everything 0
  // except vu_dot_max_level = 0.01. Effects self-heal from zeroed state
  // (last_ms==0 first-frame convention, channel_effect_state.h).
  g_xfade_scratch[ch].effect.vu_dot_max_level = SQ15x16(0.01f);
  g_xfade_scratch[ch].vu_max_level = SQ15x16(0.01f);
}

// Crossfade completion: the incoming state becomes the live channel state.
// Runs at the frame boundary (Core 1) only.
void finish_xfade_now(uint8_t ch, bool apply_fields_now) {
  ChannelTransition& tr = g_transition[ch];
  const bool secondary = (ch == K1Q_SECONDARY);
  if (apply_fields_now) {
    apply_preset_live(secondary, tr.target);
  }
  K1QueueXfadeScratch& sc = g_xfade_scratch[ch];
  if (!secondary) {
    memcpy(leds_16_prev, sc.history, sizeof(CRGB16) * NATIVE_RESOLUTION);
    waveform_fast_last_color_primary = sc.wf_fast_last_color;
    waveform_fast_peak_scaled_last_primary = sc.wf_fast_peak_scaled_last;
    waveform_fast_shift_accum_primary = sc.wf_fast_shift_accum;
    waveform_fast_last_frame_ms_primary = sc.wf_fast_last_frame_ms;
    waveform_last_color_primary = sc.wf_last_color;
    waveform_peak_scaled_last_primary = sc.wf_peak_scaled_last;
    waveform_shift_accum_primary = sc.wf_shift_accum;
    waveform_last_frame_ms_primary = sc.wf_last_frame_ms;
    waveform_hybrid_last_color_primary = sc.wf_hybrid_last_color;
    waveform_hybrid_peak_scaled_last_primary = sc.wf_hybrid_peak_scaled_last;
    waveform_hybrid_shift_accum_primary = sc.wf_hybrid_shift_accum;
    waveform_hybrid_last_frame_ms_primary = sc.wf_hybrid_last_frame_ms;
    vu_level_smooth_primary = sc.vu_level_smooth;
    vu_max_level_primary = sc.vu_max_level;
    effect_state_primary = sc.effect;
  } else {
    memcpy(leds_16_prev_secondary, sc.history, sizeof(CRGB16) * NATIVE_RESOLUTION);
    waveform_fast_last_color_secondary = sc.wf_fast_last_color;
    waveform_fast_peak_scaled_last_secondary = sc.wf_fast_peak_scaled_last;
    waveform_fast_shift_accum_secondary = sc.wf_fast_shift_accum;
    waveform_fast_last_frame_ms_secondary = sc.wf_fast_last_frame_ms;
    waveform_last_color_secondary = sc.wf_last_color;
    waveform_peak_scaled_last_secondary = sc.wf_peak_scaled_last;
    waveform_shift_accum_secondary = sc.wf_shift_accum;
    waveform_last_frame_ms_secondary = sc.wf_last_frame_ms;
    waveform_hybrid_last_color_secondary = sc.wf_hybrid_last_color;
    waveform_hybrid_peak_scaled_last_secondary = sc.wf_hybrid_peak_scaled_last;
    waveform_hybrid_shift_accum_secondary = sc.wf_hybrid_shift_accum;
    waveform_hybrid_last_frame_ms_secondary = sc.wf_hybrid_last_frame_ms;
    vu_level_smooth_secondary = sc.vu_level_smooth;
    vu_max_level_secondary = sc.vu_max_level;
    effect_state_secondary = sc.effect;
  }
  tr.phase = K1Q_IDLE;
}

// Start (or merge into) a transition for one channel.
void start_transition(uint8_t ch, const K1ChannelPreset& preset, uint32_t now_ms, bool cued) {
  ChannelTransition& tr = g_transition[ch];

  if (tr.phase == K1Q_DIP_DOWN) {
    // Latest-wins WITHOUT oscillation: keep the monotonic down-ramp and simply
    // retarget — the swap at black picks up the newest preset. (Snapping a dip
    // to its end state mid-ramp would relight and immediately re-dip = an
    // up-down flash, which the Strobe Law forbids. Documented spec deviation.)
    tr.target = preset;
    return;
  }

  if (tr.phase == K1Q_XFADE) {
    // Latest-wins (spec §1): snap the active crossfade to its end state, then
    // start the new transition.
    finish_xfade_now(ch, true);
  }

  // Queue-mode-OFF immediate changes always go through the dip (spec §1);
  // cued commits use the configured style.
  const uint8_t style = cued ? g_transition_style : (uint8_t)K1_QUEUE_TRANSITION_DIP;

  tr.target = preset;
  tr.start_ms = now_ms;
  if (style == K1_QUEUE_TRANSITION_XFADE) {
    tr.phase = K1Q_XFADE;
    reset_xfade_scratch(ch);
  } else {
    tr.phase = K1Q_DIP_DOWN;
  }
}

void advance_transition(uint8_t ch, uint32_t now_ms) {
  ChannelTransition& tr = g_transition[ch];
  float& scale = (ch == K1Q_PRIMARY) ? k1_queue_transition_scale_primary
                                     : k1_queue_transition_scale_secondary;

  switch (tr.phase) {
    case K1Q_DIP_DOWN: {
      if (scale <= 0.0f) {
        // The previous frame rendered fully dark: land the whole 15-field swap
        // at black, then relight INSTANTLY (monotonic down + instant up only).
        apply_preset_live(ch == K1Q_SECONDARY, tr.target);
        tr.phase = K1Q_IDLE;
        scale = 1.0f;  // instant relight — never ramped back up
        break;
      }
      const uint32_t elapsed = now_ms - tr.start_ms;
      const uint16_t dip_ms = (g_dip_ms > 0) ? g_dip_ms : 1;
      float s = 1.0f - (float(elapsed) / float(dip_ms));
      if (s < 0.0f) s = 0.0f;
      if (s < scale) scale = s;  // monotonic down only; no oscillation possible
      break;
    }
    case K1Q_XFADE: {
      scale = 1.0f;  // crossfade visibility is handled by the blend, not the scalar
      if (now_ms - tr.start_ms >= g_xfade_ms) {
        finish_xfade_now(ch, true);
      }
      break;
    }
    case K1Q_IDLE:
    default:
      scale = 1.0f;
      break;
  }
}

// --- Preset slot storage (RAM table + /PRESETS_V1.BIN, cal_profile pattern) ---

struct PresetSlot {
  bool valid;
  K1ChannelPreset preset;
};

PresetSlot g_slots[K1_PRESET_SLOT_COUNT] = {};
bool g_slots_loaded = false;
constexpr uint32_t pair_tag = 0x31465850; // PXF1
struct __attribute__((packed)) PairTrailer {
  uint32_t tag;
  uint8_t valid;
  K1PairExtras pairs[K1_PRESET_SLOT_COUNT / 2];
  uint32_t crc;
};
PairTrailer g_pairs{};

uint32_t pair_crc(const PairTrailer& v) {
  uint32_t crc = 0xffffffffu;
  const auto* bytes = reinterpret_cast<const uint8_t*>(&v);
  for (size_t i = 0; i < offsetof(PairTrailer,crc); ++i) {
    crc ^= bytes[i];
    for (int j = 0; j < 8; ++j) crc = (crc >> 1) ^ ((0u - (crc & 1u)) & 0xedb88320u);
  }
  return ~crc;
}
bool valid_pair_extras(const K1PairExtras& x) {
  return x.blend >= 0 && x.blend <= 1 && x.wave_speed >= 0 && x.wave_speed <= 240 &&
    x.top_contrast >= 0 && x.top_contrast <= 10 && x.bottom_contrast >= 0 && x.bottom_contrast <= 10 &&
    x.top_look <= 7 && (x.bottom_look <= 7 || x.bottom_look == 255) && x.streak <= 12 &&
    x.secondary_on <= 1 && x.mixer_on <= 1 && x.mixer_mode <= 6 && x.spread <= 60 &&
    x.rotation <= 2 && x.uniform <= 1 && x.dual <= 2;
}

// Encode fields individually to retain the existing file format (no struct padding).
struct SlotBankBytes {
  uint8_t bytes[8 + K1_PRESET_SLOT_COUNT * sizeof(PresetSlot) + sizeof(PairTrailer)];
  size_t used = 0;
};

bool write_slot_bytes(SlotBankBytes& bank, const void* data, size_t len) {
  if (len > sizeof(bank.bytes) - bank.used) return false;
  memcpy(bank.bytes + bank.used, data, len);
  bank.used += len;
  return true;
}

bool read_slot_bytes(File& file, void* data, size_t len) {
  return file.read(reinterpret_cast<uint8_t*>(data), len) == len;
}

bool write_preset_record(SlotBankBytes& file, const PresetSlot& slot) {
  const K1ChannelPreset& p = slot.preset;
  uint8_t valid = slot.valid ? 1 : 0;
  uint8_t mirror = p.mirror_enabled ? 1 : 0;
  uint8_t incand_mode = p.incandescent_mode ? 1 : 0;
  uint8_t base_coat = p.base_coat ? 1 : 0;
  uint8_t reverse = p.reverse_order ? 1 : 0;
  uint8_t auto_shift = p.auto_color_shift ? 1 : 0;
  uint8_t palette_mode = p.palette_mode_enabled ? 1 : 0;
  bool ok = true;
  ok = ok && write_slot_bytes(file, &valid, sizeof(valid));
  ok = ok && write_slot_bytes(file, &p.lightshow_mode, sizeof(p.lightshow_mode));
  ok = ok && write_slot_bytes(file, &mirror, sizeof(mirror));
  ok = ok && write_slot_bytes(file, &p.photons, sizeof(p.photons));
  ok = ok && write_slot_bytes(file, &p.chroma, sizeof(p.chroma));
  ok = ok && write_slot_bytes(file, &p.mood, sizeof(p.mood));
  ok = ok && write_slot_bytes(file, &p.saturation, sizeof(p.saturation));
  ok = ok && write_slot_bytes(file, &p.prism_count, sizeof(p.prism_count));
  ok = ok && write_slot_bytes(file, &p.incandescent_filter, sizeof(p.incandescent_filter));
  ok = ok && write_slot_bytes(file, &incand_mode, sizeof(incand_mode));
  ok = ok && write_slot_bytes(file, &base_coat, sizeof(base_coat));
  ok = ok && write_slot_bytes(file, &reverse, sizeof(reverse));
  ok = ok && write_slot_bytes(file, &auto_shift, sizeof(auto_shift));
  ok = ok && write_slot_bytes(file, &p.base_coat_intensity, sizeof(p.base_coat_intensity));
  ok = ok && write_slot_bytes(file, &p.palette_index, sizeof(p.palette_index));
  ok = ok && write_slot_bytes(file, &palette_mode, sizeof(palette_mode));
  return ok;
}

bool read_preset_record(File& file, PresetSlot& slot) {
  K1ChannelPreset p = {};
  uint8_t valid = 0, mirror = 0, incand_mode = 0, base_coat = 0;
  uint8_t reverse = 0, auto_shift = 0, palette_mode = 0;
  bool ok = true;
  ok = ok && read_slot_bytes(file, &valid, sizeof(valid));
  ok = ok && read_slot_bytes(file, &p.lightshow_mode, sizeof(p.lightshow_mode));
  ok = ok && read_slot_bytes(file, &mirror, sizeof(mirror));
  ok = ok && read_slot_bytes(file, &p.photons, sizeof(p.photons));
  ok = ok && read_slot_bytes(file, &p.chroma, sizeof(p.chroma));
  ok = ok && read_slot_bytes(file, &p.mood, sizeof(p.mood));
  ok = ok && read_slot_bytes(file, &p.saturation, sizeof(p.saturation));
  ok = ok && read_slot_bytes(file, &p.prism_count, sizeof(p.prism_count));
  ok = ok && read_slot_bytes(file, &p.incandescent_filter, sizeof(p.incandescent_filter));
  ok = ok && read_slot_bytes(file, &incand_mode, sizeof(incand_mode));
  ok = ok && read_slot_bytes(file, &base_coat, sizeof(base_coat));
  ok = ok && read_slot_bytes(file, &reverse, sizeof(reverse));
  ok = ok && read_slot_bytes(file, &auto_shift, sizeof(auto_shift));
  ok = ok && read_slot_bytes(file, &p.base_coat_intensity, sizeof(p.base_coat_intensity));
  ok = ok && read_slot_bytes(file, &p.palette_index, sizeof(p.palette_index));
  ok = ok && read_slot_bytes(file, &palette_mode, sizeof(palette_mode));
  if (!ok) {
    return false;
  }
  p.mirror_enabled = (mirror != 0);
  p.incandescent_mode = (incand_mode != 0);
  p.base_coat = (base_coat != 0);
  p.reverse_order = (reverse != 0);
  p.auto_color_shift = (auto_shift != 0);
  p.palette_mode_enabled = (palette_mode != 0);
  // Sanitize persisted values (fail-to-safe, cal_profile pattern).
#ifdef K1_EFFECT_REGISTRY_V1
  p.lightshow_mode = k1::effects::framework::registry_sanitize_persisted(p.lightshow_mode);
#else
  p.lightshow_mode = light_mode_sanitize_persisted(p.lightshow_mode);
#endif
  if (p.palette_index >= gGradientPaletteCount) {
    p.palette_index = 0;
  }
  // Stage C (10 Nov 2026): a slot saved by older firmware can hold NaN/Inf
  // (the file has no CRC; old setters admitted them). A slot has no channel at
  // load time, so a non-finite field takes the compiled primary default.
  K1ChannelPreset defaults = p;
  defaults.photons = CONFIG_DEFAULTS.PHOTONS;
  defaults.chroma = CONFIG_DEFAULTS.CHROMA;
  defaults.mood = CONFIG_DEFAULTS.MOOD;
  defaults.saturation = CONFIG_DEFAULTS.SATURATION;
  defaults.prism_count = CONFIG_DEFAULTS.PRISM_COUNT;
  defaults.incandescent_filter = CONFIG_DEFAULTS.INCANDESCENT_FILTER;
  defaults.base_coat_intensity = CONFIG_DEFAULTS.BASE_COAT_INTENSITY;
  (void)k1_preset_repair_nonfinite(p, defaults);
  slot.valid = (valid != 0);
  slot.preset = p;
  return true;
}

bool slots_write_file(uint8_t index, const PresetSlot& replacement, const PresetSlot* second = nullptr, const K1PairExtras* extras = nullptr) {
  SlotBankBytes bank{};
  uint32_t magic = K1_PRESET_SLOTS_MAGIC;
  uint16_t version = K1_PRESET_SLOTS_VERSION;
  uint16_t slot_count = K1_PRESET_SLOT_COUNT;
  bool ok = true;
  ok = ok && write_slot_bytes(bank, &magic, sizeof(magic));
  ok = ok && write_slot_bytes(bank, &version, sizeof(version));
  ok = ok && write_slot_bytes(bank, &slot_count, sizeof(slot_count));
  for (uint8_t i = 0; ok && i < K1_PRESET_SLOT_COUNT; i++) {
    ok = write_preset_record(bank, i == index ? replacement : (second && i == index + 1 ? *second : g_slots[i]));
  }
  PairTrailer next = g_pairs;
  const uint8_t pair = index / 2;
  next.tag = pair_tag;
  if (extras) {
    next.valid |= 1u << pair;
    next.pairs[pair] = *extras;
  } else {
    // A legacy single-slot edit creates a new pairing. Discard stale shared state.
    next.valid &= ~(1u << pair);
  }
  next.crc = pair_crc(next);
  if (next.valid) ok = ok && write_slot_bytes(bank,&next,sizeof(next));
  if (!ok) return false;

  K1FlashWriteGuard flash_guard;  // N1: park the render task for the whole flash write
  constexpr char temp[] = K1_PRESET_SLOTS_FILE ".tmp";
  File file = LittleFS.open(temp, FILE_WRITE);
  if (!file) return false;
  ok = file.write(bank.bytes, bank.used) == bank.used;
  file.close();

  // Arduino File::close cannot report a flush failure. Check the staged bytes
  // before replacing the last good bank in one LittleFS rename.
  if (ok) {
    File staged = LittleFS.open(temp, FILE_READ);
    ok = staged && staged.size() == bank.used;
    uint8_t chunk[64];
    for (size_t pos = 0; ok && pos < bank.used;) {
      size_t count = bank.used - pos;
      if (count > sizeof(chunk)) count = sizeof(chunk);
      ok = staged.read(chunk, count) == count &&
           memcmp(chunk, bank.bytes + pos, count) == 0;
      pos += count;
    }
    staged.close();
  }
  if (ok && LittleFS.rename(temp, K1_PRESET_SLOTS_FILE)) {
    g_pairs = next;
    return true;
  }
  LittleFS.remove(temp);
  return false;
}

bool slots_ensure_loaded() {
  if (g_slots_loaded) {
    return true;
  }

  File file = LittleFS.open(K1_PRESET_SLOTS_FILE, FILE_READ);
  if (!file) {
    if (LittleFS.exists(K1_PRESET_SLOTS_FILE)) return false;
    // The FS is mounted before the main loop. Cache the empty bank until a save.
    g_slots_loaded = true;
    return true;
  }

  uint32_t magic = 0;
  uint16_t version = 0;
  uint16_t slot_count = 0;
  bool ok = true;
  ok = ok && read_slot_bytes(file, &magic, sizeof(magic));
  ok = ok && read_slot_bytes(file, &version, sizeof(version));
  ok = ok && read_slot_bytes(file, &slot_count, sizeof(slot_count));
  if (!ok || magic != K1_PRESET_SLOTS_MAGIC ||
      version != K1_PRESET_SLOTS_VERSION ||
      slot_count != K1_PRESET_SLOT_COUNT) {
    file.close();
    return false;  // Preserve an unreadable bank.
  }
  PresetSlot loaded[K1_PRESET_SLOT_COUNT] = {};
  for (uint8_t i = 0; ok && i < K1_PRESET_SLOT_COUNT; i++) {
    ok = read_preset_record(file, loaded[i]);
  }
  PairTrailer extras{};
  if (ok && file.available()) {
    ok = read_slot_bytes(file,&extras,sizeof(extras)) && !file.available() &&
         extras.tag == pair_tag && extras.valid <= 31 && extras.crc == pair_crc(extras);
    for (unsigned k=0;ok && k<K1_PRESET_SLOT_COUNT/2;++k)
      if (extras.valid & (1u<<k)) ok = valid_pair_extras(extras.pairs[k]);
  }
  file.close();
  if (!ok) return false;
  g_pairs = extras;
  for (uint8_t i = 0; i < K1_PRESET_SLOT_COUNT; i++) {
    g_slots[i] = loaded[i];
  }
  g_slots_loaded = true;
  return true;
}

}  // namespace

// =============================================================================
// Serial-side API
// =============================================================================

bool k1_queue_mode_enabled() { return g_queue_mode; }

void k1_queue_set_mode_enabled(bool on) {
  g_queue_mode = on;
  if (!on) {
    k1_queue_disarm_all();
  }
}

void k1_queue_apply_fields(bool secondary, const K1ChannelPreset& preset) {
  apply_preset_fields(secondary, preset);
}

K1ChannelPreset k1_queue_capture_live(bool secondary) {
  K1ChannelPreset p;
  if (!secondary) {
    p.lightshow_mode       = CONFIG.LIGHTSHOW_MODE;
    p.mirror_enabled       = CONFIG.MIRROR_ENABLED;
    p.photons              = CONFIG.PHOTONS;
    p.chroma               = CONFIG.CHROMA;
    p.mood                 = CONFIG.MOOD;
    p.saturation           = CONFIG.SATURATION;
    p.prism_count          = CONFIG.PRISM_COUNT;
    p.incandescent_filter  = CONFIG.INCANDESCENT_FILTER;
    p.incandescent_mode    = CONFIG.INCANDESCENT_MODE;
    p.base_coat            = CONFIG.BASE_COAT;
    p.reverse_order        = CONFIG.REVERSE_ORDER;
    p.auto_color_shift     = CONFIG.AUTO_COLOR_SHIFT;
    p.base_coat_intensity  = CONFIG.BASE_COAT_INTENSITY;
    p.palette_index        = CONFIG.PALETTE_INDEX;
    p.palette_mode_enabled = CONFIG.PALETTE_MODE_ENABLED;
  } else {
    p.lightshow_mode       = SECONDARY_LIGHTSHOW_MODE;
    p.mirror_enabled       = SECONDARY_MIRROR_ENABLED;
    p.photons              = SECONDARY_PHOTONS;
    p.chroma               = SECONDARY_CHROMA;
    p.mood                 = SECONDARY_MOOD;
    p.saturation           = SECONDARY_SATURATION;
    p.prism_count          = SECONDARY_PRISM_COUNT;
    p.incandescent_filter  = SECONDARY_INCANDESCENT_FILTER;
    p.incandescent_mode    = SECONDARY_INCANDESCENT_MODE;
    p.base_coat            = SECONDARY_BASE_COAT;
    p.reverse_order        = SECONDARY_REVERSE_ORDER;
    p.auto_color_shift     = SECONDARY_AUTO_COLOR_SHIFT;
    p.base_coat_intensity  = SECONDARY_BASE_COAT_INTENSITY;
    p.palette_index        = SECONDARY_PALETTE_INDEX;
    p.palette_mode_enabled = SECONDARY_PALETTE_MODE_ENABLED;
  }
  return p;
}

#if !defined(ESP_PLATFORM)
void k1_queue_host_set_producer(uint8_t core) { t_host_producer = (uint8_t)(core & 1); }
#endif

K1ChannelPreset* k1_queue_arm_begin(bool secondary) {
  const uint8_t ch = channel_index(secondary);
  ChannelDraft& draft = g_draft[producer_slot()][ch];
  if (!draft.armed) {
    // Seed from the EFFECTIVE channel value so rapid stepping during an active
    // transition does not lose steps: a committed-but-untaken request first,
    // then the in-flight transition target, then the live fields.
    queue_lock();
    if (g_mailbox.pending && g_mailbox.armed[ch]) {
      draft.preset = g_mailbox.preset[ch];
    } else if (g_effective[ch].valid) {
      draft.preset = g_effective[ch].preset;
    } else {
      draft.preset = k1_queue_capture_live(secondary);
    }
    queue_unlock();
    draft.armed = true;
  }
  return &draft.preset;  // this core's private draft
}

void k1_queue_arm_preset(bool secondary, const K1ChannelPreset& preset) {
  ChannelDraft& draft = g_draft[producer_slot()][channel_index(secondary)];
  draft.preset = preset;
  draft.armed = true;
}

bool k1_queue_channel_armed(bool secondary) {
  const uint8_t ch = channel_index(secondary);
  if (g_draft[producer_slot()][ch].armed) {
    return true;
  }
  queue_lock();
  const bool waiting = g_mailbox.pending && g_mailbox.armed[ch];
  queue_unlock();
  return waiting;
}

bool k1_queue_any_armed() {
  return k1_queue_channel_armed(false) || k1_queue_channel_armed(true);
}

// Discards this core's drafts and any commit not yet taken by the render task
// (as before: disarming meant the frame tick found nothing armed).
void k1_queue_disarm_all() {
  g_draft[producer_slot()][K1Q_PRIMARY].armed = false;
  g_draft[producer_slot()][K1Q_SECONDARY].armed = false;
  queue_lock();
  g_mailbox.pending = false;
  g_mailbox.armed[K1Q_PRIMARY] = false;
  g_mailbox.armed[K1Q_SECONDARY] = false;
  queue_unlock();
}

static bool publish_armed_drafts(bool cued, uint32_t now_ms, uint8_t channel_mask) {
  ChannelDraft* drafts = g_draft[producer_slot()];
  queue_lock();
  bool published = false;
  for (uint8_t ch = 0; ch < 2; ch++) {
    if ((channel_mask & (1u << ch)) && drafts[ch].armed) {
      g_mailbox.preset[ch] = drafts[ch].preset;  // complete preset, latest wins
      g_mailbox.armed[ch] = true;
      drafts[ch].armed = false;  // the next edit re-seeds this channel
      published = true;
    }
  }
  if (published) {
    g_mailbox.cued = cued;
    g_mailbox.request_ms = now_ms;
    g_mailbox.seq = ++g_mailbox_seq;
    g_mailbox.pending = true;
  }
  queue_unlock();
  return published;
}

uint32_t k1_queue_request_pair(const K1ChannelPreset& primary, const K1ChannelPreset& secondary,
                               uint32_t now_ms) {
  // One atomic publication; preserve a prior live transition, pending commit or staged edit.
  auto* drafts = g_draft[producer_slot()];
  if (drafts[0].armed || drafts[1].armed) return 0;
  queue_lock();
  uint32_t seq = 0;
  if (!g_mailbox.pending && !g_effective[0].valid && !g_effective[1].valid) {
    g_mailbox.preset[0] = primary;
    g_mailbox.preset[1] = secondary;
    g_mailbox.armed[0] = g_mailbox.armed[1] = true;
    g_mailbox.request_ms = now_ms;
    g_mailbox.cued = false;
    if (++g_mailbox_seq == 0) ++g_mailbox_seq;
    g_mailbox.seq = seq = g_mailbox_seq;
    g_mailbox.pending = true;
  }
  queue_unlock();
  return seq;
}

uint32_t k1_queue_frame_count() {
  queue_lock();
  const uint32_t count = g_frame_count;
  queue_unlock();
  return count;
}

int k1_queue_pair_result(uint32_t sequence) {
  queue_lock();
  int result = -1;
  if (sequence && sequence == g_mailbox_seq) {
    if (g_mailbox.pending || g_effective[0].valid || g_effective[1].valid) result = 0;
    else if (g_last_taken_seq == sequence) result = 1;
  }
  queue_unlock();
  return result;
}

bool k1_queue_request_commit(bool cued, uint32_t now_ms) {
  return publish_armed_drafts(cued, now_ms, (1u << K1Q_PRIMARY) | (1u << K1Q_SECONDARY));
}

bool k1_queue_request_immediate_commit(bool secondary, uint32_t now_ms) {
  return publish_armed_drafts(false, now_ms, 1u << channel_index(secondary));
}

bool k1_queue_commit_pending() {
  queue_lock();
  const bool pending = g_mailbox.pending;
  queue_unlock();
  return pending;
}

uint8_t k1_queue_transition_style() { return g_transition_style; }

void k1_queue_set_transition_style(uint8_t style) {
  g_transition_style = (style == K1_QUEUE_TRANSITION_XFADE)
                           ? (uint8_t)K1_QUEUE_TRANSITION_XFADE
                           : (uint8_t)K1_QUEUE_TRANSITION_DIP;
}

uint16_t k1_queue_dip_ms() { return g_dip_ms; }

bool k1_queue_set_dip_ms(uint32_t ms) {
  if (ms < K1_QUEUE_DIP_MS_MIN || ms > K1_QUEUE_DIP_MS_MAX) {
    return false;
  }
  g_dip_ms = (uint16_t)ms;
  return true;
}

uint16_t k1_queue_xfade_ms() { return g_xfade_ms; }

bool k1_queue_set_xfade_ms(uint32_t ms) {
  if (ms < K1_QUEUE_XFADE_MS_MIN || ms > K1_QUEUE_XFADE_MS_MAX) {
    return false;
  }
  g_xfade_ms = (uint16_t)ms;
  return true;
}

uint8_t k1_queue_commit_quantise() { return g_quantise; }

void k1_queue_set_commit_quantise(uint8_t mode) {
  g_quantise = (mode == K1_QUEUE_QUANTISE_BEAT)
                   ? (uint8_t)K1_QUEUE_QUANTISE_BEAT
                   : (uint8_t)K1_QUEUE_QUANTISE_OFF;
}

bool k1_preset_slot_save(uint8_t slot_index, bool from_secondary) {
  if (slot_index >= K1_PRESET_SLOT_COUNT) {
    return false;
  }
  if (!slots_ensure_loaded()) return false;
  const PresetSlot replacement{true, k1_queue_capture_live(from_secondary)};
  if (!slots_write_file(slot_index, replacement)) return false;
  g_slots[slot_index] = replacement;
  g_slots_loaded = true;
  return true;
}

// Publish both saved channels in a single staged, verified bank replacement.
bool k1_preset_pair_extras(uint8_t pair, K1PairExtras* out) {
  if (!out || pair >= K1_PRESET_SLOT_COUNT / 2 || !slots_ensure_loaded() ||
      !(g_pairs.valid & (1u << pair))) return false;
  *out = g_pairs.pairs[pair];
  return true;
}
bool k1_preset_pair_save(uint8_t pair, bool top_secondary, const K1PairExtras& extras) {
  if (!valid_pair_extras(extras)) return false;
  if (pair >= K1_PRESET_SLOT_COUNT / 2 || !slots_ensure_loaded()) return false;
  const uint8_t first = pair * 2;
  queue_lock();
  if (g_mailbox.pending || g_effective[0].valid || g_effective[1].valid) {
    queue_unlock();
    return false;
  }
  const PresetSlot top{true, k1_queue_capture_live(top_secondary)};
  const PresetSlot bottom{true, k1_queue_capture_live(!top_secondary)};
  queue_unlock();
  if (!slots_write_file(first, top, &bottom, &extras)) return false;
  g_slots[first] = top;
  g_slots[first + 1] = bottom;
  g_slots_loaded = true;
  return true;
}

int k1_preset_pair_mask() {
  if (!slots_ensure_loaded()) return -1;
  unsigned mask = 0;
  for (unsigned pair = 0; pair < K1_PRESET_SLOT_COUNT / 2; ++pair)
    if (g_slots[pair*2].valid && g_slots[pair*2+1].valid) mask |= 1u << pair;
  return static_cast<int>(mask);
}

bool k1_preset_slot_get(uint8_t slot_index, K1ChannelPreset* out) {
  if (slot_index >= K1_PRESET_SLOT_COUNT || out == nullptr) {
    return false;
  }
  if (!slots_ensure_loaded()) return false;
  if (!g_slots[slot_index].valid) {
    return false;
  }
  *out = g_slots[slot_index].preset;
  return true;
}

bool k1_preset_slot_valid(uint8_t slot_index) {
  if (slot_index >= K1_PRESET_SLOT_COUNT) {
    return false;
  }
  if (!slots_ensure_loaded()) return false;
  return g_slots[slot_index].valid;
}

// =============================================================================
// Core-1 API
// =============================================================================

void k1_effect_queue_frame_tick(uint32_t now_ms) {
  // 1. Consume the commit request (with optional beat-quantise hold). Peek,
  //    decide outside the lock (k1_tempo_read takes its own lock), then take
  //    only the same request that was peeked.
  queue_lock();
  const bool pending = g_mailbox.pending;
  const bool peek_cued = g_mailbox.cued;
  const uint32_t peek_ms = g_mailbox.request_ms;
  const uint32_t peek_seq = g_mailbox.seq;
  queue_unlock();
  if (pending) {
    bool fire = true;
    if (peek_cued && g_quantise == K1_QUEUE_QUANTISE_BEAT) {
      const K1TempoEvent tempo = k1_tempo_read();
      const bool on_beat = tempo.beat_tick && tempo.locked;
      const bool timed_out = (now_ms - peek_ms) >= K1_QUEUE_QUANTISE_TIMEOUT_MS;
      fire = on_beat || timed_out;  // 2000 ms fallback: commit anyway (spec §2)
    }
    if (fire) {
      CommitMailbox taken;
      bool took = false;
      queue_lock();
      if (g_mailbox.pending && g_mailbox.seq == peek_seq) {
        g_last_taken_seq = peek_seq;
        taken = g_mailbox;  // consume-and-clear: one coherent operation
        g_mailbox.pending = false;
        g_mailbox.armed[K1Q_PRIMARY] = false;
        g_mailbox.armed[K1Q_SECONDARY] = false;
        for (uint8_t ch = 0; ch < 2; ch++) {
          if (taken.armed[ch]) {
            g_effective[ch].valid = true;  // seeds see the new target at once
            g_effective[ch].preset = taken.preset[ch];
          }
        }
        took = true;
      }
      queue_unlock();
      // A newer publish arrived after the peek: re-evaluated next frame.
      if (took) {
        // `\` commits ALL armed channels in the same frame (scene-flip support).
        for (uint8_t ch = 0; ch < 2; ch++) {
          if (taken.armed[ch]) {
            start_transition(ch, taken.preset[ch], now_ms, taken.cued);
          }
        }
      }
    }
  }

  // 2. Advance per-channel transitions (dip ramps, swaps at black, crossfade
  //    completion). All live-field writes happen here, at the frame boundary.
  advance_transition(K1Q_PRIMARY, now_ms);
  advance_transition(K1Q_SECONDARY, now_ms);

  // 3. Publish where each channel is heading. Cleared only after the fields
  //    have landed, so a producer seeds from the target, never a half-applied
  //    or crossfade-overlaid live state.
  queue_lock();
  ++g_frame_count;
  for (uint8_t ch = 0; ch < 2; ch++) {
    g_effective[ch].valid = (g_transition[ch].phase != K1Q_IDLE);
    if (g_effective[ch].valid) {
      g_effective[ch].preset = g_transition[ch].target;
    }
  }
  queue_unlock();
}

RenderParams build_xfade_render_params(const K1ChannelPreset& incoming) {
  RenderParams p = build_primary_render_params();
  p.LIGHTSHOW_MODE      = incoming.lightshow_mode;
  p.PHOTONS             = incoming.photons;
  p.CHROMA              = incoming.chroma;
  p.MOOD                = incoming.mood;
  p.SATURATION          = incoming.saturation;
  p.MIRROR_ENABLED      = incoming.mirror_enabled;
  p.AUTO_COLOR_SHIFT    = incoming.auto_color_shift;
  p.INCANDESCENT_FILTER = incoming.incandescent_filter;
  p.INCANDESCENT_MODE   = incoming.incandescent_mode;
  p.PALETTE_MODE_ENABLED = incoming.palette_mode_enabled;
  p.PALETTE_INDEX        = incoming.palette_index;
  p.xfade_incoming      = true;
  p.xfade_prism_count   = incoming.prism_count;
  return p;
}

bool k1_queue_xfade_overlay_begin(bool secondary, uint32_t now_ms,
                                  float* gain_out, float* gain_in,
                                  K1ChannelPreset* incoming) {
  const uint8_t ch = channel_index(secondary);
  ChannelTransition& tr = g_transition[ch];
  if (tr.phase != K1Q_XFADE) {
    return false;
  }
  const uint16_t xfade_ms = (g_xfade_ms > 0) ? g_xfade_ms : 1;
  float t = float(now_ms - tr.start_ms) / float(xfade_ms);
  if (t < 0.0f) t = 0.0f;
  if (t > 1.0f) t = 1.0f;
  // Equal-power blend (spec §2): sqrt ramps keep perceived energy constant.
  *gain_out = sqrtf(1.0f - t);
  *gain_in = sqrtf(t);
  *incoming = tr.target;
  return true;
}

K1QueueXfadeScratch* k1_queue_xfade_scratch(bool secondary) {
  return &g_xfade_scratch[channel_index(secondary)];
}
