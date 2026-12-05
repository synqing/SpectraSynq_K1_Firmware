// SPDX-License-Identifier: Apache-2.0
// Copyright 2025-2026 SpectraSynq
//
// k1_fe_dashboard_fe.cpp - firmware binding of the Tab5 Dashboard v1 receiver. See
// k1_fe_dashboard_fe.h for the thread contract and k1_fe_dashboard_v1.h for the protocol.
// Bench image k1_fe_s31_ws2812_enc8 only (NON-SHIPPABLE until the bench gates pass).
#include "k1_fe_board.h"

#if defined(K1_FE_DASHBOARD_V1)
#if !defined(K1_FE_S31_WS2812_V1) || !defined(K1_FE_BOARD_V1)
#error "K1_FE_DASHBOARD_V1 is the G02 FE dashboard receiver: needs K1_FE_S31_WS2812_V1 and K1_FE_BOARD_V1"
#endif

#include <Arduino.h>
#include <esp_heap_caps.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"

#ifndef USBSerial
#define USBSerial Serial
#endif

#include "k1_fe_controls_engine.h"  // shared FE setters (k1fc::apply_*, set_palette, set_photons)
#include "k1_fe_effects_apply.h"    // Bottom-edge field writes (control path; keeps the tunable registry)
#include "k1_mode_selection.h"
#include "k1_smart_director.h"
#include "k1_visual_hooks.h"
#include "k1_look.h"         // k1_look_publish[_sec], k1_look_slot[_sec] (K1_LOOK_LIB_WS2812_V1)
#include "k1_fe_dashboard_fe.h"
#include "k1_fe_dashboard_v1.h"
#include "k1_fe_effects_v1.h"
#include "k1_fe_performance_v1.h"
#include "k1_performance_streak.h"

extern bool BLE_STREAM_ENABLED;  // globals.h: :ble_stream=on adds one line per record

static_assert(NUM_MODES == k1dash::kModeIdLimit, "FE mode roster changed: reconcile with the Tab5 contract");
static_assert(sizeof(k1fc::kBright) == sizeof(k1dash::kBrightF), "brightness ladder length");
static_assert(sizeof(k1fc::kSens) == sizeof(k1dash::kSensF), "sensitivity ladder length");

namespace {

// Serial output without heap use (Print::printf falls back to malloc above 64 bytes). Main loop
// only: one static line buffer.
void dash_printf(const char* fmt, ...) __attribute__((format(printf, 1, 2)));
void dash_printf(const char* fmt, ...) {
  static char line[640];
  va_list ap;
  va_start(ap, fmt);
  const int n = vsnprintf(line, sizeof(line), fmt, ap);
  va_end(ap);
  if (n > 0) USBSerial.write(reinterpret_cast<const uint8_t*>(line), (size_t)(n < (int)sizeof(line) ? n : (int)sizeof(line) - 1));
}

constexpr unsigned kRxCapacity = 16;
constexpr unsigned kTxCapacity = 32;
constexpr unsigned kRxPerPoll = 4;          // bounded main-loop work per pass
constexpr uint32_t kPollPeriodMs = 10;      // FE state read / change detection cadence
constexpr unsigned kTxPerDrain = 16;

struct RxItem {
  k1dash::Record rec;
  uint32_t generation;
  uint8_t status;  // BF Home, BE Effects
};
struct TxItem {
  k1dash::Record rec;
  uint8_t status;
  uint32_t generation;
  uint32_t seq;
  uint32_t queued_ms;
};

bool s_ready = false;  // k1_fe_dash_init() passed
QueueHandle_t s_rx = nullptr;
StaticQueue_t s_rx_struct;
uint8_t s_rx_storage[kRxCapacity * sizeof(RxItem)];

portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;
volatile uint32_t s_link_gen = 0;      // admitted dashboard link (0 = none); radio writes, loop reads
volatile bool s_link_offer_performance = false;
volatile bool s_link_offer_fx = false;  // identity offers Effects v1 (minor >= 2, bit 3)
TxItem s_tx[kTxCapacity];
unsigned s_tx_head = 0, s_tx_count = 0;
uint32_t s_tx_seq = 0;
uint32_t s_tx_failed_gen = 0;          // radio -> loop: an ordered write failed on this generation
// Transport counters (under s_mux).
uint32_t s_rx_notify = 0, s_rx_malformed = 0, s_rx_queue_drops = 0, s_rx_stale = 0;
uint32_t s_tx_ok = 0, s_tx_fail = 0, s_tx_stale = 0, s_tx_overflow = 0, s_tx_hwm = 0;
uint32_t s_tx_latency_max_ms = 0, s_tx_latency_last_ms = 0, s_tx_coalesced = 0;
uint32_t s_down_gen = 0;  // highest generation seen going down; a later link_up at or below it is stale
uint32_t s_link_ups = 0, s_link_downs = 0;

// Main-loop-only state.
void (*s_wake_fn)() = nullptr;
// Main-loop (audio core) cadence, measured at each k1_ble_remoted_poll call: the loop also runs the
// audio pipeline, so a radio-induced stall shows here. Reset by :deck_proof=loop_reset.
uint32_t s_loop_last_us = 0, s_loop_n = 0, s_loop_max_us = 0, s_loop_over_10ms = 0, s_loop_over_20ms = 0,
         s_loop_over_50ms = 0;
uint32_t s_woken_seq = 0;
k1dash::Session s_session;
k1perf::Session s_performance;
k1fx::EffectsSession s_fx;
bool s_fx_supported = false;  // build check: top = primary and every effect setter present
uint32_t s_session_gen = 0;
bool s_overflow_lost = false;
uint32_t s_last_poll_ms = 0;
k1dash::State s_logged_state = k1dash::State::Idle;
uint32_t s_logged_snapshots = 0, s_logged_blocked_ms = 0, s_logged_blocked = 0;

// ---------------------------------------------------------------- FE access (main loop)
bool top_is_primary() { return K1_FE_CTRL_TOP_IS_PRIMARY != 0; }
bool channel_is_top(bool secondary) { return secondary ? !top_is_primary() : top_is_primary(); }

// The mode each render channel SHOWS, as committed by the render task: the director/visual-hook
// path renders k1_mode_selection's applied mode, otherwise CONFIG.LIGHTSHOW_MODE (sketch VP loop).
// Not k1fc::primary_mode_now(): its publish cache and pending request are staged values.
void fe_read(void*, k1dash::FeState* out) {
  const bool smart = k1_smart_director_config().enabled || k1_visual_hooks_config().enabled;
  out->mode[0] = smart ? k1_mode_selection_read_state().applied_mode : (uint8_t)CONFIG.LIGHTSHOW_MODE;
  out->mode[1] = (uint8_t)SECONDARY_LIGHTSHOW_MODE;
  out->palette[0] = (uint8_t)CONFIG.PALETTE_INDEX;
  out->palette[1] = (uint8_t)SECONDARY_PALETTE_INDEX;
  out->photons[0] = (float)CONFIG.PHOTONS;
  out->photons[1] = (float)SECONDARY_PHOTONS;
  out->sensitivity = (float)CONFIG.SENSITIVITY;
  out->edge_colours = (uint8_t)k1fc::edge_colours_cur();
  out->auto_colour[0] = CONFIG.AUTO_COLOR_SHIFT != 0;
  out->auto_colour[1] = SECONDARY_AUTO_COLOR_SHIFT != 0;
  out->pilot = (uint8_t)k1fc::pilot_cur();
}
bool fe_mode_enabled(void*, uint8_t m) { return m < NUM_MODES && light_mode_is_enabled(m); }
bool fe_set_mode(void*, bool secondary, uint8_t m) {
  k1fc::apply_mode(channel_is_top(secondary), m);
  return true;
}
bool fe_set_palette(void*, bool secondary, uint8_t p) {
  k1fc::set_palette(!secondary, p);
  return true;
}
bool fe_set_photons(void*, bool secondary, float v) {
  k1fc::set_photons(!secondary, v);
  return true;
}
bool fe_set_sensitivity(void*, float v) {
  k1fc::apply_sensitivity(v);
  return true;
}
bool fe_set_edge_colours(void*, uint8_t m) {
  k1fc::apply_edge_colours(m);
  return true;
}
bool fe_set_auto_colour(void*, bool primary_on, bool secondary_on) {
  const bool top_on = top_is_primary() ? primary_on : secondary_on;
  const bool bot_on = top_is_primary() ? secondary_on : primary_on;
  k1fc::apply_auto_colour((top_on ? 1 : 0) + (bot_on ? 2 : 0));
  return true;
}
bool fe_set_pilot(void*, uint8_t v) {
  k1fc::apply_pilot(v);
  return true;
}

// ---------------------------------------------------------------- Effects v1 (main loop)
// Product paths (5 Dec 2026 map of the G02 build): Look through k1_look_publish[_sec] and its
// CONFIG mirror with a delayed save (serial_typed_wrap_look); every other field is the plain
// assignment the control facade makes, minus its manual-control mark (k1_control_apply marks the
// smart director manual first, which a dashboard edit must not do). Top = primary = CONFIG, saved
// with save_config_delayed(); Bottom = SECONDARY_*, RAM-only as in every product setter.
#if defined(K1_LOOK_LIB_WS2812_V1)
constexpr bool kFxLookCompiled = true;
static_assert(K1_LOOK_WS2812_SLOT_MAX + 1 == k1fx::kLookCount, "WS2812 Look grades must be 0-7");
#else
constexpr bool kFxLookCompiled = false;
#endif
bool fx_build_supported() { return kFxLookCompiled; }

void fx_read(void*, k1fx::FxState* out) {
#if defined(K1_LOOK_LIB_WS2812_V1)
  out->look[0] = k1_look_slot;      // published (render-latched) selector
  out->look[1] = k1_look_slot_sec;  // 255 while inheriting Top
#endif
  out->mood[0] = (float)CONFIG.MOOD;
  out->mood[1] = (float)SECONDARY_MOOD;
  out->chroma[0] = (float)CONFIG.CHROMA;
  out->chroma[1] = (float)SECONDARY_CHROMA;
  out->saturation[0] = (float)CONFIG.SATURATION;
  out->saturation[1] = (float)SECONDARY_SATURATION;
  out->prism[0] = (float)CONFIG.PRISM_COUNT;
  out->prism[1] = (float)SECONDARY_PRISM_COUNT;
  out->contrast[0] = (float)CONFIG.SQUARE_ITER;
  out->contrast[1] = (float)SECONDARY_SQUARE_ITER;
  out->incandescent[0] = CONFIG.INCANDESCENT_MODE != 0;
  out->incandescent[1] = SECONDARY_INCANDESCENT_MODE != 0;
  out->reverse[0] = CONFIG.REVERSE_ORDER != 0;
  out->reverse[1] = SECONDARY_REVERSE_ORDER != 0;
}

// `arg` is the grid index for Mood/Chroma/Saturation/Prism/Contrast (validated by the session
// against the per-edge SET bounds), the selector for Look, 0/1 for the booleans.
uint8_t fx_set(void*, unsigned edge, unsigned slot, unsigned arg) {
  const bool top = edge == 0;
  switch (slot) {
    case k1fx::S_LOOK:
#if defined(K1_LOOK_LIB_WS2812_V1)
      if (top) {
        if (!k1_look_publish((uint8_t)arg)) return k1dash::RJ_FAILED;
        CONFIG.LOOK = (uint8_t)arg;
      } else {
        if (!k1_look_publish_sec((uint8_t)arg)) return k1dash::RJ_FAILED;
        CONFIG.SECONDARY_LOOK = (uint8_t)arg;
      }
      save_config_delayed();  // both Looks live in CONFIG
      return 0;
#else
      return k1dash::RJ_UNSUPPORTED;
#endif
    case k1fx::S_MOOD:
      if (top) { CONFIG.MOOD = k1fx::unit_value(arg); save_config_delayed(); } else { k1fe_fx::set_secondary_mood(k1fx::unit_value(arg)); }
      return 0;
    case k1fx::S_CHROMA:
      if (top) { CONFIG.CHROMA = k1fx::unit_value(arg); save_config_delayed(); } else { k1fe_fx::set_secondary_chroma(k1fx::unit_value(arg)); }
      return 0;
    case k1fx::S_SATURATION:
      if (top) { CONFIG.SATURATION = k1fx::unit_value(arg); save_config_delayed(); }
      else { k1fe_fx::set_secondary_saturation(k1fx::unit_value(arg)); }
      return 0;
    case k1fx::S_PRISM:
      // Master Prism override (VP_FIX_PRISM_DEFAULT_OFF) blocks the operation on both edges.
      if (VP_FIX_PRISM_DEFAULT_OFF) return k1dash::RJ_UNAVAILABLE;
      if (top) { CONFIG.PRISM_COUNT = k1fx::prism_value(arg); save_config_delayed(); }
      else { k1fe_fx::set_secondary_prism_count(k1fx::prism_value(arg)); }
      return 0;
    case k1fx::S_CONTRAST:
      if (top) { CONFIG.SQUARE_ITER = (float)arg; save_config_delayed(); } else { k1fe_fx::set_secondary_contrast((float)arg); }
      return 0;
    case k1fx::S_INCANDESCENT:
      if (top) { CONFIG.INCANDESCENT_MODE = arg != 0; save_config_delayed(); } else { SECONDARY_INCANDESCENT_MODE = arg != 0; }
      return 0;
    case k1fx::S_DIRECTION:
      if (top) { CONFIG.REVERSE_ORDER = arg != 0; save_config_delayed(); } else { k1fe_fx::set_secondary_reverse(arg != 0); }
      return 0;
    default:
      return k1dash::RJ_UNSUPPORTED;
  }
}

// Shared performance controls. Only the control loop accesses the preset bank or
// updates configuration. The radio task continues to operate its existing queues.
uint16_t performance_unit(float value) {
  if (!isfinite(value) || value <= 0) return 0;
  return value >= 1 ? 16383 : static_cast<uint16_t>(value * 16383.0f + 0.5f);
}
bool performance_bank_available = false;
bool performance_read(void*, uint16_t (&values)[4]) {
  const int pairs = performance_bank_available ? k1_preset_pair_mask() : 0;
  if (pairs < 0) return false;
  values[0] = static_cast<uint16_t>(pairs);
  values[1] = performance_unit(k1_edgemixer_config().strength);
  values[2] = performance_unit(VP_WAVEFORM_SHIFT_RATE / 240.0f);
  values[3] = performance_unit(k1_streak_length() / 12.0f);
  return true;
}
uint32_t recall_sequence = 0;
int performance_recall_result(void*) {
  k1fc::finish_pair();
  return k1_queue_pair_result(recall_sequence);
}
bool performance_apply(void*, uint8_t op, uint16_t raw) {
  if (op == 0x21) {
    auto cfg = k1_edgemixer_config();
    cfg.strength = raw / 16383.0f;
    k1_edgemixer_set_config(cfg);
    return true;
  }
  if (op == 0x22) {
    k1fe_fx::set_waveform_shift_rate((raw / 16383.0f) * 240.0f);  // control path: keeps the tunable registry
    return true;
  }
  if (op == 0x23) return k1_set_streak_length((raw * 12u + 8191u) / 16383u);
  if (raw < 1 || raw > K1_PRESET_SLOT_COUNT / 2) return false;
  const uint8_t pair = raw - 1;
  if (op == 0x25) {
    k1fc::finish_pair();
    return !k1fc::pair_seq &&
           k1_preset_pair_save(pair, !top_is_primary(), k1fc::capture_pair_extras());
  }
  if (op != 0x24) return false;
  recall_sequence = k1fc::recall_show(pair,millis());
  return recall_sequence != 0;
}

// ---------------------------------------------------------------- outbound ring
void log_record(const char* dir, const k1dash::Record& r, uint32_t generation) {
  if (!BLE_STREAM_ENABLED) return;
  dash_printf("[dash] %s op=0x%02X tag=%u val=%u gen=%lu\n", dir, (unsigned)r.op, (unsigned)r.tag,
                   (unsigned)r.value, (unsigned long)generation);
}

const uint8_t kStatusHome = k1dash::kHomeStatus, kStatusFx = k1dash::kEffectsStatus;
bool sink_emit(void* ctx, const k1dash::Record& r) {
  const uint8_t status = *static_cast<const uint8_t*>(ctx);
  bool ok = false;
  const uint32_t now = millis();
  // Coalesce an unsent reply for the same field and channel (rules and the review finding they fix:
  // k1dash::coalesce_index). Fast knob turns cannot back the ring up past its 2 s deadline, and a
  // newer value never overtakes an older record for the same field. Performance-channel answers to
  // RECALL / SAVE (fields 4 and 5) are command acknowledgements and are never merged (c8, Tab5
  // project, carried into c10).
  const bool may_coalesce = status != k1perf::status || (r.op & 0x0F) < 4;
  portENTER_CRITICAL(&s_mux);
  const auto at = [](unsigned i) -> TxItem& { return s_tx[(s_tx_head + i) % kTxCapacity]; };
  const int slot = !may_coalesce ? -1 : k1dash::coalesce_index(
      s_tx_count, r.op, r.tag, [&](unsigned i) { return at(i).rec.op; },
      [&](unsigned i) { return at(i).rec.tag; },
      [&](unsigned i) { return at(i).status == status && at(i).generation == s_session_gen; });
  if (slot >= 0) {
    TxItem& it = at((unsigned)slot);
    it.rec = r;
    it.queued_ms = now;
    ++s_tx_coalesced;
    ok = true;
  }
  if (!ok && s_tx_count < kTxCapacity) {
    TxItem& it = s_tx[(s_tx_head + s_tx_count) % kTxCapacity];
    it.rec = r;
    it.status = status;
    it.generation = s_session_gen;
    it.seq = ++s_tx_seq;
    it.queued_ms = now;
    ++s_tx_count;
    if (s_tx_count > s_tx_hwm) s_tx_hwm = s_tx_count;
    ok = true;
  } else if (!ok) {
    ++s_tx_overflow;
  }
  portEXIT_CRITICAL(&s_mux);
  if (!ok) s_overflow_lost = true;  // recovered by a fresh snapshot on the next poll
  log_record(status == kStatusFx ? "tx fx" : "tx", r, s_session_gen);
  return ok;
}
unsigned sink_space(void*) {
  portENTER_CRITICAL(&s_mux);
  const unsigned space = kTxCapacity - s_tx_count;
  portEXIT_CRITICAL(&s_mux);
  return space;
}
void tx_flush_locked() {
  s_tx_head = 0;
  s_tx_count = 0;
}

const char* field_values(char* buf, size_t n) {
  size_t at = 0;
  for (unsigned f = 0; f < k1dash::kFields && at < n; ++f) {
    const int w = snprintf(buf + at, n - at, f ? ",%u" : "%u", (unsigned)s_session.published(f));
    if (w < 0) break;
    at += (size_t)w;
  }
  return buf;
}

void log_session_changes(uint32_t now) {
  const k1dash::Counters& c = s_session.counters();
  if (s_session.state() != s_logged_state) {
    dash_printf("[dash] state %s -> %s gen=%lu\n", k1dash::state_name(s_logged_state),
                     k1dash::state_name(s_session.state()), (unsigned long)s_session_gen);
    s_logged_state = s_session.state();
  }
  if (c.snapshots != s_logged_snapshots) {
    char vals[96];
    dash_printf("[dash] snapshot id=%u values=%s gen=%lu (ready)\n", (unsigned)s_session.snapshot_id(),
                     field_values(vals, sizeof(vals)), (unsigned long)s_session_gen);
    s_logged_snapshots = c.snapshots;
  }
  if (c.snapshot_blocked != s_logged_blocked && now - s_logged_blocked_ms >= 1000) {
    k1dash::FeState fe{};
    fe_read(nullptr, &fe);
    dash_printf("[dash] snapshot held: a value is outside the Tab5 catalogue (top mode=%u bottom mode=%u "
                     "pal=%u/%u) count=%lu\n",
                     (unsigned)fe.mode[top_is_primary() ? 0 : 1], (unsigned)fe.mode[top_is_primary() ? 1 : 0],
                     (unsigned)fe.palette[0], (unsigned)fe.palette[1], (unsigned long)c.snapshot_blocked);
    s_logged_blocked = c.snapshot_blocked;
    s_logged_blocked_ms = now;
  }
}

}  // namespace

bool k1_fe_dash_init() {
  // The Tab5 0.1.10 catalogue must equal this build's, or a snapshot would carry values the Tab5
  // rejects (it then aborts staging and asks for RESYNC forever).
  bool ok = true;
  for (unsigned m = 0; m < 64; ++m) {
    const bool fe = m < NUM_MODES && light_mode_is_enabled((uint8_t)m);
    if (fe != k1dash::mode_listed(m)) {
      dash_printf("[dash] REFUSED: mode %u enabled=%d in this build, listed=%d in the Tab5 contract\n", m,
                       fe ? 1 : 0, k1dash::mode_listed(m) ? 1 : 0);
      ok = false;
    }
  }
  if (gGradientPaletteCount != k1dash::kPaletteCount) {
    dash_printf("[dash] REFUSED: %u palettes in this build, %u in the Tab5 contract\n",
                     (unsigned)gGradientPaletteCount, (unsigned)k1dash::kPaletteCount);
    ok = false;
  }
  for (unsigned i = 0; i < k1dash::kBrightN; ++i) ok = ok && k1fc::kBright[i] == k1dash::kBrightF[i];
  for (unsigned i = 0; i < k1dash::kSensN; ++i) ok = ok && k1fc::kSens[i] == k1dash::kSensF[i];
  if (!ok) {
    dash_printf("[dash] REFUSED: catalogue or ladder mismatch; BLE dashboard not started\n");
    return false;
  }
  s_rx = xQueueCreateStatic(kRxCapacity, sizeof(RxItem), s_rx_storage, &s_rx_struct);
  if (s_rx == nullptr) return false;
  k1dash::Session::Config cfg;
  cfg.top_is_primary = top_is_primary();
  k1dash::FeOps fe{};
  fe.ctx = nullptr;
  fe.read = fe_read;
  fe.mode_enabled = fe_mode_enabled;
  fe.set_mode = fe_set_mode;
  fe.set_palette = fe_set_palette;
  fe.set_photons = fe_set_photons;
  fe.set_sensitivity = fe_set_sensitivity;
  fe.set_edge_colours = fe_set_edge_colours;
  fe.set_auto_colour = fe_set_auto_colour;
  fe.set_pilot = fe_set_pilot;
  cfg.snapshot_min_space = kTxCapacity - 4;  // a snapshot burst only enters a drained queue
  k1dash::Sink sink{};
  sink.ctx = const_cast<uint8_t*>(&kStatusHome);
  sink.emit = sink_emit;
  sink.space = sink_space;
  s_session.configure(cfg, fe, sink);
  k1dash::Sink fx_sink = sink;
  fx_sink.ctx = const_cast<uint8_t*>(&kStatusFx);
  k1fx::EffectsSession::Config fx_cfg;
  fx_cfg.snapshot_min_space = kTxCapacity - 4;
  k1fx::FxOps fx_ops{};
  fx_ops.ctx = nullptr;
  fx_ops.read = fx_read;
  fx_ops.set = fx_set;
  s_fx.configure(fx_cfg, fx_ops, fx_sink);
  s_performance.configure({const_cast<uint8_t*>(&k1perf::status),performance_read,
                           performance_apply,sink_emit,sink_space,performance_recall_result});
  // Effects v1 defines top = primary engine; otherwise decline it and keep Home.
  s_fx_supported = top_is_primary() && fx_build_supported();
  s_ready = true;
  dash_printf("[dash] init ok: Dashboard v1.0 receiver, %u modes, %u palettes, top=%s\n", k1dash::kModeCount,
                   (unsigned)gGradientPaletteCount, top_is_primary() ? "primary" : "secondary");
  return true;
}

void k1_fe_dash_link_up(uint32_t generation, bool offer_effects, bool offer_performance) {
  portENTER_CRITICAL(&s_mux);
  if (generation <= s_down_gen) {  // the link already went down (review: late link_up race)
    portEXIT_CRITICAL(&s_mux);
    return;
  }
  s_link_offer_fx = offer_effects;
  s_link_offer_performance = offer_performance;
  s_link_gen = generation;
  ++s_link_ups;
  portEXIT_CRITICAL(&s_mux);
}

void k1_fe_dash_link_down(uint32_t generation) {
  portENTER_CRITICAL(&s_mux);
  if (generation > s_down_gen) s_down_gen = generation;
  if (s_link_gen != 0) ++s_link_downs;
  s_link_gen = 0;
  tx_flush_locked();
  portEXIT_CRITICAL(&s_mux);
}

void k1_fe_dash_on_notify(const uint8_t* data, size_t len, uint32_t generation) {
  k1dash::Record r{};
  uint8_t status = kStatusHome;
  bool ok = s_ready && k1dash::decode(data, len, &r, kStatusHome) && k1dash::tab5_to_s31(r);
  if (!ok && s_ready && k1dash::decode(data, len, &r, kStatusFx) &&
      (r.op == k1fx::OP_WELCOME || r.op == k1fx::OP_RESYNC_TOP || r.op == k1fx::OP_RESYNC_BOTTOM ||
       (r.op >= k1fx::OP_SET && r.op < k1fx::OP_SET + k1fx::kEdges * k1fx::kSlots))) {
    ok = true;
    status = kStatusFx;
  }
  if (!ok && s_ready && k1dash::decode(data,len,&r,k1perf::status) &&
      (r.op == 2 || r.op == 5 || (r.op >= 0x21 && r.op <= 0x25))) {
    ok = true;
    status = k1perf::status;
  }
  portENTER_CRITICAL(&s_mux);
  ++s_rx_notify;
  if (!ok) ++s_rx_malformed;
  portEXIT_CRITICAL(&s_mux);
  if (!ok) return;  // truncated, concatenated, malformed or not a Tab5 record: never reaches the FE
  const RxItem item = {r, generation, status};
  if (xQueueSend(s_rx, &item, 0) != pdTRUE) {
    portENTER_CRITICAL(&s_mux);
    ++s_rx_queue_drops;
    portEXIT_CRITICAL(&s_mux);
  }
}

unsigned k1_fe_dash_tx_drain(uint32_t generation, K1FeDashWriteFn write, void* ctx) {
  unsigned written = 0;
  for (unsigned n = 0; n < kTxPerDrain; ++n) {
    TxItem it{};
    portENTER_CRITICAL(&s_mux);
    while (s_tx_count > 0 && s_tx[s_tx_head].generation != generation) {  // stale link
      s_tx_head = (s_tx_head + 1) % kTxCapacity;
      --s_tx_count;
      ++s_tx_stale;
    }
    const bool have = s_tx_count > 0;
    if (have) it = s_tx[s_tx_head];
    portEXIT_CRITICAL(&s_mux);
    if (!have) break;
    uint8_t bytes[k1dash::kRecordBytes];
    k1dash::encode(it.rec, millis(), bytes, it.status);
    const bool ok = write(ctx, bytes, sizeof(bytes));  // one whole record per ATT write
    const uint32_t now = millis();
    portENTER_CRITICAL(&s_mux);
    if (ok) {
      if (s_tx_count > 0 && s_tx[s_tx_head].seq == it.seq) {
        s_tx_head = (s_tx_head + 1) % kTxCapacity;
        --s_tx_count;
      }
      ++s_tx_ok;
      s_tx_latency_last_ms = now - it.queued_ms;
      if (s_tx_latency_last_ms > s_tx_latency_max_ms) s_tx_latency_max_ms = s_tx_latency_last_ms;
    } else {
      // Ordered delivery is broken: discard what follows and let the session send a fresh snapshot.
      ++s_tx_fail;
      tx_flush_locked();
      s_tx_failed_gen = generation;
    }
    portEXIT_CRITICAL(&s_mux);
    if (!ok) break;
    ++written;
  }
  return written;
}

void k1_fe_dash_poll(uint32_t now) {
  if (!s_ready) return;
  {
    const uint32_t t = micros();
    if (s_loop_last_us != 0) {
      const uint32_t gap = t - s_loop_last_us;
      ++s_loop_n;
      if (gap > s_loop_max_us) s_loop_max_us = gap;
      if (gap > 10000u) ++s_loop_over_10ms;
      if (gap > 20000u) ++s_loop_over_20ms;
      if (gap > 50000u) ++s_loop_over_50ms;
    }
    s_loop_last_us = t;
  }
  portENTER_CRITICAL(&s_mux);
  const uint32_t link = s_link_gen;
  const bool offer_fx = s_link_offer_fx;
  const bool offer_perf = s_link_offer_performance;
  const uint32_t failed = s_tx_failed_gen;
  s_tx_failed_gen = 0;
  portEXIT_CRITICAL(&s_mux);

  if (link != s_session_gen) {
    if (s_session_gen != 0) {
      dash_printf("[dash] link down gen=%lu\n", (unsigned long)s_session_gen);
      s_session.end();
      s_fx.end();
      s_performance.begin(0);
    }
    s_session_gen = link;
    s_overflow_lost = false;
    portENTER_CRITICAL(&s_mux);
    tx_flush_locked();
    portEXIT_CRITICAL(&s_mux);
    if (link != 0) {
      dash_printf("[dash] link up gen=%lu -> HELLO v1.0\n", (unsigned long)link);
      s_session.begin(link, now);
      const bool fx = offer_fx && s_fx_supported;
      s_fx.begin(link, now, fx);
      performance_bank_available = offer_perf && k1_preset_pair_mask() >= 0;
      uint8_t perf_mask = 0;
      if (offer_perf) perf_mask = 6 | (performance_bank_available ? 1 : 0) | (k1_streak_available() ? 8 : 0);
      s_performance.begin(perf_mask);
      dash_printf("[dash] effects v1 %s (identity offers=%d, build supports=%d)\n", fx ? "offered -> HELLO" : "declined",
                       offer_fx ? 1 : 0, s_fx_supported ? 1 : 0);
    }
    log_session_changes(now);
  }

  bool input = false;
  RxItem item{};
  for (unsigned i = 0; i < kRxPerPoll && s_rx && xQueueReceive(s_rx, &item, 0) == pdTRUE; ++i) {
    if (item.generation != s_session_gen || s_session_gen == 0) {
      portENTER_CRITICAL(&s_mux);
      ++s_rx_stale;
      portEXIT_CRITICAL(&s_mux);
      continue;
    }
    log_record(item.status == kStatusFx ? "rx fx" : "rx", item.rec, item.generation);
    if (item.status == k1perf::status) s_performance.record(item.rec);
    else if (item.status == kStatusFx) s_fx.on_record(item.rec, now);
    else s_session.on_record(item.rec, now);
    input = true;
  }
  if (s_session_gen != 0 && (failed == s_session_gen || s_overflow_lost)) {
    s_overflow_lost = false;
    dash_printf("[dash] ordered delivery lost -> fresh snapshots\n");
    s_session.delivery_lost(now);
    s_fx.delivery_lost(now);
    s_performance.lost();
  }
  if (input || now - s_last_poll_ms >= kPollPeriodMs) {
    s_last_poll_ms = now;
    s_session.poll(now);
    s_fx.poll(now);
    s_performance.poll(now);
  }
  log_session_changes(now);
  portENTER_CRITICAL(&s_mux);
  const uint32_t seq = s_tx_seq;
  portEXIT_CRITICAL(&s_mux);
  if (seq != s_woken_seq) {  // new records queued this pass: wake the core-0 radio worker
    s_woken_seq = seq;
    if (s_wake_fn != nullptr) s_wake_fn();
  }
}

void k1_fe_dash_set_wake(void (*wake)()) { s_wake_fn = wake; }

void k1_fe_dash_loop_reset() {
  s_loop_last_us = 0;
  s_loop_n = s_loop_max_us = s_loop_over_10ms = s_loop_over_20ms = s_loop_over_50ms = 0;
}

void k1_fe_dash_status() {
  portENTER_CRITICAL(&s_mux);
  const uint32_t link = s_link_gen, rx_notify = s_rx_notify, rx_bad = s_rx_malformed, rx_drop = s_rx_queue_drops,
                 rx_stale = s_rx_stale, tx_ok = s_tx_ok, tx_fail = s_tx_fail, tx_stale = s_tx_stale,
                 tx_over = s_tx_overflow, tx_hwm = s_tx_hwm, tx_depth = s_tx_count, lat_max = s_tx_latency_max_ms,
                 lat_last = s_tx_latency_last_ms, ups = s_link_ups, downs = s_link_downs;
  portEXIT_CRITICAL(&s_mux);
  const k1dash::Counters& c = s_session.counters();
  char vals[96];
  k1dash::FeState fe{};
  fe_read(nullptr, &fe);
  uint16_t now_raw[k1dash::kFields] = {};
  const bool valid = s_session.read_fields(now_raw, fe);
  char cur[96];
  size_t at = 0;
  for (unsigned f = 0; f < k1dash::kFields && at < sizeof(cur); ++f) {
    const int w = snprintf(cur + at, sizeof(cur) - at, f ? ",%u" : "%u", (unsigned)now_raw[f]);
    if (w < 0) break;
    at += (size_t)w;
  }
  dash_printf("PERF_FRAME: count=%lu\n", (unsigned long)k1_queue_frame_count());
  dash_printf("DASH_STATUS: ready=%u state=%s synced=%u gen=%lu link_gen=%lu snap_id=%u sent=%s fe=%s "
                   "fe_valid=%u top=%s\n",
                   s_ready ? 1U : 0U, k1dash::state_name(s_session.state()), s_session.synced() ? 1U : 0U,
                   (unsigned long)s_session.generation(), (unsigned long)link, (unsigned)s_session.snapshot_id(),
                   field_values(vals, sizeof(vals)), cur, valid ? 1U : 0U, top_is_primary() ? "primary" : "secondary");
  dash_printf("DASH_COUNTERS: link_up=%lu link_down=%lu hello=%lu hello_retry=%lu welcome=%lu welcome_bad=%lu "
                   "welcome_dup=%lu resync=%lu snapshots=%lu snap_held=%lu set=%lu applied=%lu changed=%lu "
                   "rej1=%lu rej2=%lu rej3=%lu rej4=%lu dup=%lu superseded=%lu malformed=%lu not_ready=%lu lost=%lu "
                   "mode_settle_max_ms=%lu\n",
                   (unsigned long)ups, (unsigned long)downs, (unsigned long)c.hello_sent, (unsigned long)c.hello_retries,
                   (unsigned long)c.welcome_ok, (unsigned long)c.welcome_bad, (unsigned long)c.welcome_dup,
                   (unsigned long)c.resync, (unsigned long)c.snapshots, (unsigned long)c.snapshot_blocked,
                   (unsigned long)c.set_rx, (unsigned long)c.applied, (unsigned long)c.changed,
                   (unsigned long)c.rejected[1], (unsigned long)c.rejected[2], (unsigned long)c.rejected[3],
                   (unsigned long)c.rejected[4], (unsigned long)c.duplicates, (unsigned long)c.superseded,
                   (unsigned long)c.malformed, (unsigned long)c.not_ready, (unsigned long)c.delivery_lost,
                   (unsigned long)c.mode_settle_max_ms);
  dash_printf("DASH_TRANSPORT: rx_notify=%lu rx_malformed=%lu rx_queue_drops=%lu rx_stale=%lu tx_ok=%lu "
                   "tx_fail=%lu tx_stale=%lu tx_overflow=%lu tx_coalesced=%lu tx_hwm=%lu tx_depth=%lu tx_latency_max_ms=%lu "
                   "tx_latency_last_ms=%lu heap_free=%lu heap_min=%lu internal_free=%lu\n",
                   (unsigned long)rx_notify, (unsigned long)rx_bad, (unsigned long)rx_drop, (unsigned long)rx_stale,
                   (unsigned long)tx_ok, (unsigned long)tx_fail, (unsigned long)tx_stale, (unsigned long)tx_over,
                   (unsigned long)s_tx_coalesced,
                   (unsigned long)tx_hwm, (unsigned long)tx_depth, (unsigned long)lat_max, (unsigned long)lat_last,
                   (unsigned long)esp_get_free_heap_size(), (unsigned long)esp_get_minimum_free_heap_size(),
                   (unsigned long)heap_caps_get_free_size(MALLOC_CAP_INTERNAL));
  dash_printf("DASH_LOOP: passes=%lu gap_max_us=%lu over_10ms=%lu over_20ms=%lu over_50ms=%lu core=%d\n",
              (unsigned long)s_loop_n, (unsigned long)s_loop_max_us, (unsigned long)s_loop_over_10ms,
              (unsigned long)s_loop_over_20ms, (unsigned long)s_loop_over_50ms, (int)xPortGetCoreID());
  const k1fx::Counters& f = s_fx.counters();
  k1fx::FxState fx{};
  fx_read(nullptr, &fx);
  char sent[2][64], now_fx[2][64];
  for (unsigned e = 0; e < k1fx::kEdges; ++e) {
    size_t a = 0, b = 0;
    for (unsigned sl = 0; sl < k1fx::kSlots; ++sl) {
      const int w1 = snprintf(sent[e] + a, sizeof(sent[e]) - a, sl ? ",%u" : "%u", (unsigned)s_fx.published(e, sl));
      const int w2 = snprintf(now_fx[e] + b, sizeof(now_fx[e]) - b, sl ? ",%u" : "%u", (unsigned)k1fx::field_raw(fx, e, sl));
      if (w1 > 0) a += (size_t)w1;
      if (w2 > 0) b += (size_t)w2;
    }
  }
  dash_printf("FX_STATUS: supported=%u declined=%u state=%s top_synced=%u bottom_synced=%u top_snap=%u bottom_snap=%u "
                   "top_sent=%s top_fe=%s bottom_sent=%s bottom_fe=%s\n",
                   s_fx_supported ? 1U : 0U, s_fx.declined() ? 1U : 0U, k1dash::state_name(s_fx.state()),
                   s_fx.synced(0) ? 1U : 0U, s_fx.synced(1) ? 1U : 0U, (unsigned)s_fx.snapshot_id(0),
                   (unsigned)s_fx.snapshot_id(1), sent[0], now_fx[0], sent[1], now_fx[1]);
  dash_printf("FX_COUNTERS: hello=%lu hello_retry=%lu welcome=%lu welcome_bad=%lu resync_top=%lu resync_bottom=%lu "
                   "snap_top=%lu snap_bottom=%lu snap_held=%lu set=%lu applied=%lu changed=%lu rej1=%lu rej2=%lu "
                   "rej3=%lu rej4=%lu dup=%lu malformed=%lu not_ready=%lu lost=%lu\n",
                   (unsigned long)f.hello_sent, (unsigned long)f.hello_retries, (unsigned long)f.welcome_ok,
                   (unsigned long)f.welcome_bad, (unsigned long)f.resync[0], (unsigned long)f.resync[1],
                   (unsigned long)f.snapshots[0], (unsigned long)f.snapshots[1], (unsigned long)f.snapshot_blocked,
                   (unsigned long)f.set_rx, (unsigned long)f.applied, (unsigned long)f.changed,
                   (unsigned long)f.rejected[1], (unsigned long)f.rejected[2], (unsigned long)f.rejected[3],
                   (unsigned long)f.rejected[4], (unsigned long)f.duplicates, (unsigned long)f.malformed,
                   (unsigned long)f.not_ready, (unsigned long)f.delivery_lost);
}

#endif  // K1_FE_DASHBOARD_V1
