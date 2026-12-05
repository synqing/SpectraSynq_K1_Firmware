// SPDX-License-Identifier: Apache-2.0
// Two-sided host test: the S31 receiver session (network/k1_fe_dashboard_v1.h) against the
// production Tab5 codec of release 0.1.10 (controller/src/dashboard_midi.cpp + enc8_midi.cpp),
// exchanging real 17-byte records in both directions. The FE is a model with the firmware's
// semantics (channel terms, render applies a published mode on a later frame, ladders as
// k1_fe_controls_engine.h). Built and run by run_enc8_host_tests.py.
#include "k1_fe_dashboard_v1.h"
#include "k1_enc8_identity_v1.h"

#include "ssq/dashboard_midi.hpp"
#include "ssq/enc8_midi.hpp"

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <deque>
#include <vector>

namespace {
int g_fail = 0, g_checks = 0;
#define CHECK(c)                                                              \
  do {                                                                        \
    ++g_checks;                                                               \
    if (!(c)) {                                                               \
      ++g_fail;                                                               \
      std::printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #c);                \
    }                                                                         \
  } while (0)

using k1dash::Record;
using Ctrl = ssq::DashboardControl;
using Bytes = std::vector<uint8_t>;

// ---------------------------------------------------------------- FE model (channel terms)
struct Fe {
  k1dash::FeState committed{};  // what the render task shows / what CONFIG holds
  int scene_pending = -1;       // published scene not yet applied by the render task
  uint8_t scene_mode[2]{};
  int frames_to_apply = 1;      // polls before the render task applies a published scene
  bool transition_blocks_primary = false;  // mode_transition_queued: primary half dropped
  unsigned writes = 0, mode_publishes = 0;
  bool enabled[64]{};
  Fe() {
    committed.mode[0] = 8; committed.mode[1] = 18;
    committed.palette[0] = 2; committed.palette[1] = 40;
    committed.photons[0] = 0.80f; committed.photons[1] = 1.00f;
    committed.sensitivity = 2.40f;
    committed.edge_colours = 3;
    committed.auto_colour[0] = committed.auto_colour[1] = true;
    committed.pilot = 0;
    for (unsigned i = 0; i < k1dash::kModeCount; ++i) enabled[k1dash::kModes[i]] = true;
  }
  void render_frame() {  // the render task's frame-start scene application
    if (scene_pending < 0) return;
    if (--scene_pending > 0) return;
    scene_pending = -1;
    committed.mode[1] = scene_mode[1];
    if (!transition_blocks_primary) committed.mode[0] = scene_mode[0];
  }
  k1dash::FeOps ops() {
    k1dash::FeOps o{};
    o.ctx = this;
    o.read = [](void* c, k1dash::FeState* out) { *out = static_cast<Fe*>(c)->committed; };
    o.mode_enabled = [](void* c, uint8_t m) { return m < 64 && static_cast<Fe*>(c)->enabled[m]; };
    o.set_mode = [](void* c, bool secondary, uint8_t m) {
      auto& f = *static_cast<Fe*>(c);
      // publish_modes(): the other edge keeps its current (or still-pending) mode.
      uint8_t base[2] = {f.committed.mode[0], f.committed.mode[1]};
      if (f.scene_pending >= 0) { base[0] = f.scene_mode[0]; base[1] = f.scene_mode[1]; }
      base[secondary ? 1 : 0] = m;
      f.scene_mode[0] = base[0]; f.scene_mode[1] = base[1];
      f.scene_pending = f.frames_to_apply;
      ++f.mode_publishes; ++f.writes;
      return true;
    };
    o.set_palette = [](void* c, bool s, uint8_t p) { auto& f = *static_cast<Fe*>(c); f.committed.palette[s ? 1 : 0] = p; ++f.writes; return true; };
    o.set_photons = [](void* c, bool s, float v) { auto& f = *static_cast<Fe*>(c); f.committed.photons[s ? 1 : 0] = v; ++f.writes; return true; };
    o.set_sensitivity = [](void* c, float v) { auto& f = *static_cast<Fe*>(c); f.committed.sensitivity = v; ++f.writes; return true; };
    o.set_edge_colours = [](void* c, uint8_t m) { auto& f = *static_cast<Fe*>(c); f.committed.edge_colours = m; ++f.writes; return true; };
    o.set_auto_colour = [](void* c, bool p, bool s) { auto& f = *static_cast<Fe*>(c); f.committed.auto_colour[0] = p; f.committed.auto_colour[1] = s; ++f.writes; return true; };
    o.set_pilot = [](void* c, uint8_t v) { auto& f = *static_cast<Fe*>(c); f.committed.pilot = v; ++f.writes; return true; };
    return o;
  }
};

// ---------------------------------------------------------------- the two ends and the radio
struct Bench {
  Fe fe;
  k1dash::Session s31;
  std::deque<Record> out;  // S31 outbound ring (binding capacity 32)
  unsigned out_capacity = 32;
  bool drop_next_s31 = false;     // lose one S31 -> Tab5 write
  std::vector<Bytes> s31_wire;    // every 17-byte value the S31 wrote
  std::vector<Bytes> tab5_wire;   // every value the Tab5 notified
  std::deque<Bytes> to_s31;
  ssq::DashboardMidi dash;
  ssq::Enc8Midi enc8;
  ssq::Link link{};
  bool tab5_ready = true;
  uint32_t now = 1000;
  unsigned tab5_tx_refused = 0;

  explicit Bench(bool top_is_primary = true) {
    k1dash::Session::Config c;
    c.top_is_primary = top_is_primary;
    k1dash::Sink sink{};
    sink.ctx = this;
    sink.emit = [](void* p, const Record& r) {
      auto& b = *static_cast<Bench*>(p);
      if (b.out.size() >= b.out_capacity) return false;
      b.out.push_back(r);
      return true;
    };
    sink.space = [](void* p) { auto& b = *static_cast<Bench*>(p); return b.out_capacity - (unsigned)b.out.size(); };
    s31.configure(c, fe.ops(), sink);
    link.context = this;
    link.ready = [](void* p) { return static_cast<Bench*>(p)->tab5_ready; };
    link.send = [](void* p, const uint8_t* bytes, unsigned n) {
      auto& b = *static_cast<Bench*>(p);
      // Same gate as the Tab5's BLE adapter (ble_link.cpp send_ble).
      if (!b.tab5_ready || (!ssq::enc8_command_packet(bytes, n) && !ssq::dashboard_command_packet(bytes, n))) {
        ++b.tab5_tx_refused;
        return false;
      }
      Bytes v(bytes, bytes + n);
      b.tab5_wire.push_back(v);
      b.to_s31.push_back(v);
      return true;
    };
  }
  // Radio task: write every queued record; Tab5 application receives in order.
  void s31_radio() {
    while (!out.empty()) {
      const Record r = out.front();
      out.pop_front();
      uint8_t w[k1dash::kRecordBytes];
      k1dash::encode(r, now, w);
      s31_wire.emplace_back(w, w + sizeof(w));
      if (drop_next_s31) { drop_next_s31 = false; continue; }  // lost on air (no error seen)
      enc8.ingest(w, sizeof(w), now);  // application.cpp feeds both codecs every packet
      dash.ingest(w, sizeof(w), now);
    }
  }
  // S31 notification path: decode a whole value, hand records to the session.
  unsigned s31_rx_malformed = 0;
  void s31_receive() {
    while (!to_s31.empty()) {
      const Bytes v = to_s31.front();
      to_s31.pop_front();
      Record r{};
      if (!k1dash::decode(v.data(), v.size(), &r) || !k1dash::tab5_to_s31(r)) { ++s31_rx_malformed; continue; }
      s31.on_record(r, now);
    }
  }
  void step(uint32_t ms = 5) {
    now += ms;
    fe.render_frame();
    dash.tick(link, now);
    enc8.tick(link, now);
    s31_receive();
    s31.poll(now);
    s31_radio();
  }
  void run(uint32_t ms) { for (uint32_t t = 0; t < ms; t += 5) step(5); }
  void open(uint32_t generation = 1) {
    s31.begin(generation, now);
    run(200);
  }
  unsigned tab5_value(Ctrl c) const { return dash.value(c).received; }
};

std::vector<uint8_t> hex(const char* s) {
  std::vector<uint8_t> v;
  unsigned x;
  int n;
  while (std::sscanf(s, "%x%n", &x, &n) == 1) { v.push_back((uint8_t)x); s += n; }
  return v;
}
Bytes enc(const Record& r, uint32_t t = 0) {
  uint8_t w[17];
  k1dash::encode(r, t, w);
  return Bytes(w, w + 17);
}

// ---------------------------------------------------------------- tests
void golden_bytes() {
  CHECK(enc({k1dash::OP_HELLO, 128, 1023}) == hex("80 80 BF 73 01 80 74 01 80 75 00 80 76 07 80 77 7F"));
  CHECK(enc({k1dash::OP_WELCOME, 128, 1023}) == hex("80 80 BF 73 02 80 74 01 80 75 00 80 76 07 80 77 7F"));
  CHECK(enc({k1dash::OP_SNAP_BEGIN, 1, 1023}) == hex("80 80 BF 73 03 80 74 00 80 75 01 80 76 07 80 77 7F"));
  CHECK(enc({k1dash::OP_SET + 2, 1, 5174}) == hex("80 80 BF 73 22 80 74 00 80 75 01 80 76 28 80 77 36"));
  CHECK(enc({k1dash::OP_APPLIED + 2, 1, 5174}) == hex("80 80 BF 73 32 80 74 00 80 75 01 80 76 28 80 77 36"));
  // Timestamp bytes as the contract: H = 0x80 | ((ms >> 7) & 0x3f), T = 0x80 | (ms & 0x7f).
  const Bytes t = enc({k1dash::OP_HELLO, 128, 1023}, 0x1fff);
  CHECK(t[0] == 0xBF && t[1] == 0xFF && t[5] == 0xFF && t[14] == 0xFF);
  Record r{};
  const auto welcome = hex("80 80 BF 73 02 80 74 01 80 75 00 80 76 07 80 77 7F");
  CHECK(k1dash::decode(welcome.data(), welcome.size(), &r) && r.op == 2 && r.tag == 128 && r.value == 1023);
}

void malformed_records() {
  auto good = enc({k1dash::OP_SET + 1, 5, 7});
  Record r{};
  CHECK(k1dash::decode(good.data(), good.size(), &r));
  auto bad = good; bad.pop_back();                     CHECK(!k1dash::decode(bad.data(), bad.size(), &r));  // truncated
  bad = good; bad.insert(bad.end(), good.begin(), good.end()); CHECK(!k1dash::decode(bad.data(), bad.size(), &r));  // two records
  bad = good; bad[2] = 0xB0;                           CHECK(!k1dash::decode(bad.data(), 17, &r));  // channel 1
  bad = good; bad[3] = 114;                            CHECK(!k1dash::decode(bad.data(), 17, &r));  // wrong CC
  bad = good; bad[9] = 118;                            CHECK(!k1dash::decode(bad.data(), 17, &r));  // CC order
  bad = good; bad[13] = 0x80;                          CHECK(!k1dash::decode(bad.data(), 17, &r));  // data high bit
  bad = good; bad[8] = 0x81;                           CHECK(!k1dash::decode(bad.data(), 17, &r));  // timestamp mismatch
  bad = good; bad[0] = 0xC0;                           CHECK(!k1dash::decode(bad.data(), 17, &r));  // header
  CHECK(!k1dash::decode(nullptr, 17, &r));
  // Both codecs agree byte for byte on what is a record (Tab5 -> S31 direction).
  for (unsigned i = 0; i < 17; ++i) {
    for (unsigned v : {0x00u, 0x7Fu, 0x80u, 0xFFu}) {
      auto m = good; m[i] = (uint8_t)v;
      const bool mine = k1dash::decode(m.data(), 17, &r) && k1dash::tab5_to_s31(r) && r.tag != 0 &&
                        (r.op - k1dash::OP_SET) < k1dash::kFields;
      // The Tab5 treats its own SET as a command only when the value is also a valid target;
      // compare structure only: a structurally valid record decodes identically.
      Record again{};
      if (mine) CHECK(k1dash::decode(enc(r, ((m[0] & 0x3F) << 7) | (m[1] & 0x7F)).data(), 17, &again) &&
                      again.op == r.op && again.tag == r.tag && again.value == r.value);
    }
  }
  // Malformed input never reaches the FE.
  Bench b; b.open();
  const unsigned writes = b.fe.writes;
  for (const Bytes& m : {Bytes(good.begin(), good.end() - 1), Bytes(34, 0x80), hex("80 80 B0 01 05 80 21 40")}) {
    b.to_s31.push_back(m);
  }
  b.run(50);
  CHECK(b.fe.writes == writes && b.s31_rx_malformed == 3);
}

void ladders_and_catalogue() {
  for (unsigned i = 0; i < k1dash::kBrightN; ++i) {
    const double x = std::floor(0.5 + ((double)k1dash::kBrightF[i] - 0.05) * 16383.0 / 0.95);
    CHECK((unsigned)x == k1dash::kBrightRaw[i]);
    CHECK(k1dash::encode_brightness(k1dash::kBrightF[i]) == k1dash::kBrightRaw[i]);
    const auto set = enc({k1dash::OP_SET + 2, 9, k1dash::kBrightRaw[i]});
    CHECK(ssq::dashboard_command_packet(set.data(), 17));  // the Tab5 sends exactly these
    if (k1dash::kBrightRaw[i] > 0) {
      const auto off = enc({k1dash::OP_SET + 2, 9, (uint16_t)(k1dash::kBrightRaw[i] - 1)});
      CHECK(!ssq::dashboard_command_packet(off.data(), 17));
    }
    CHECK(std::fabs(ssq::dashboard_decode(Ctrl::TopBrightness, k1dash::kBrightRaw[i]) - k1dash::kBrightF[i]) < 6e-5);
  }
  for (unsigned i = 0; i < k1dash::kSensN; ++i) {
    const double x = std::floor(0.5 + ((double)k1dash::kSensF[i] - 0.10) * 16383.0 / 19.9);
    CHECK((unsigned)x == k1dash::kSensRaw[i]);
    CHECK(k1dash::encode_sensitivity(k1dash::kSensF[i]) == k1dash::kSensRaw[i]);
    const auto set = enc({k1dash::OP_SET + 6, 9, k1dash::kSensRaw[i]});
    CHECK(ssq::dashboard_command_packet(set.data(), 17));
    const auto off = enc({k1dash::OP_SET + 6, 9, (uint16_t)(k1dash::kSensRaw[i] + 1)});
    CHECK(!ssq::dashboard_command_packet(off.data(), 17));
  }
  for (unsigned m = 0; m < 64; ++m) CHECK(k1dash::mode_listed(m) == ssq::dashboard_supported_mode(m));
  CHECK(k1dash::encode_brightness(-1.f) == 0 && k1dash::encode_brightness(7.f) == 16383);
  CHECK(k1dash::encode_brightness(NAN) == 0);
  CHECK(k1dash::encode_sensitivity(0.42f) == (uint16_t)std::floor(0.5 + (0.42 - 0.1) * 16383.0 / 19.9));
}

void identity() {
  // The 36-byte identity the Tab5 0.1.10 publishes (ble_link.cpp publish_identity).
  uint8_t id[36] = {0x08, 0xe0, 1, 1, 0, 0, 0, 0, 0x78, 0xfb, 0x9a, 0xf9, 0x86, 0xda, 0x36, 0x92,
                    0x2f, 0xae, 0x33, 0xcb, 0x09, 0xde, 0x3b, 0x4b, 7, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0};
  K1Enc8IdentityV1 d{};
  CHECK(k1_enc8_identity_decode(id, sizeof(id), &d) == K1_ENC8_IDENTITY_OK);
  const bool map_ok = k1_enc8_identity_validate_for_k1(&d) == K1_ENC8_IDENTITY_OK;
  CHECK(map_ok && k1dash::identity_admits(d.protocol_major, d.protocol_minor, d.capability_bits, map_ok));
  CHECK(!k1dash::identity_admits(1, 0, 7, true));   // v0.1.9: minor 0
  CHECK(!k1dash::identity_admits(1, 1, 3, true));   // no dashboard capability bit
  CHECK(!k1dash::identity_admits(2, 1, 7, true));   // unknown major
  CHECK(!k1dash::identity_admits(1, 1, 7, false));  // wrong base map
  CHECK(k1dash::identity_admits(1, 4, 0xF, true));  // newer minor, extra capability bits
  id[9] ^= 1;
  CHECK(k1_enc8_identity_decode(id, sizeof(id), &d) == K1_ENC8_IDENTITY_OK &&
        k1_enc8_identity_validate_for_k1(&d) != K1_ENC8_IDENTITY_OK);
}

void handshake_and_snapshot() {
  Bench b;
  b.s31.begin(1, b.now);
  b.s31_radio();
  CHECK(b.s31_wire.size() == 1 && b.s31_wire[0][4] == k1dash::OP_HELLO);
  CHECK(b.dash.profile() == ssq::DashboardProfile::Negotiating);
  b.run(200);
  CHECK(b.s31.state() == k1dash::State::Open && b.s31.synced() && b.dash.synchronized());
  CHECK(b.tab5_wire.size() == 1 && b.tab5_wire[0][4] == k1dash::OP_WELCOME);
  // HELLO, BEGIN, 10 fields, COMMIT; one snapshot ID throughout.
  CHECK(b.s31_wire.size() == 13);
  const unsigned id = b.s31_wire[1][7] * 128u + b.s31_wire[1][10];
  CHECK(id != 0);
  for (size_t i = 1; i < b.s31_wire.size(); ++i) CHECK(b.s31_wire[i][7] * 128u + b.s31_wire[i][10] == id);
  const unsigned expect[10] = {8, 2, 12934, 18, 40, 16383, 1894, 3, 3, 0};
  for (unsigned f = 0; f < 10; ++f) CHECK(b.tab5_value((Ctrl)f) == expect[f]);
  CHECK(b.enc8.sync_mask() == 0);  // the legacy ENC8 decoder takes nothing from dashboard records
  // Quiet link: nothing more is written.
  const size_t n = b.s31_wire.size();
  b.run(2000);
  CHECK(b.s31_wire.size() == n && b.tab5_wire.size() == 1);
}

void hello_retry_and_bad_welcome() {
  Bench b;
  b.tab5_ready = false;  // the Tab5 application is not yet polling: HELLO unanswered
  b.s31.begin(1, b.now);
  b.s31_radio();
  b.dash.reset();
  b.run(5000);
  CHECK(b.s31.counters().hello_sent == 4 && b.s31.state() == k1dash::State::NoWelcome);
  b.run(3000);
  CHECK(b.s31.counters().hello_sent == 4);  // gave up: no repeating traffic
  // A late but valid WELCOME still opens the session.
  b.to_s31.push_back(enc({k1dash::OP_WELCOME, 128, 1023}));
  b.tab5_ready = true;
  b.run(20);
  CHECK(b.s31.state() == k1dash::State::Open && b.s31.synced());
  // Incompatible WELCOME: dashboard stays disabled, no snapshot.
  Bench c;
  c.s31.begin(1, c.now);
  c.s31_radio();
  c.dash.reset();
  c.to_s31.push_back(enc({k1dash::OP_WELCOME, 129, 1023}));
  c.run(100);
  CHECK(c.s31.state() == k1dash::State::Incompatible && !c.s31.synced() && c.s31.counters().snapshots == 0);
  c.to_s31.push_back(enc({k1dash::OP_SET + 1, 4, 5}));
  c.run(20);
  CHECK(c.fe.writes == 0 && c.s31.counters().rejected[k1dash::RJ_UNAVAILABLE] == 1);
}

// All ten controls through the Tab5's own request path; FE, APPLIED and the Tab5 view agree.
void ten_controls(bool top_is_primary) {
  Bench b(top_is_primary);
  b.open();
  CHECK(b.dash.synchronized());
  const int top = top_is_primary ? 0 : 1, bot = 1 - top;
  const unsigned targets[10] = {7, 43, 0, 32, 0, 7760, 1317, 6, 1, 2};
  for (unsigned f = 0; f < 10; ++f) {
    const auto before = b.fe.committed;
    const unsigned ev_before = b.dash.evidence((Ctrl)f).matched_requests;
    CHECK(b.dash.request(b.link, (Ctrl)f, targets[f], b.now));
    b.run(100);
    CHECK(!b.dash.value((Ctrl)f).pending);
    CHECK(b.dash.evidence((Ctrl)f).matched_requests == ev_before + 1);
    CHECK(b.tab5_value((Ctrl)f) == targets[f]);
    const auto& a = b.fe.committed;
    switch (f) {
      case 0: CHECK(a.mode[top] == 7 && a.mode[bot] == before.mode[bot]); break;
      case 1: CHECK(a.palette[top] == 43 && a.palette[bot] == before.palette[bot]); break;
      case 2: CHECK(a.photons[top] == 0.05f && a.photons[bot] == before.photons[bot]); break;
      case 3: CHECK(a.mode[bot] == 32 && a.mode[top] == before.mode[top]); break;
      case 4: CHECK(a.palette[bot] == 0 && a.palette[top] == before.palette[top]); break;
      case 5: CHECK(a.photons[bot] == 0.50f && a.photons[top] == before.photons[top]); break;
      case 6: CHECK(a.sensitivity == 1.70f); break;
      case 7: CHECK(a.edge_colours == 6); break;
      case 8: CHECK(a.auto_colour[top] && !a.auto_colour[bot]); break;
      case 9: CHECK(a.pilot == 2); break;
    }
    // Unrelated shared settings hold.
    if (f != 6) CHECK(a.sensitivity == before.sensitivity);
    if (f != 7) CHECK(a.edge_colours == before.edge_colours);
    if (f != 9) CHECK(a.pilot == before.pilot);
  }
  CHECK(b.s31.counters().applied == 10 && b.s31.counters().rejected[1] + b.s31.counters().rejected[2] +
                                              b.s31.counters().rejected[3] + b.s31.counters().rejected[4] == 0);
  // Knob detents through the Tab5's nudge (steps from receiver-confirmed state), both ends.
  for (int i = 0; i < 12; ++i) { CHECK(b.dash.nudge(b.link, Ctrl::TopBrightness, 1, b.now) || i >= 9); b.run(40); }
  CHECK(b.fe.committed.photons[top] == 1.0f && b.tab5_value(Ctrl::TopBrightness) == 16383);
  for (int i = 0; i < 3; ++i) { b.dash.nudge(b.link, Ctrl::BottomMode, 1, b.now); b.run(40); }
  CHECK(b.fe.committed.mode[bot] == 35 && b.tab5_value(Ctrl::BottomMode) == 35);
  for (int i = 0; i < 2; ++i) { b.dash.nudge(b.link, Ctrl::TopMode, -1, b.now); b.run(40); }
  CHECK(b.fe.committed.mode[top] == 39 && b.tab5_value(Ctrl::TopMode) == 39);  // 7 -> 3 -> 39 (wraps, skips gaps)
  CHECK(b.s31.counters().rejected[2] == 0);
}

void rejections() {
  Bench b;
  b.open();
  const unsigned w = b.fe.writes;
  struct Case { uint8_t field; uint16_t value; } cases[] = {
      {0, 17}, {3, 38}, {0, 40}, {1, 44}, {2, 1}, {5, 5175}, {6, 0}, {6, 16383}, {7, 7}, {8, 4}, {9, 3}};
  uint16_t tag = 500;
  for (const auto& c : cases) b.to_s31.push_back(enc({(uint8_t)(k1dash::OP_SET + c.field), tag++, c.value}));
  b.run(50);
  CHECK(b.fe.writes == w);
  CHECK(b.s31.counters().rejected[k1dash::RJ_INVALID] == sizeof(cases) / sizeof(cases[0]));
  // Every reject went out with the request's tag and reason 2.
  unsigned seen = 0;
  for (const auto& v : b.s31_wire) {
    if (v[4] >= 0x40 && v[4] < 0x4A) { ++seen; CHECK(v[13] * 128u + v[16] == 2); }
  }
  CHECK(seen == sizeof(cases) / sizeof(cases[0]));
  // Tag 0 and fields 10-15 cannot be answered: dropped, FE untouched.
  b.to_s31.push_back(enc({k1dash::OP_SET + 1, 0, 5}));
  b.to_s31.push_back(enc({k1dash::OP_SET + 0xA, 77, 1}));
  b.run(20);
  CHECK(b.fe.writes == w && b.s31.counters().malformed == 2);
}

void duplicate_set_is_idempotent() {
  Bench b;
  b.open();
  const auto set = enc({k1dash::OP_SET + 1, 321, 9});
  b.to_s31.push_back(set);
  b.run(20);
  const unsigned w = b.fe.writes;
  b.fe.committed.palette[0] = 11;  // someone else changes it afterwards
  b.to_s31.push_back(set);         // repeated delivery of the old request
  b.run(100);                      // tag-0 reports are paced at 50 ms per field
  CHECK(b.fe.writes == w && b.fe.committed.palette[0] == 11);  // no second action
  CHECK(b.s31.counters().duplicates == 1);
  unsigned applied = 0;
  for (const auto& v : b.s31_wire) {
    if (v[4] == 0x31 && v[7] * 128u + v[10] == 321) { ++applied; CHECK(v[13] * 128u + v[16] == 9); }
  }
  CHECK(applied == 2);  // the original outcome, preserved
  CHECK(b.tab5_value(Ctrl::TopPalette) == 11);  // the later local change was still reported
}

void local_changes_reach_tab5() {
  Bench b;
  b.open();
  const unsigned tx = b.dash.tx_count();
  b.fe.committed.palette[1] = 12;   // bottom palette from a G02 button
  b.fe.committed.pilot = 1;         // director config from the serial console
  b.fe.committed.photons[0] = 0.42f;  // off-ladder value from another path
  b.run(100);
  CHECK(b.tab5_value(Ctrl::BottomPalette) == 12 && b.tab5_value(Ctrl::AutoPilot) == 1);
  CHECK(b.tab5_value(Ctrl::TopBrightness) == k1dash::encode_brightness(0.42f));
  CHECK(b.dash.tx_count() == tx);  // the Tab5 sent nothing back: no feedback loop
  const size_t n = b.s31_wire.size();
  b.run(1000);
  CHECK(b.s31_wire.size() == n);  // no write storm on a quiet value
  // The next detent from an off-ladder value steps from the nearest physical step in log space
  // (0.42 is nearer 0.50 than 0.35, as k1fc::nearest also decides), then one step: 0.65.
  CHECK(b.dash.nudge(b.link, Ctrl::TopBrightness, 1, b.now));
  b.run(100);
  CHECK(b.fe.committed.photons[0] == 0.65f && b.tab5_value(Ctrl::TopBrightness) == 10347);
  // Rapid local reversal is coalesced and settles on the final value.
  for (int i = 0; i < 20; ++i) { b.fe.committed.palette[0] = (uint8_t)(i % 2 ? 5 : 6); b.step(5); }
  b.fe.committed.palette[0] = 5;
  b.run(200);
  CHECK(b.tab5_value(Ctrl::TopPalette) == 5);
  CHECK(b.s31.counters().changed < 3 + 30);  // at most one report per field per 50 ms
}

void competing_sources() {
  Bench b;
  b.open();
  // Tab5 asks for bottom brightness 0.80 while the K1 buttons move it to 0.25 at the same time.
  CHECK(b.dash.request(b.link, Ctrl::BottomBrightness, 12934, b.now));
  b.fe.committed.photons[1] = 0.25f;
  b.run(200);
  // Final agreement: whatever the FE holds is what the Tab5 shows.
  CHECK(b.tab5_value(Ctrl::BottomBrightness) == k1dash::encode_brightness(b.fe.committed.photons[1]));
  CHECK(!b.dash.value(Ctrl::BottomBrightness).pending);
}

void mode_settles_on_render() {
  Bench b;
  b.open();
  b.fe.frames_to_apply = 6;  // render applies 6 polls later
  CHECK(b.dash.request(b.link, Ctrl::TopMode, 11, b.now));
  b.step(5); b.step(5);
  CHECK(b.fe.mode_publishes == 1 && b.fe.committed.mode[0] == 8);
  CHECK(b.dash.value(Ctrl::TopMode).pending);  // no APPLIED before the edge shows it
  b.run(100);
  CHECK(b.fe.committed.mode[0] == 11 && b.tab5_value(Ctrl::TopMode) == 11 && !b.dash.value(Ctrl::TopMode).pending);
  CHECK(b.dash.evidence(Ctrl::TopMode).matched_requests == 1);
  // The render task drops the primary half (mode transition queued): REJECT 4, then the truth.
  b.fe.transition_blocks_primary = true;
  CHECK(b.dash.request(b.link, Ctrl::TopMode, 12, b.now));
  b.run(700);
  CHECK(b.fe.committed.mode[0] == 11 && b.s31.counters().rejected[k1dash::RJ_FAILED] == 1);
  CHECK(b.dash.last_rejection(Ctrl::TopMode) == 4 && b.tab5_value(Ctrl::TopMode) == 11);
  b.fe.transition_blocks_primary = false;
  // Two quick mode requests: the first is superseded (REJECT 3), the second settles.
  b.fe.frames_to_apply = 10;
  CHECK(b.dash.request(b.link, Ctrl::BottomMode, 20, b.now));
  b.run(15);
  CHECK(b.dash.request(b.link, Ctrl::BottomMode, 21, b.now));
  b.run(300);
  CHECK(b.fe.committed.mode[1] == 21 && b.tab5_value(Ctrl::BottomMode) == 21 && !b.dash.value(Ctrl::BottomMode).pending);
  CHECK(b.s31.counters().superseded == 1);
  // Both edges in one pass: the depth-one scene carries both.
  b.fe.frames_to_apply = 1;
  CHECK(b.dash.request(b.link, Ctrl::TopMode, 13, b.now));
  CHECK(b.dash.request(b.link, Ctrl::BottomMode, 14, b.now));
  b.run(100);
  CHECK(b.fe.committed.mode[0] == 13 && b.fe.committed.mode[1] == 14);
  CHECK(b.tab5_value(Ctrl::TopMode) == 13 && b.tab5_value(Ctrl::BottomMode) == 14);
}

void lost_ack_resync_and_late_reply() {
  Bench b;
  b.open();
  CHECK(b.dash.request(b.link, Ctrl::TopPalette, 30, b.now));
  const uint16_t lost_tag = (uint16_t)(b.tab5_wire.back()[7] * 128u + b.tab5_wire.back()[10]);
  CHECK(b.tab5_wire.back()[4] == k1dash::OP_SET + 1 && lost_tag != 0);
  b.drop_next_s31 = true;  // the APPLIED is lost on air
  b.run(50);
  CHECK(b.fe.committed.palette[0] == 30 && b.dash.value(Ctrl::TopPalette).pending);
  b.run(2100);  // Tab5 expires the request after 2000 ms and sends RESYNC
  CHECK(b.s31.counters().resync >= 1 && b.s31.counters().snapshots >= 2);
  CHECK(b.dash.synchronized() && b.tab5_value(Ctrl::TopPalette) == 30);
  // A late tagged reply from before the resync cannot overwrite the fresh snapshot.
  b.fe.committed.palette[0] = 31;
  b.run(100);
  CHECK(b.tab5_value(Ctrl::TopPalette) == 31);
  uint8_t late[17];
  k1dash::encode({k1dash::OP_APPLIED + 1, lost_tag, 30}, b.now, late);
  CHECK(!b.dash.ingest(late, 17, b.now));
  CHECK(b.tab5_value(Ctrl::TopPalette) == 31);
  // The Tab5 never repeats the expired SET.
  CHECK(b.dash.evidence(Ctrl::TopPalette).requests == 1);
}

void delivery_loss_restarts_snapshot() {
  Bench b;
  b.open();
  const unsigned snaps = b.s31.counters().snapshots;
  b.out.clear();
  b.s31.delivery_lost(b.now);  // transport reports a failed write; ring flushed
  b.run(50);
  CHECK(b.s31.counters().snapshots == snaps + 1 && b.dash.synchronized());
  // Outbound queue full when a snapshot is due: it waits instead of sending a partial one.
  b.out_capacity = 8;
  b.to_s31.push_back(enc({k1dash::OP_RESYNC, 0, 1023}));
  b.s31_receive();
  b.s31.poll(b.now);
  CHECK(b.out.empty() || b.out.size() >= 12);
  b.out_capacity = 32;
  b.run(50);
  CHECK(b.s31.counters().snapshots == snaps + 2 && b.dash.synchronized());
}

void disconnect_and_new_session() {
  Bench b;
  b.open(1);
  b.fe.committed.palette[0] = 9;
  b.s31.end();  // link down: nothing applies, nothing is sent
  b.tab5_ready = false;
  b.dash.reset();
  b.enc8.reset();
  const unsigned w = b.fe.writes;
  b.to_s31.push_back(enc({k1dash::OP_SET + 1, 40, 22}));  // stale command from the old link
  b.run(200);
  CHECK(b.fe.writes == w && b.fe.committed.palette[0] == 9);
  const size_t n = b.s31_wire.size();
  b.run(2000);
  CHECK(b.s31_wire.size() == n);  // no phantom traffic while the Tab5 is away
  // Reconnect: new HELLO, fresh snapshot with the current values.
  b.tab5_ready = true;
  b.open(2);
  CHECK(b.dash.synchronized() && b.tab5_value(Ctrl::TopPalette) == 9);
  // An old-session SET tag reused by the new session is a new request, not a duplicate.
  CHECK(b.dash.request(b.link, Ctrl::TopPalette, 10, b.now));
  b.run(50);
  CHECK(b.fe.committed.palette[0] == 10 && b.tab5_value(Ctrl::TopPalette) == 10);
}

void snapshot_held_for_unknown_value() {
  Bench b;
  b.fe.committed.mode[1] = 17;  // EMBER_V2 is not selectable: the Tab5 would reject the snapshot
  b.s31.begin(1, b.now);
  b.run(300);
  CHECK(b.s31.state() == k1dash::State::Open && !b.s31.synced() && b.s31.counters().snapshot_blocked > 0);
  CHECK(!b.dash.synchronized());
  b.fe.committed.mode[1] = 18;
  b.run(50);
  CHECK(b.s31.synced() && b.dash.synchronized() && b.tab5_value(Ctrl::BottomMode) == 18);
}

void repeat_welcome_resends_snapshot() {
  // A retried HELLO resets the Tab5's Home state; if our snapshot reached it before it re-negotiated,
  // it was dropped. The WELCOME that follows must bring a fresh snapshot (review fix, 5 Dec 2026).
  Bench b;
  b.open();
  const unsigned snaps = b.s31.counters().snapshots;
  b.dash.reset();  // Tab5 lost its Home state (as after a second HELLO)
  b.to_s31.push_back(enc({k1dash::OP_WELCOME, 128, 1023}));
  b.run(50);
  CHECK(b.s31.counters().snapshots == snaps + 1 && b.s31.counters().welcome_dup == 1);
}

void set_before_snapshot_is_unavailable() {
  Bench b;
  b.s31.begin(1, b.now);
  b.s31_radio();
  b.to_s31.push_back(enc({k1dash::OP_SET + 7, 3, 1}));
  b.s31_receive();
  CHECK(b.fe.writes == 0 && b.s31.counters().rejected[k1dash::RJ_UNAVAILABLE] == 1);
}

// Outbound reply coalescing (k1dash::coalesce_index). Queue entries are {op, tag, eligible},
// index 0 = oldest (possibly in flight).
struct Q { uint8_t op; uint16_t tag; bool ok; };
int coalesce(const std::vector<Q>& q, uint8_t op, uint16_t tag) {
  return k1dash::coalesce_index((unsigned)q.size(), op, tag, [&](unsigned i) { return q[i].op; },
                                [&](unsigned i) { return q[i].tag; }, [&](unsigned i) { return q[i].ok; });
}
void reply_coalescing() {
  const uint8_t A5 = k1dash::OP_APPLIED + 5, R5 = k1dash::OP_REJECT + 5, A2 = k1dash::OP_APPLIED + 2;
  // Review finding (6 Dec): [head, APPLIED tag5 V1, tag-0 V1] + APPLIED tag7 V3 must APPEND. The old
  // search skipped the tag-0 report and overwrote APPLIED tag5, putting V3 ahead of the older tag-0 V1.
  CHECK(coalesce({{A2, 9, true}, {A5, 5, true}, {A5, 0, true}}, A5, 7) == -1);
  // Same op, same tag class, nothing newer for the field: replace it.
  CHECK(coalesce({{A2, 9, true}, {A5, 5, true}}, A5, 7) == 1);
  CHECK(coalesce({{A2, 9, true}, {A5, 0, true}}, A5, 0) == 1);
  // Other fields in between do not matter.
  CHECK(coalesce({{A2, 9, true}, {A5, 5, true}, {A2, 3, true}}, A5, 7) == 1);
  // A REJECT never overwrites an APPLIED for the field (the applied value would never reach the Tab5).
  CHECK(coalesce({{A2, 9, true}, {A5, 5, true}}, R5, 7) == -1);
  // Never replace the head (index 0 may be in flight).
  CHECK(coalesce({{A5, 5, true}}, A5, 7) == -1);
  // Never cross a snapshot / HELLO record.
  CHECK(coalesce({{A2, 9, true}, {A5, 5, true}, {k1dash::OP_SNAP_COMMIT, 4, true}}, A5, 7) == -1);
  // Records of the other channel or a stale link generation are skipped, not matched or blocking.
  CHECK(coalesce({{A2, 9, true}, {A5, 5, true}, {A5, 0, false}}, A5, 7) == 1);
  // Non-reply records are never coalesced.
  CHECK(coalesce({{A2, 9, true}, {k1dash::OP_HELLO, 128, true}}, k1dash::OP_HELLO, 128) == -1);
}
}  // namespace

int main() {
  reply_coalescing();
  golden_bytes();
  malformed_records();
  ladders_and_catalogue();
  identity();
  handshake_and_snapshot();
  hello_retry_and_bad_welcome();
  ten_controls(true);
  ten_controls(false);  // top/bottom swapped onto secondary/primary
  rejections();
  duplicate_set_is_idempotent();
  local_changes_reach_tab5();
  competing_sources();
  mode_settles_on_render();
  lost_ack_resync_and_late_reply();
  delivery_loss_restarts_snapshot();
  disconnect_and_new_session();
  snapshot_held_for_unknown_value();
  set_before_snapshot_is_unavailable();
  repeat_welcome_resends_snapshot();
  std::printf("%s dashboard host: %d checks, %d failed\n", g_fail ? "FAIL" : "PASS", g_checks, g_fail);
  return g_fail ? 1 : 0;
}
