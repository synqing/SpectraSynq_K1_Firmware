// SPDX-License-Identifier: Apache-2.0
// Copyright 2025-2026 SpectraSynq
//
// k1_fe_dashboard_v1.h - S31 receiver side of the Tab5 "S31 Dashboard v1.0" over BLE-MIDI.
//
// Wire authority: Tab5 project controller/contract/S31_DASHBOARD_V1.md (release 0.1.10) and its
// codec controller/src/dashboard_midi.cpp. This header is the receiver's protocol logic only: no
// Arduino, no NimBLE, no FE globals. The firmware binding (k1_fe_dashboard_fe.cpp) supplies the
// FE reads/writes through FeOps; the host tests drive the same Session against the Tab5 codec.
//
// Record: one ATT value of 17 bytes = five MIDI CCs on channel 16 (CC115..119), running status:
//   H T BF 73 OP  T 74 TAG_H  T 75 TAG_L  T 76 VALUE_H  T 77 VALUE_L
// Session: S31 sends HELLO -> Tab5 WELCOME -> S31 SNAP_BEGIN, 10 x SNAP_FIELD, SNAP_COMMIT ->
// Tab5 SET (nonzero tag) -> S31 APPLIED (same tag, value read back) or REJECT (reason).
// K1-local changes go out as APPLIED with tag 0 ("CHANGED"). RESYNC asks for a fresh snapshot.
#pragma once

#include <math.h>
#include <stddef.h>
#include <stdint.h>

namespace k1dash {

constexpr size_t kRecordBytes = 17;
constexpr unsigned kFields = 10;
constexpr uint16_t kMask = (1u << kFields) - 1u;  // 1023: all ten fields
constexpr uint16_t kVersion = 128;                // major 1 * 128 + minor 0
constexpr uint16_t kMaxTag = 16383;
constexpr uint16_t kMaxRaw = 16383;

enum Op : uint8_t {
  OP_HELLO = 0x01,
  OP_WELCOME = 0x02,
  OP_SNAP_BEGIN = 0x03,
  OP_SNAP_COMMIT = 0x04,
  OP_RESYNC = 0x05,
  OP_SNAP_FIELD = 0x10,  // + field
  OP_SET = 0x20,         // + field
  OP_APPLIED = 0x30,     // + field (tag 0 = CHANGED)
  OP_REJECT = 0x40,      // + field
};

// Dashboard order (Tab5 DashboardControl). Physical edge names; the session resolves them to
// the primary/secondary render channels through top_is_primary.
enum Field : uint8_t {
  F_TOP_MODE = 0,
  F_TOP_PALETTE,
  F_TOP_BRIGHTNESS,
  F_BOTTOM_MODE,
  F_BOTTOM_PALETTE,
  F_BOTTOM_BRIGHTNESS,
  F_SENSITIVITY,
  F_EDGE_COLOURS,
  F_AUTO_COLOUR,
  F_AUTO_PILOT,
};

enum Reject : uint8_t {
  RJ_UNSUPPORTED = 1,  // unsupported field
  RJ_INVALID = 2,      // invalid / out-of-range value
  RJ_UNAVAILABLE = 3,  // temporarily unavailable (no snapshot yet, superseded)
  RJ_FAILED = 4,       // application failed (e.g. mode never shown)
};

struct Record {
  uint8_t op;
  uint16_t tag;
  uint16_t value;
};

// ---------------------------------------------------------------------------------------------
// Catalogue (contract "Fields"). The firmware binding checks these against the live FE build at
// start-up (light_mode_is_enabled, gGradientPaletteCount, k1fc ladders) and refuses the
// dashboard on any mismatch, because the Tab5 rejects a snapshot holding a value it does not know.
constexpr uint8_t kModes[] = {3,  7,  8,  9,  11, 12, 13, 14, 15, 16, 18, 19, 20, 21, 22,
                              23, 24, 25, 26, 27, 28, 29, 32, 33, 34, 35, 36, 37, 39};
constexpr unsigned kModeCount = sizeof(kModes) / sizeof(kModes[0]);
constexpr uint8_t kModeIdLimit = 40;  // NUM_MODES of the G02 FE build
constexpr uint8_t kPaletteCount = 44;
constexpr uint8_t kEdgeColourCount = 7;  // off, analogous, complementary, split, veil, triadic, tetradic
constexpr uint8_t kAutoColourCount = 4;  // off, top, bottom, both (top + 2 * bottom)
constexpr uint8_t kPilotCount = 3;       // off, assist, auto

// Physical ladders (k1_fe_controls_engine.h kBright / kSens) and the contract's integer for each.
constexpr float kBrightF[] = {0.05f, 0.08f, 0.12f, 0.18f, 0.25f, 0.35f, 0.50f, 0.65f, 0.80f, 1.00f};
constexpr uint16_t kBrightRaw[] = {0, 517, 1207, 2242, 3449, 5174, 7760, 10347, 12934, 16383};
constexpr unsigned kBrightN = sizeof(kBrightF) / sizeof(kBrightF[0]);
constexpr float kSensF[] = {0.43f, 0.60f, 0.85f, 1.20f, 1.70f, 2.40f, 3.39f, 4.79f, 6.77f, 9.55f, 13.5f};
constexpr uint16_t kSensRaw[] = {272, 412, 617, 906, 1317, 1894, 2709, 3861, 5491, 7780, 11032};
constexpr unsigned kSensN = sizeof(kSensF) / sizeof(kSensF[0]);
static_assert(sizeof(kBrightRaw) / sizeof(kBrightRaw[0]) == kBrightN, "brightness ladder");
static_assert(sizeof(kSensRaw) / sizeof(kSensRaw[0]) == kSensN, "sensitivity ladder");
constexpr double kBrightLo = 0.05, kBrightHi = 1.0;
constexpr double kSensLo = 0.10, kSensHi = 20.0;

inline bool mode_listed(unsigned id) {
  for (unsigned i = 0; i < kModeCount; ++i) {
    if (kModes[i] == id) return true;
  }
  return false;
}
inline bool is_mode_field(unsigned f) { return f == F_TOP_MODE || f == F_BOTTOM_MODE; }
inline bool is_brightness_field(unsigned f) { return f == F_TOP_BRIGHTNESS || f == F_BOTTOM_BRIGHTNESS; }
inline bool is_top_field(unsigned f) { return f <= F_TOP_BRIGHTNESS; }

// A value the Tab5 accepts as an observation (SNAP_FIELD, APPLIED, CHANGED).
inline bool valid_observation(unsigned f, unsigned raw) {
  switch (f) {
    case F_TOP_MODE:
    case F_BOTTOM_MODE: return mode_listed(raw);
    case F_TOP_PALETTE:
    case F_BOTTOM_PALETTE: return raw < kPaletteCount;
    case F_TOP_BRIGHTNESS:
    case F_BOTTOM_BRIGHTNESS:
    case F_SENSITIVITY: return raw <= kMaxRaw;
    case F_EDGE_COLOURS: return raw < kEdgeColourCount;
    case F_AUTO_COLOUR: return raw < kAutoColourCount;
    case F_AUTO_PILOT: return raw < kPilotCount;
    default: return false;
  }
}

// Float -> CC14 raw. An exact ladder float gives the contract's table integer (no rounding
// question on either side); any other reading is encoded floor(0.5 + (v-lo)*16383/(hi-lo)),
// clamped to 0..16383, so off-ladder values are preserved for the Tab5.
inline uint16_t encode_float(float v, const float* ladder_f, const uint16_t* ladder_raw, unsigned n, double lo,
                             double hi) {
  for (unsigned i = 0; i < n; ++i) {
    if (v == ladder_f[i]) return ladder_raw[i];
  }
  const double x = floor(0.5 + ((double)v - lo) * 16383.0 / (hi - lo));
  if (!(x > 0.0)) return 0;  // also catches NaN (build keeps -fno-finite-math-only)
  if (x >= 16383.0) return kMaxRaw;
  return (uint16_t)x;
}
inline uint16_t encode_brightness(float v) { return encode_float(v, kBrightF, kBrightRaw, kBrightN, kBrightLo, kBrightHi); }
inline uint16_t encode_sensitivity(float v) { return encode_float(v, kSensF, kSensRaw, kSensN, kSensLo, kSensHi); }

// SET raw -> ladder index; -1 when the raw value is not one of the contract's accepted integers.
inline int ladder_index(const uint16_t* ladder_raw, unsigned n, unsigned raw) {
  for (unsigned i = 0; i < n; ++i) {
    if (ladder_raw[i] == raw) return (int)i;
  }
  return -1;
}

// ---------------------------------------------------------------------------------------------
// Record codec. Strict: exactly 17 bytes, one record, every structural byte checked.
constexpr uint8_t kHomeStatus = 0xBF;     // Home v1: MIDI channel 16 control change
constexpr uint8_t kEffectsStatus = 0xBE;  // Effects v1: MIDI channel 15 control change

inline void encode(const Record& r, uint32_t now_ms, uint8_t (&out)[kRecordBytes], uint8_t status = kHomeStatus) {
  const uint8_t t = (uint8_t)(0x80u | (now_ms & 0x7Fu));
  out[0] = (uint8_t)(0x80u | ((now_ms >> 7) & 0x3Fu));
  out[1] = t;
  out[2] = status;
  out[3] = 115;
  out[4] = (uint8_t)(r.op & 0x7Fu);
  out[5] = t;
  out[6] = 116;
  out[7] = (uint8_t)((r.tag >> 7) & 0x7Fu);
  out[8] = t;
  out[9] = 117;
  out[10] = (uint8_t)(r.tag & 0x7Fu);
  out[11] = t;
  out[12] = 118;
  out[13] = (uint8_t)((r.value >> 7) & 0x7Fu);
  out[14] = t;
  out[15] = 119;
  out[16] = (uint8_t)(r.value & 0x7Fu);
}

inline bool decode(const uint8_t* b, size_t n, Record* r, uint8_t status = kHomeStatus) {
  if (b == nullptr || r == nullptr || n != kRecordBytes) return false;
  if ((b[0] & 0xC0u) != 0x80u || (b[1] & 0x80u) == 0 || b[2] != status || b[3] != 115 || b[4] >= 128) return false;
  for (unsigned i = 0; i < 4; ++i) {
    const unsigned at = 5 + i * 3;
    if (b[at] != b[1] || b[at + 1] != 116 + i || b[at + 2] >= 128) return false;
  }
  r->op = b[4];
  r->tag = (uint16_t)(((unsigned)b[7] << 7) | b[10]);
  r->value = (uint16_t)(((unsigned)b[13] << 7) | b[16]);
  return true;
}

// The records a Tab5 may send to the receiver. Everything else is dropped as malformed.
inline bool tab5_to_s31(const Record& r) {
  return r.op == OP_WELCOME || r.op == OP_RESYNC || (r.op >= OP_SET && r.op < OP_SET + 0x10);
}

// ---------------------------------------------------------------------------------------------
// ENC8 identity admission for Dashboard v1 (contract "Discovery and session"): known major 1,
// minor >= 1, the base ENC8 map MD5 (checked by the caller) and all three capability bits.
constexpr uint32_t kCapPrimary8 = 1u << 0;
constexpr uint32_t kCapStateSync = 1u << 1;
constexpr uint32_t kCapDashboardV1 = 1u << 2;
constexpr uint32_t kCapRequired = kCapPrimary8 | kCapStateSync | kCapDashboardV1;
inline bool identity_admits(uint8_t major, uint8_t minor, uint32_t caps, bool map_ok) {
  return major == 1 && minor >= 1 && map_ok && (caps & kCapRequired) == kCapRequired;
}

// ---------------------------------------------------------------------------------------------
// FE state in render-channel terms (index 0 = primary, 1 = secondary), as committed.
struct FeState {
  uint8_t mode[2];      // mode the render task shows (director-applied primary when it drives)
  uint8_t palette[2];
  float photons[2];
  float sensitivity;
  uint8_t edge_colours;  // 0 when the edge mixer is disabled
  bool auto_colour[2];
  uint8_t pilot;
};

struct FeOps {
  void* ctx;
  void (*read)(void* ctx, FeState* out);
  bool (*mode_enabled)(void* ctx, uint8_t mode);
  bool (*set_mode)(void* ctx, bool secondary, uint8_t mode);  // published; render applies later
  bool (*set_palette)(void* ctx, bool secondary, uint8_t index);
  bool (*set_photons)(void* ctx, bool secondary, float value);
  bool (*set_sensitivity)(void* ctx, float value);
  bool (*set_edge_colours)(void* ctx, uint8_t mode);
  bool (*set_auto_colour)(void* ctx, bool primary_on, bool secondary_on);
  bool (*set_pilot)(void* ctx, uint8_t pilot);
};

// Outbound sink. emit() returns false when the record cannot be queued (session treats it as a
// lost ordered delivery). space() is the number of records that can still be queued.
struct Sink {
  void* ctx;
  bool (*emit)(void* ctx, const Record& r);
  unsigned (*space)(void* ctx);
};

struct Counters {
  uint32_t hello_sent, hello_retries, welcome_ok, welcome_bad, welcome_dup, resync, snapshots, snapshot_blocked,
      set_rx, applied, changed, rejected[5], duplicates, superseded, malformed, not_ready, delivery_lost, mode_settle_max_ms;
};

enum class State : uint8_t {
  Idle = 0,      // no admitted dashboard link
  HelloSent,     // waiting for WELCOME (HELLO re-sent each retry period)
  NoWelcome,     // gave up re-sending HELLO; a late valid WELCOME still opens the session
  Incompatible,  // WELCOME carried another version or mask: dashboard stays disabled
  Open,          // WELCOME accepted; snapshot wanted or sent
};

inline const char* state_name(State s) {
  switch (s) {
    case State::Idle: return "idle";
    case State::HelloSent: return "hello_sent";
    case State::NoWelcome: return "no_welcome";
    case State::Incompatible: return "incompatible";
    case State::Open: return "open";
  }
  return "?";
}

class Session {
 public:
  struct Config {
    bool top_is_primary = true;
    uint32_t hello_retry_ms = 1000;
    uint8_t hello_attempts = 4;     // initial + 3 retries, all inside the Tab5's 5 s session window
    uint32_t mode_settle_ms = 500;  // render applies a published scene on its next frame (~10 ms)
    uint32_t changed_min_ms = 50;   // per-field pacing of tag-0 reports
    uint32_t applied_resend_window_ms = 500;   // see emit_applied(): covers SETs in flight at a BEGIN
    unsigned changed_min_space = 4;            // keep room for request outcomes
    unsigned snapshot_min_space = kFields + 2;  // the binding raises this so bursts never stack
  };

  void configure(const Config& c, const FeOps& fe, const Sink& sink) {
    cfg_ = c;
    fe_ = fe;
    sink_ = sink;
  }

  // Link admitted (identity accepted) and subscribed: a new session. Sends HELLO.
  void begin(uint32_t generation, uint32_t now) {
    reset_session();
    generation_ = generation;
    state_ = generation ? State::HelloSent : State::Idle;
    if (state_ == State::HelloSent) send_hello(now);
  }
  void end() {
    reset_session();
    generation_ = 0;
    state_ = State::Idle;
  }

  // One inbound record that the transport already decoded from a complete 17-byte value.
  void on_record(const Record& r, uint32_t now) {
    if (state_ == State::Idle) return;
    if (r.op == OP_WELCOME) {
      on_welcome(r, now);
      return;
    }
    if (r.op == OP_RESYNC) {
      if (r.tag != 0 || r.value != kMask || state_ != State::Open) {
        ++c_.malformed;
        return;
      }
      ++c_.resync;
      snapshot_wanted_ = true;
      emit_snapshot_if_possible(now);
      return;
    }
    if (r.op >= OP_SET && r.op < OP_SET + 0x10) {
      on_set(r, now);
      return;
    }
    ++c_.malformed;
  }

  // Main-loop service: HELLO retries, pending snapshot, mode settlement, tag-0 change reports.
  void poll(uint32_t now) {
    if (state_ == State::HelloSent && now - hello_ms_ >= cfg_.hello_retry_ms) {
      if (hello_count_ < cfg_.hello_attempts) {
        ++c_.hello_retries;
        send_hello(now);
      } else {
        state_ = State::NoWelcome;
      }
    }
    if (state_ != State::Open) return;
    if (snapshot_wanted_) emit_snapshot_if_possible(now);
    if (!synced_) return;
    FeState fe{};
    fe_.read(fe_.ctx, &fe);
    settle_modes(fe, now);
    report_changes(fe, now);
  }

  // The transport could not deliver an outbound record in order (write failure or full queue).
  // Everything queued after it was discarded by the transport; recover with a fresh snapshot.
  void delivery_lost(uint32_t now) {
    ++c_.delivery_lost;
    if (state_ == State::HelloSent) {
      send_hello(now);
    } else if (state_ == State::Open) {
      snapshot_wanted_ = true;
      emit_snapshot_if_possible(now);
    }
  }

  State state() const { return state_; }
  bool synced() const { return synced_; }
  uint32_t generation() const { return generation_; }
  uint16_t snapshot_id() const { return snapshot_id_; }
  const Counters& counters() const { return c_; }
  // The value of each field most recently sent (snapshot, APPLIED or CHANGED).
  uint16_t published(unsigned f) const { return f < kFields ? published_[f] : 0; }
  uint16_t pending_mode_tag(unsigned edge_bottom) const { return pend_[edge_bottom ? 1 : 0].tag; }

  // Current value of every field in dashboard order, read from the FE through FeOps.
  // Returns false (and leaves `raw` partially filled) when any value is not a valid observation.
  bool read_fields(uint16_t (&raw)[kFields], const FeState& fe) const {
    const int top = cfg_.top_is_primary ? 0 : 1;
    const int bot = 1 - top;
    raw[F_TOP_MODE] = fe.mode[top];
    raw[F_TOP_PALETTE] = fe.palette[top];
    raw[F_TOP_BRIGHTNESS] = encode_brightness(fe.photons[top]);
    raw[F_BOTTOM_MODE] = fe.mode[bot];
    raw[F_BOTTOM_PALETTE] = fe.palette[bot];
    raw[F_BOTTOM_BRIGHTNESS] = encode_brightness(fe.photons[bot]);
    raw[F_SENSITIVITY] = encode_sensitivity(fe.sensitivity);
    raw[F_EDGE_COLOURS] = fe.edge_colours;
    raw[F_AUTO_COLOUR] = (uint16_t)((fe.auto_colour[top] ? 1u : 0u) + (fe.auto_colour[bot] ? 2u : 0u));
    raw[F_AUTO_PILOT] = fe.pilot;
    for (unsigned f = 0; f < kFields; ++f) {
      if (!valid_observation(f, raw[f])) return false;
    }
    return true;
  }

 private:
  struct Outcome {
    uint16_t tag;
    uint8_t field;
    uint8_t op;  // OP_APPLIED or OP_REJECT (+ field added at emit)
    uint16_t value;
  };
  struct PendingMode {
    uint16_t tag;  // 0 = none
    uint8_t target;
    uint32_t since_ms;
    uint16_t snap_epoch;  // snapshots emitted when the SET arrived
  };
  static constexpr unsigned kOutcomeCache = 16;

  void reset_session() {
    synced_ = false;
    snapshot_wanted_ = false;
    hello_count_ = 0;
    hello_ms_ = 0;
    snap_epoch_ = 0;
    last_snapshot_ms_ = 0;
    for (unsigned f = 0; f < kFields; ++f) {
      published_[f] = 0;
      changed_ms_[f] = 0;
    }
    pend_[0] = PendingMode{};
    pend_[1] = PendingMode{};
    for (auto& o : outcomes_) o = Outcome{};
    outcome_next_ = 0;
    // Snapshot IDs keep advancing across sessions so a stale COMMIT can never match.
  }

  void send_hello(uint32_t now) {
    hello_ms_ = now;
    ++hello_count_;
    ++c_.hello_sent;
    emit({OP_HELLO, kVersion, kMask});
  }

  void on_welcome(const Record& r, uint32_t now) {
    if (state_ == State::Open) {
      // The Tab5 answers every HELLO it saw (a retried HELLO resets its Home state); a later WELCOME
      // means it may have dropped our snapshot as "not negotiated". Send a fresh one (review, 5 Dec).
      ++c_.welcome_dup;
      if (r.tag == kVersion && r.value == kMask) {
        snapshot_wanted_ = true;
        emit_snapshot_if_possible(now);
      }
      return;
    }
    if (state_ != State::HelloSent && state_ != State::NoWelcome) {
      ++c_.welcome_bad;
      return;
    }
    if (r.tag != kVersion || r.value != kMask) {
      ++c_.welcome_bad;
      state_ = State::Incompatible;
      return;
    }
    ++c_.welcome_ok;
    state_ = State::Open;
    snapshot_wanted_ = true;
    emit_snapshot_if_possible(now);
  }

  void emit_snapshot_if_possible(uint32_t now) {
    if (!snapshot_wanted_ || state_ != State::Open) return;
    if (sink_.space(sink_.ctx) < cfg_.snapshot_min_space) return;  // retried on the next poll
    FeState fe{};
    fe_.read(fe_.ctx, &fe);
    uint16_t raw[kFields] = {};
    if (!read_fields(raw, fe)) {
      // A value the Tab5 would reject would abort its staging and loop on RESYNC. Hold the
      // snapshot until the FE value becomes valid (counted; the binding logs it).
      ++c_.snapshot_blocked;
      return;
    }
    snapshot_id_ = (uint16_t)(snapshot_id_ >= kMaxTag ? 1 : snapshot_id_ + 1);
    bool ok = emit({OP_SNAP_BEGIN, snapshot_id_, kMask});
    for (unsigned f = 0; ok && f < kFields; ++f) ok = emit({(uint8_t)(OP_SNAP_FIELD + f), snapshot_id_, raw[f]});
    ok = ok && emit({OP_SNAP_COMMIT, snapshot_id_, kMask});
    if (!ok) return;  // the sink reported the loss; it calls delivery_lost()
    for (unsigned f = 0; f < kFields; ++f) {
      published_[f] = raw[f];
      changed_ms_[f] = now;
    }
    ++snap_epoch_;
    ++c_.snapshots;
    last_snapshot_ms_ = now;
    snapshot_wanted_ = false;
    synced_ = true;
  }

  const Outcome* find_outcome(uint16_t tag) const {
    for (const auto& o : outcomes_) {
      if (o.tag == tag) return &o;
    }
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

  // APPLIED with the request's tag. When a snapshot went out recently, the Tab5 may have cleared
  // the request's token at that SNAP_BEGIN and will ignore this APPLIED; a tag-0 report of the same
  // value right after it is always accepted, so the Tab5 cannot keep a stale value.
  void emit_applied(uint16_t tag, uint8_t field, uint16_t value, uint16_t snap_epoch_at_set, uint32_t now) {
    ++c_.applied;
    remember(tag, field, OP_APPLIED, value);
    emit({(uint8_t)(OP_APPLIED + field), tag, value});
    const bool snapshot_between = snap_epoch_at_set != snap_epoch_;
    if (snapshot_between || now - last_snapshot_ms_ < cfg_.applied_resend_window_ms) {
      ++c_.changed;
      emit({(uint8_t)(OP_APPLIED + field), 0, value});
    }
    published_[field] = value;
    changed_ms_[field] = now;
  }

  void on_set(const Record& r, uint32_t now) {
    const uint8_t field = (uint8_t)(r.op - OP_SET);
    ++c_.set_rx;
    // A SET must carry a request ID, and v1.0 has exactly ten fields: REJECT exists only for
    // fields 0-9 (opcodes 40-49), so SET 2A-2F and tag 0 cannot be answered and are dropped.
    if (r.tag == 0 || field >= kFields) {
      ++c_.malformed;
      return;
    }
    if (const Outcome* o = find_outcome(r.tag)) {
      if (o->field == field) {  // repeated delivery: same outcome again, no second action
        ++c_.duplicates;
        emit({(uint8_t)(o->op + field), r.tag, o->value});
      } else {
        ++c_.malformed;
      }
      return;
    }
    for (int e = 0; e < 2; ++e) {
      if (pend_[e].tag == r.tag) {  // repeat of a mode request still settling: outcome follows
        ++c_.duplicates;
        return;
      }
    }
    if (state_ != State::Open || !synced_) {
      ++c_.not_ready;
      reject(r.tag, field, RJ_UNAVAILABLE);
      return;
    }
    const bool top = is_top_field(field);
    const bool secondary = (top != cfg_.top_is_primary);  // channel of this physical edge
    bool ok = false;
    FeState fe{};
    switch (field) {
      case F_TOP_MODE:
      case F_BOTTOM_MODE: {
        const int e = top ? 0 : 1;
        if (!mode_listed(r.value) || !fe_.mode_enabled(fe_.ctx, (uint8_t)r.value)) {
          reject(r.tag, field, RJ_INVALID);
          return;
        }
        if (pend_[e].tag != 0) {  // only the latest request for a field can settle on the Tab5
          ++c_.superseded;
          reject(pend_[e].tag, field, RJ_UNAVAILABLE);
          pend_[e] = PendingMode{};
        }
        if (!fe_.set_mode(fe_.ctx, secondary, (uint8_t)r.value)) {
          reject(r.tag, field, RJ_FAILED);
          return;
        }
        pend_[e] = PendingMode{r.tag, (uint8_t)r.value, now, snap_epoch_};
        settle_modes_now(now);
        return;
      }
      case F_TOP_PALETTE:
      case F_BOTTOM_PALETTE:
        if (r.value >= kPaletteCount) break;
        ok = fe_.set_palette(fe_.ctx, secondary, (uint8_t)r.value);
        if (!ok) { reject(r.tag, field, RJ_FAILED); return; }
        fe_.read(fe_.ctx, &fe);
        emit_applied(r.tag, field, fe.palette[secondary ? 1 : 0], snap_epoch_, now);
        return;
      case F_TOP_BRIGHTNESS:
      case F_BOTTOM_BRIGHTNESS: {
        const int i = ladder_index(kBrightRaw, kBrightN, r.value);
        if (i < 0) break;
        ok = fe_.set_photons(fe_.ctx, secondary, kBrightF[i]);
        if (!ok) { reject(r.tag, field, RJ_FAILED); return; }
        fe_.read(fe_.ctx, &fe);
        emit_applied(r.tag, field, encode_brightness(fe.photons[secondary ? 1 : 0]), snap_epoch_, now);
        return;
      }
      case F_SENSITIVITY: {
        const int i = ladder_index(kSensRaw, kSensN, r.value);
        if (i < 0) break;
        ok = fe_.set_sensitivity(fe_.ctx, kSensF[i]);
        if (!ok) { reject(r.tag, field, RJ_FAILED); return; }
        fe_.read(fe_.ctx, &fe);
        emit_applied(r.tag, field, encode_sensitivity(fe.sensitivity), snap_epoch_, now);
        return;
      }
      case F_EDGE_COLOURS:
        if (r.value >= kEdgeColourCount) break;
        ok = fe_.set_edge_colours(fe_.ctx, (uint8_t)r.value);
        if (!ok) { reject(r.tag, field, RJ_FAILED); return; }
        fe_.read(fe_.ctx, &fe);
        emit_applied(r.tag, field, fe.edge_colours, snap_epoch_, now);
        return;
      case F_AUTO_COLOUR: {
        if (r.value >= kAutoColourCount) break;
        const bool top_on = (r.value & 1u) != 0, bot_on = (r.value & 2u) != 0;
        const bool prim_on = cfg_.top_is_primary ? top_on : bot_on;
        const bool sec_on = cfg_.top_is_primary ? bot_on : top_on;
        ok = fe_.set_auto_colour(fe_.ctx, prim_on, sec_on);
        if (!ok) { reject(r.tag, field, RJ_FAILED); return; }
        fe_.read(fe_.ctx, &fe);
        uint16_t raw[kFields] = {};
        read_fields(raw, fe);
        emit_applied(r.tag, field, raw[F_AUTO_COLOUR], snap_epoch_, now);
        return;
      }
      case F_AUTO_PILOT:
        if (r.value >= kPilotCount) break;
        ok = fe_.set_pilot(fe_.ctx, (uint8_t)r.value);
        if (!ok) { reject(r.tag, field, RJ_FAILED); return; }
        fe_.read(fe_.ctx, &fe);
        emit_applied(r.tag, field, fe.pilot, snap_epoch_, now);
        return;
      default:
        break;
    }
    reject(r.tag, field, RJ_INVALID);
  }

  // Mode requests settle only when the render task shows the requested mode on that edge.
  void settle_modes_now(uint32_t now) {
    FeState fe{};
    fe_.read(fe_.ctx, &fe);
    settle_modes(fe, now);
  }
  void settle_modes(const FeState& fe, uint32_t now) {
    for (int e = 0; e < 2; ++e) {
      PendingMode& p = pend_[e];
      if (p.tag == 0) continue;
      const bool top = e == 0;
      const int ch = (top == cfg_.top_is_primary) ? 0 : 1;
      const uint8_t field = top ? F_TOP_MODE : F_BOTTOM_MODE;
      const uint32_t waited = now - p.since_ms;
      if (fe.mode[ch] == p.target) {
        if (waited > c_.mode_settle_max_ms) c_.mode_settle_max_ms = waited;
        const PendingMode done = p;
        p = PendingMode{};
        emit_applied(done.tag, field, done.target, done.snap_epoch, now);
      } else if (waited >= cfg_.mode_settle_ms) {
        const uint16_t tag = p.tag;
        p = PendingMode{};
        reject(tag, field, RJ_FAILED);  // the actual mode then goes out as a tag-0 report
      }
    }
  }

  void report_changes(const FeState& fe, uint32_t now) {
    uint16_t raw[kFields] = {};
    const bool all_valid = read_fields(raw, fe);
    for (unsigned f = 0; f < kFields; ++f) {
      if (raw[f] == published_[f]) continue;
      if (!all_valid && !valid_observation(f, raw[f])) continue;  // e.g. a mode mid-transition
      if (is_mode_field(f) && pend_[f == F_TOP_MODE ? 0 : 1].tag != 0) continue;  // settling
      if (now - changed_ms_[f] < cfg_.changed_min_ms) continue;
      if (sink_.space(sink_.ctx) < cfg_.changed_min_space) return;
      if (!emit({(uint8_t)(OP_APPLIED + f), 0, raw[f]})) return;
      ++c_.changed;
      published_[f] = raw[f];
      changed_ms_[f] = now;
    }
  }

  bool emit(const Record& r) { return sink_.emit(sink_.ctx, r); }

  Config cfg_{};
  FeOps fe_{};
  Sink sink_{};
  Counters c_{};
  State state_ = State::Idle;
  uint32_t generation_ = 0;
  bool synced_ = false;
  bool snapshot_wanted_ = false;
  uint8_t hello_count_ = 0;
  uint32_t hello_ms_ = 0;
  uint16_t snapshot_id_ = 0;
  uint16_t snap_epoch_ = 0;
  uint32_t last_snapshot_ms_ = 0;
  uint16_t published_[kFields] = {};
  uint32_t changed_ms_[kFields] = {};
  PendingMode pend_[2] = {};
  Outcome outcomes_[kOutcomeCache] = {};
  unsigned outcome_next_ = 0;
};

// Outbound reply coalescing, shared by the Home and Effects channels (the binding's 32-slot ring).
// A new reply (op 0x30-0x4F: APPLIED or REJECT, tag != 0 answers a SET, tag 0 reports a K1-side
// change) may replace one unsent reply instead of queueing behind it. The queue is searched from
// the newest record back; records that `eligible(i)` rejects (other channel or link generation)
// are skipped. The search stops at the first non-reply record (HELLO, WELCOME, snapshot) and at
// the FIRST queued record for the same field: that record is replaced only if it has the same op
// and the same tag class; otherwise the new reply is appended. A newer value therefore never
// jumps ahead of an older record for the same field (independent review, 6 Dec 2026: replacing a
// record behind a queued tag-0 report left the Tab5 on the stale value), and a REJECT never
// overwrites an APPLIED whose value the K1 already applied. Index 0 (the record that may be in
// flight) is never replaced. Returns the index to replace (0 = oldest), or -1 to append.
template <typename OpAt, typename TagAt, typename Eligible>
inline int coalesce_index(unsigned count, uint8_t op, uint16_t tag, OpAt op_at, TagAt tag_at,
                          Eligible eligible) {
  if (op < 0x30 || op >= 0x50) return -1;
  const uint8_t field = (uint8_t)(op & 0x0F);
  for (unsigned k = count; k > 1; --k) {
    const unsigned i = k - 1;
    if (!eligible(i)) continue;
    const uint8_t qop = op_at(i);
    if (qop < 0x30 || qop >= 0x50) return -1;  // never cross a HELLO / WELCOME / snapshot record
    if ((uint8_t)(qop & 0x0F) != field) continue;
    const bool same_class = (tag_at(i) == 0) == (tag == 0);
    return (qop == op && same_class) ? (int)i : -1;
  }
  return -1;
}

}  // namespace k1dash
