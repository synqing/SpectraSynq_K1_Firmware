// SPDX-License-Identifier: Apache-2.0
// Copyright 2025-2026 SpectraSynq
//
// k1_fe_effects_v1.h - S31 receiver side of the Tab5 "S31 Effects v1.0" (Tab5 release 0.1.11):
// Top Effects and Bottom Effects pages, eight fields each. Wire authority: Tab5 project
// controller/contract/S31_EFFECTS_V1.md and controller/src/effects_midi.cpp. Protocol logic only
// (no Arduino, no FE globals); the firmware binding supplies FxOps, the host tests drive the
// same class against the Tab5 codec.
//
// Record: 17 bytes, MIDI channel 15 (status BE), CC115..119 - same layout as Home (k1dash::encode).
// Field index i = 8 * edge + slot (edge 0 = top = primary engine, 1 = bottom = secondary).
// HELLO/WELCOME tag 128 value 3. Per edge: BEGIN 03/06, FIELD 10+i, COMMIT 04/07 (value 255),
// RESYNC 05/08 (tag 0, value 255). SET 20+i, APPLIED 30+i (tag 0 = CHANGED), REJECT 40+i.
#pragma once

#include <math.h>
#include <stddef.h>
#include <stdint.h>

#include "k1_fe_dashboard_v1.h"

namespace k1fx {

using k1dash::Record;
constexpr unsigned kSlots = 8;
constexpr unsigned kEdges = 2;
constexpr uint16_t kEdgeMask = 255;      // all eight slots of one edge
constexpr uint16_t kPagesValue = 3;      // HELLO/WELCOME value: both pages
constexpr uint16_t kVersion = 128;       // v1.0
constexpr uint8_t kLookInherit = 255;    // bottom only: inherit Top's Look
constexpr uint8_t kLookCount = 8;        // 0 None (identity) .. 7 Crush

enum Op : uint8_t {
  OP_HELLO = 0x01,
  OP_WELCOME = 0x02,
  OP_BEGIN_TOP = 0x03,
  OP_COMMIT_TOP = 0x04,
  OP_RESYNC_TOP = 0x05,
  OP_BEGIN_BOTTOM = 0x06,
  OP_COMMIT_BOTTOM = 0x07,
  OP_RESYNC_BOTTOM = 0x08,
  OP_FIELD = 0x10,
  OP_SET = 0x20,
  OP_APPLIED = 0x30,
  OP_REJECT = 0x40,
};
enum Slot : uint8_t { S_LOOK = 0, S_MOOD, S_CHROMA, S_SATURATION, S_PRISM, S_CONTRAST, S_INCANDESCENT, S_DIRECTION };

// Grid of the continuous slots: N steps over the wire range (contract "Fields and effect ownership").
inline unsigned grid_n(unsigned slot) {
  return slot == S_PRISM ? 40u : (slot == S_CONTRAST ? 10u : 100u);
}
inline uint16_t encode_grid(unsigned j, unsigned n) {  // floor((2*j*16383 + N) / (2*N))
  return (uint16_t)((2ul * j * 16383ul + n) / (2ul * n));
}
// Highest SET grid index per edge: Top Prism 0-8 (32 quarter steps), Top Contrast 0-8; Bottom 0-10.
inline unsigned max_index(unsigned edge, unsigned slot) {
  if (slot == S_PRISM) return edge == 0 ? 32u : 40u;
  if (slot == S_CONTRAST) return edge == 0 ? 8u : 10u;
  return 100u;
}
// SET raw -> grid index for a permitted value; -1 = not an accepted target.
inline int set_index(unsigned edge, unsigned slot, unsigned raw) {
  const unsigned n = grid_n(slot);
  const unsigned j = (unsigned)((2ul * raw * n + 16383ul) / (2ul * 16383ul));  // nearest index
  if (j > max_index(edge, slot) || encode_grid(j, n) != raw) return -1;
  return (int)j;
}
// Grid index -> the exact physical float to store (contract: "use that exact physical float").
// Divided in double, then rounded once to float: under the build's -ffast-math a float j/100.0f
// becomes j*0.01f and can land one float away (0.33000001 for j=33; effects host test).
inline float unit_value(unsigned j) { return (float)((double)j / 100.0); }  // Mood/Chroma/Saturation
inline float prism_value(unsigned j) { return (float)j * 0.25f; }           // exact in binary
// Native value -> 14-bit wire, rounded half up and clamped (readback; preserves off-grid values).
inline uint16_t encode_native(double v, double full_scale) {
  const double x = floor(v * 16383.0 / full_scale + 0.5);
  if (!(x > 0.0)) return 0;
  if (x >= 16383.0) return 16383;
  return (uint16_t)x;
}

inline bool valid_observation(unsigned edge, unsigned slot, unsigned raw) {
  switch (slot) {
    case S_LOOK: return raw < kLookCount || (edge == 1 && raw == kLookInherit);
    case S_INCANDESCENT:
    case S_DIRECTION: return raw <= 1;
    default: return raw <= 16383;
  }
}

// Effects admission (contract "Compatibility and admission"): major 1, minor >= 2, base map, bit 3.
constexpr uint32_t kCapEffectsV1 = 1u << 3;
inline bool identity_offers(uint8_t major, uint8_t minor, uint32_t caps, bool map_ok) {
  return major == 1 && minor >= 2 && map_ok && (caps & kCapEffectsV1) != 0;
}

// FE state per edge (index 0 = top = primary, 1 = bottom = secondary), as stored.
struct FxState {
  uint8_t look[kEdges];  // stored selector; bottom may be 255
  float mood[kEdges];
  float chroma[kEdges];
  float saturation[kEdges];
  float prism[kEdges];   // stored PRISM_COUNT (0-10)
  float contrast[kEdges];    // stored SQUARE_ITER (0-10; product field is a float)
  bool incandescent[kEdges];
  bool reverse[kEdges];
};

struct FxOps {
  void* ctx;
  void (*read)(void* ctx, FxState* out);
  // 0 = applied; RJ_UNAVAILABLE (3) when the product blocks the operation; RJ_FAILED (4) otherwise.
  uint8_t (*set)(void* ctx, unsigned edge, unsigned slot, unsigned grid_index_or_value);
};

struct Counters {
  uint32_t hello_sent, hello_retries, welcome_ok, welcome_bad, welcome_dup, resync[kEdges], snapshots[kEdges],
      snapshot_blocked, set_rx, applied, changed, rejected[5], duplicates, malformed, not_ready, delivery_lost;
};

inline uint16_t field_raw(const FxState& s, unsigned edge, unsigned slot) {
  switch (slot) {
    case S_LOOK: return s.look[edge];
    case S_MOOD: return encode_native(s.mood[edge], 1.0);
    case S_CHROMA: return encode_native(s.chroma[edge], 1.0);
    case S_SATURATION: return encode_native(s.saturation[edge], 1.0);
    case S_PRISM: return encode_native(s.prism[edge], 10.0);
    case S_CONTRAST: return encode_native(s.contrast[edge], 10.0);
    case S_INCANDESCENT: return s.incandescent[edge] ? 1 : 0;
    default: return s.reverse[edge] ? 1 : 0;
  }
}

class EffectsSession {
 public:
  struct Config {
    uint32_t hello_retry_ms = 1000;
    uint8_t hello_attempts = 4;
    uint32_t changed_min_ms = 50;
    uint32_t applied_resend_window_ms = 500;
    unsigned changed_min_space = 4;
    unsigned snapshot_min_space = kSlots + 2;  // the binding raises this so bursts never stack
  };
  void configure(const Config& c, const FxOps& fx, const k1dash::Sink& sink) {
    cfg_ = c;
    fx_ = fx;
    sink_ = sink;
  }
  // offered = identity_offers(...) and the enclosure routes top to the primary engine.
  void begin(uint32_t generation, uint32_t now, bool offered) {
    reset_session();
    generation_ = generation;
    if (generation == 0) { state_ = k1dash::State::Idle; return; }
    if (!offered) { state_ = k1dash::State::Incompatible; declined_ = true; return; }
    state_ = k1dash::State::HelloSent;
    send_hello(now);
  }
  void end() {
    reset_session();
    generation_ = 0;
    state_ = k1dash::State::Idle;
  }
  bool declined() const { return declined_; }
  k1dash::State state() const { return state_; }
  bool synced(unsigned edge) const { return edge < kEdges && synced_[edge]; }
  uint16_t snapshot_id(unsigned edge) const { return edge < kEdges ? snap_id_[edge] : 0; }
  uint16_t published(unsigned edge, unsigned slot) const { return pub_[edge][slot]; }
  const Counters& counters() const { return c_; }

  void on_record(const Record& r, uint32_t now) {
    if (state_ == k1dash::State::Idle || declined_) return;
    if (r.op == OP_WELCOME) {
      if (state_ == k1dash::State::Open) {  // see k1dash::Session::on_welcome
        ++c_.welcome_dup;
        if (r.tag == kVersion && r.value == kPagesValue) { want_[0] = want_[1] = true; emit_snapshots(now); }
        return;
      }
      if (r.tag != kVersion || r.value != kPagesValue) {
        ++c_.welcome_bad;
        state_ = k1dash::State::Incompatible;
        return;
      }
      if (state_ != k1dash::State::HelloSent && state_ != k1dash::State::NoWelcome) { ++c_.welcome_bad; return; }
      ++c_.welcome_ok;
      state_ = k1dash::State::Open;
      want_[0] = want_[1] = true;
      emit_snapshots(now);
      return;
    }
    if (r.op == OP_RESYNC_TOP || r.op == OP_RESYNC_BOTTOM) {
      const unsigned e = r.op == OP_RESYNC_TOP ? 0 : 1;
      if (r.tag != 0 || r.value != kEdgeMask || state_ != k1dash::State::Open) { ++c_.malformed; return; }
      ++c_.resync[e];
      want_[e] = true;
      emit_snapshots(now);
      return;
    }
    if (r.op >= OP_SET && r.op < OP_SET + kEdges * kSlots) {
      on_set(r, now);
      return;
    }
    ++c_.malformed;
  }

  void poll(uint32_t now) {
    if (state_ == k1dash::State::HelloSent && now - hello_ms_ >= cfg_.hello_retry_ms) {
      if (hello_count_ < cfg_.hello_attempts) {
        ++c_.hello_retries;
        send_hello(now);
      } else {
        state_ = k1dash::State::NoWelcome;
      }
    }
    if (state_ != k1dash::State::Open) return;
    emit_snapshots(now);
    if (!synced_[0] && !synced_[1]) return;
    FxState fx{};
    fx_.read(fx_.ctx, &fx);
    report_changes(fx, now);
  }

  void delivery_lost(uint32_t now) {
    ++c_.delivery_lost;
    if (state_ == k1dash::State::HelloSent) {
      send_hello(now);
    } else if (state_ == k1dash::State::Open) {
      want_[0] = want_[1] = true;
      emit_snapshots(now);
    }
  }

 private:
  struct Outcome {
    uint16_t tag;
    uint8_t field;
    uint8_t op;
    uint16_t value;
  };
  static constexpr unsigned kOutcomeCache = 16;

  void reset_session() {
    for (unsigned e = 0; e < kEdges; ++e) {
      synced_[e] = false;
      want_[e] = false;
      snap_epoch_[e] = 0;
      last_snap_ms_[e] = 0;
      for (unsigned s = 0; s < kSlots; ++s) { pub_[e][s] = 0; changed_ms_[e][s] = 0; }
    }
    declined_ = false;
    hello_count_ = 0;
    hello_ms_ = 0;
    for (auto& o : outcomes_) o = Outcome{};
    outcome_next_ = 0;
    // Snapshot IDs keep advancing (forward half of the 14-bit cycle, as the Tab5 requires).
  }
  void send_hello(uint32_t now) {
    hello_ms_ = now;
    ++hello_count_;
    ++c_.hello_sent;
    emit({OP_HELLO, kVersion, kPagesValue});
  }
  void emit_snapshots(uint32_t now) {
    for (unsigned e = 0; e < kEdges; ++e) {
      if (!want_[e]) continue;
      if (sink_.space(sink_.ctx) < cfg_.snapshot_min_space) return;  // drained bursts only
      FxState fx{};
      fx_.read(fx_.ctx, &fx);
      uint16_t raw[kSlots];
      bool ok = true;
      for (unsigned s = 0; s < kSlots; ++s) {
        raw[s] = field_raw(fx, e, s);
        ok = ok && valid_observation(e, s, raw[s]);
      }
      if (!ok) { ++c_.snapshot_blocked; continue; }
      snap_id_[e] = (uint16_t)(snap_id_[e] >= k1dash::kMaxTag ? 1 : snap_id_[e] + 1);
      const uint8_t begin = e == 0 ? OP_BEGIN_TOP : OP_BEGIN_BOTTOM;
      const uint8_t commit = e == 0 ? OP_COMMIT_TOP : OP_COMMIT_BOTTOM;
      bool sent = emit({begin, snap_id_[e], kEdgeMask});
      for (unsigned s = 0; sent && s < kSlots; ++s) sent = emit({(uint8_t)(OP_FIELD + e * kSlots + s), snap_id_[e], raw[s]});
      sent = sent && emit({commit, snap_id_[e], kEdgeMask});
      if (!sent) return;  // the sink reported the loss; the binding calls delivery_lost()
      for (unsigned s = 0; s < kSlots; ++s) { pub_[e][s] = raw[s]; changed_ms_[e][s] = now; }
      ++snap_epoch_[e];
      ++c_.snapshots[e];
      last_snap_ms_[e] = now;
      want_[e] = false;
      synced_[e] = true;
    }
  }
  const Outcome* find_outcome(uint16_t tag) const {
    for (const auto& o : outcomes_) if (o.tag == tag) return &o;
    return nullptr;
  }
  void remember(uint16_t tag, uint8_t field, uint8_t op, uint16_t value) {
    outcomes_[outcome_next_] = Outcome{tag, field, op, value};
    outcome_next_ = (outcome_next_ + 1) % kOutcomeCache;
  }
  void reject(uint16_t tag, uint8_t field, uint8_t reason) {
    ++c_.rejected[reason < 5 ? reason : 0];
    remember(tag, field, OP_REJECT, reason);
    emit({(uint8_t)(OP_REJECT + field), tag, reason});
  }
  void on_set(const Record& r, uint32_t now) {
    const uint8_t field = (uint8_t)(r.op - OP_SET);
    const unsigned e = field / kSlots, s = field % kSlots;
    ++c_.set_rx;
    if (r.tag == 0) { ++c_.malformed; return; }
    if (const Outcome* o = find_outcome(r.tag)) {
      if (o->field == field) {
        ++c_.duplicates;
        emit({(uint8_t)(o->op + field), r.tag, o->value});
      } else {
        ++c_.malformed;
      }
      return;
    }
    if (state_ != k1dash::State::Open || !synced_[e]) {
      ++c_.not_ready;
      reject(r.tag, field, k1dash::RJ_UNAVAILABLE);
      return;
    }
    unsigned arg = 0;
    if (s == S_LOOK) {
      if (!(r.value < kLookCount || (e == 1 && r.value == kLookInherit))) { reject(r.tag, field, k1dash::RJ_INVALID); return; }
      arg = r.value;
    } else if (s == S_INCANDESCENT || s == S_DIRECTION) {
      if (r.value > 1) { reject(r.tag, field, k1dash::RJ_INVALID); return; }
      arg = r.value;
    } else {
      const int j = set_index(e, s, r.value);
      if (j < 0) { reject(r.tag, field, k1dash::RJ_INVALID); return; }
      arg = (unsigned)j;
    }
    const uint8_t rc = fx_.set(fx_.ctx, e, s, arg);
    if (rc != 0) { reject(r.tag, field, rc); return; }
    FxState fx{};
    fx_.read(fx_.ctx, &fx);
    const uint16_t value = field_raw(fx, e, s);
    ++c_.applied;
    remember(r.tag, field, OP_APPLIED, value);
    emit({(uint8_t)(OP_APPLIED + field), r.tag, value});
    if (now - last_snap_ms_[e] < cfg_.applied_resend_window_ms) {  // see k1dash::Session::emit_applied
      ++c_.changed;
      emit({(uint8_t)(OP_APPLIED + field), 0, value});
    }
    pub_[e][s] = value;
    changed_ms_[e][s] = now;
  }
  void report_changes(const FxState& fx, uint32_t now) {
    for (unsigned e = 0; e < kEdges; ++e) {
      if (!synced_[e] || want_[e]) continue;
      for (unsigned s = 0; s < kSlots; ++s) {
        const uint16_t raw = field_raw(fx, e, s);
        if (raw == pub_[e][s] || !valid_observation(e, s, raw)) continue;
        if (now - changed_ms_[e][s] < cfg_.changed_min_ms) continue;
        if (sink_.space(sink_.ctx) < cfg_.changed_min_space) return;
        if (!emit({(uint8_t)(OP_APPLIED + e * kSlots + s), 0, raw})) return;
        ++c_.changed;
        pub_[e][s] = raw;
        changed_ms_[e][s] = now;
      }
    }
  }
  bool emit(const Record& r) { return sink_.emit(sink_.ctx, r); }

  Config cfg_{};
  FxOps fx_{};
  k1dash::Sink sink_{};
  Counters c_{};
  k1dash::State state_ = k1dash::State::Idle;
  uint32_t generation_ = 0;
  bool declined_ = false;
  bool synced_[kEdges] = {};
  bool want_[kEdges] = {};
  uint8_t hello_count_ = 0;
  uint32_t hello_ms_ = 0;
  uint16_t snap_id_[kEdges] = {};
  uint16_t snap_epoch_[kEdges] = {};
  uint32_t last_snap_ms_[kEdges] = {};
  uint16_t pub_[kEdges][kSlots] = {};
  uint32_t changed_ms_[kEdges][kSlots] = {};
  Outcome outcomes_[kOutcomeCache] = {};
  unsigned outcome_next_ = 0;
};

}  // namespace k1fx
