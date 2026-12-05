// SPDX-License-Identifier: Apache-2.0
// Two-sided host test for the S31 receiver's Home v1 + Effects v1 sessions against the production
// Tab5 0.1.11 codecs (dashboard_midi.cpp, effects_midi.cpp, enc8_midi.cpp), sharing one link and
// one outbound queue as on the device. Built and run by run_enc8_host_tests.py.
#include "k1_fe_dashboard_v1.h"
#include "k1_fe_effects_v1.h"
#include "k1_enc8_identity_v1.h"

#include "ssq/dashboard_midi.hpp"
#include "ssq/effects_midi.hpp"
#include "ssq/enc8_midi.hpp"

#include <cmath>
#include <cstdio>
#include <cstring>
#include <deque>
#include <vector>

namespace {
int g_fail = 0, g_checks = 0;
#define CHECK(c)                                                       \
  do {                                                                 \
    ++g_checks;                                                        \
    if (!(c)) {                                                        \
      ++g_fail;                                                        \
      std::printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #c);         \
    }                                                                  \
  } while (0)

using k1dash::Record;
using Bytes = std::vector<uint8_t>;
using Edge = ssq::EffectEdge;
constexpr uint8_t BF = k1dash::kHomeStatus, BE = k1dash::kEffectsStatus;

struct Fe {  // FE model: Home state (channel terms) + effects per edge (0 top = primary)
  k1dash::FeState home{};
  k1fx::FxState fx{};
  bool blocked[2][8]{};
  unsigned writes = 0;
  Fe() {
    home.mode[0] = 8; home.mode[1] = 14; home.palette[0] = 2; home.palette[1] = 40;
    home.photons[0] = 0.8f; home.photons[1] = 1.0f; home.sensitivity = 2.4f; home.edge_colours = 3;
    home.auto_colour[0] = home.auto_colour[1] = true;
    fx.look[0] = 1; fx.look[1] = 255;  // bottom inherits top
    for (int e = 0; e < 2; ++e) {
      fx.mood[e] = 0.5f; fx.chroma[e] = 0.25f; fx.saturation[e] = 1.0f;
      fx.prism[e] = 1.75f; fx.contrast[e] = e ? 10.0f : 2.0f;
    }
    fx.reverse[1] = true;
  }
  k1dash::FeOps home_ops() {
    k1dash::FeOps o{};
    o.ctx = this;
    o.read = [](void* c, k1dash::FeState* s) { *s = static_cast<Fe*>(c)->home; };
    o.mode_enabled = [](void*, uint8_t m) { return k1dash::mode_listed(m); };
    o.set_mode = [](void* c, bool sec, uint8_t m) { static_cast<Fe*>(c)->home.mode[sec] = m; return true; };
    o.set_palette = [](void* c, bool sec, uint8_t p) { static_cast<Fe*>(c)->home.palette[sec] = p; return true; };
    o.set_photons = [](void* c, bool sec, float v) { static_cast<Fe*>(c)->home.photons[sec] = v; return true; };
    o.set_sensitivity = [](void* c, float v) { static_cast<Fe*>(c)->home.sensitivity = v; return true; };
    o.set_edge_colours = [](void* c, uint8_t v) { static_cast<Fe*>(c)->home.edge_colours = v; return true; };
    o.set_auto_colour = [](void* c, bool p, bool s) { auto& f = *static_cast<Fe*>(c); f.home.auto_colour[0] = p; f.home.auto_colour[1] = s; return true; };
    o.set_pilot = [](void* c, uint8_t v) { static_cast<Fe*>(c)->home.pilot = v; return true; };
    return o;
  }
  k1fx::FxOps fx_ops() {
    k1fx::FxOps o{};
    o.ctx = this;
    o.read = [](void* c, k1fx::FxState* s) { *s = static_cast<Fe*>(c)->fx; };
    o.set = [](void* c, unsigned e, unsigned s, unsigned a) -> uint8_t {
      auto& f = *static_cast<Fe*>(c);
      if (f.blocked[e][s]) return k1dash::RJ_UNAVAILABLE;
      ++f.writes;
      switch (s) {
        case k1fx::S_LOOK: f.fx.look[e] = (uint8_t)a; break;
        case k1fx::S_MOOD: f.fx.mood[e] = k1fx::unit_value(a); break;
        case k1fx::S_CHROMA: f.fx.chroma[e] = k1fx::unit_value(a); break;
        case k1fx::S_SATURATION: f.fx.saturation[e] = k1fx::unit_value(a); break;
        case k1fx::S_PRISM: f.fx.prism[e] = a * 0.25f; break;
        case k1fx::S_CONTRAST: f.fx.contrast[e] = (float)a; break;
        case k1fx::S_INCANDESCENT: f.fx.incandescent[e] = a != 0; break;
        default: f.fx.reverse[e] = a != 0; break;
      }
      return 0;
    };
    return o;
  }
};

struct Bench {
  Fe fe;
  k1dash::Session home;
  k1fx::EffectsSession fx;
  struct Out { Record r; uint8_t status; };
  std::deque<Out> out;
  unsigned capacity = 32;
  bool drop_next = false;
  std::vector<Bytes> s31_wire, tab5_wire;
  std::deque<Bytes> to_s31;
  ssq::DashboardMidi dash;
  ssq::EffectsMidi tfx;
  ssq::Enc8Midi enc8;
  ssq::Link link{};
  bool ready = true;
  uint32_t now = 5000;
  unsigned rx_malformed = 0;
  struct Ctx { Bench* b; uint8_t status; } home_ctx{this, BF}, fx_ctx{this, BE};

  static bool emit(void* p, const Record& r) {
    auto& c = *static_cast<Ctx*>(p);
    if (c.b->out.size() >= c.b->capacity) return false;
    c.b->out.push_back({r, c.status});
    return true;
  }
  static unsigned space(void* p) { auto& c = *static_cast<Ctx*>(p); return c.b->capacity - (unsigned)c.b->out.size(); }
  explicit Bench(bool offer_effects = true) {
    k1dash::Session::Config hc;
    hc.snapshot_min_space = 28;  // as the binding: bursts only into a drained queue
    home.configure(hc, fe.home_ops(), {&home_ctx, emit, space});
    k1fx::EffectsSession::Config fc;
    fc.snapshot_min_space = 28;
    fx.configure(fc, fe.fx_ops(), {&fx_ctx, emit, space});
    link.context = this;
    link.ready = [](void* p) { return static_cast<Bench*>(p)->ready; };
    link.send = [](void* p, const uint8_t* b, unsigned n) {
      auto& s = *static_cast<Bench*>(p);
      if (!s.ready || (!ssq::enc8_command_packet(b, n) && !ssq::dashboard_command_packet(b, n) &&
                       !ssq::effects_command_packet(b, n))) return false;
      s.tab5_wire.emplace_back(b, b + n);
      s.to_s31.emplace_back(b, b + n);
      return true;
    };
    offer_ = offer_effects;
  }
  bool offer_ = true;
  void radio() {  // one record per write, both channels in queue order (at most 4 per tick)
    for (int n = 0; n < 4 && !out.empty(); ++n) {
      const Out o = out.front();
      out.pop_front();
      uint8_t w[17];
      k1dash::encode(o.r, now, w, o.status);
      s31_wire.emplace_back(w, w + 17);
      if (drop_next) { drop_next = false; continue; }
      enc8.ingest(w, 17, now);
      dash.ingest(w, 17, now);
      tfx.ingest(w, 17, now);
    }
  }
  void receive() {
    while (!to_s31.empty()) {
      const Bytes v = to_s31.front();
      to_s31.pop_front();
      Record r{};
      if (k1dash::decode(v.data(), v.size(), &r, BF) && k1dash::tab5_to_s31(r)) { home.on_record(r, now); continue; }
      if (k1dash::decode(v.data(), v.size(), &r, BE)) { fx.on_record(r, now); continue; }
      ++rx_malformed;
    }
  }
  void step() {
    now += 5;
    dash.tick(link, now);
    tfx.tick(link, now);
    enc8.tick(link, now);
    receive();
    home.poll(now);
    fx.poll(now);
    radio();
  }
  void run(uint32_t ms) { for (uint32_t t = 0; t < ms; t += 5) step(); }
  void open(uint32_t gen = 1) {
    home.begin(gen, now);
    fx.begin(gen, now, offer_);
    run(400);
  }
  unsigned tval(Edge e, unsigned s) const { return tfx.value(e, s).received; }
};

Bytes hex(const char* s) {
  Bytes v; unsigned x; int n;
  while (std::sscanf(s, "%x%n", &x, &n) == 1) { v.push_back((uint8_t)x); s += n; }
  return v;
}
Bytes enc(const Record& r, uint8_t st = BE) { uint8_t w[17]; k1dash::encode(r, 0, w, st); return Bytes(w, w + 17); }

void golden() {
  CHECK(enc({k1fx::OP_HELLO, 128, 3}) == hex("80 80 BE 73 01 80 74 01 80 75 00 80 76 00 80 77 03"));
  CHECK(enc({k1fx::OP_WELCOME, 128, 3}) == hex("80 80 BE 73 02 80 74 01 80 75 00 80 76 00 80 77 03"));
  CHECK(enc({k1fx::OP_BEGIN_BOTTOM, 1, 255}) == hex("80 80 BE 73 06 80 74 00 80 75 01 80 76 01 80 77 7F"));
  CHECK(enc({0x18, 1, 255}) == hex("80 80 BE 73 18 80 74 00 80 75 01 80 76 01 80 77 7F"));
  CHECK(enc({0x2F, 1, 1}) == hex("80 80 BE 73 2F 80 74 00 80 75 01 80 76 00 80 77 01"));
  CHECK(enc({0x3F, 1, 1}) == hex("80 80 BE 73 3F 80 74 00 80 75 01 80 76 00 80 77 01"));
  Record r{};
  const Bytes h = enc({k1fx::OP_WELCOME, 128, 3});
  CHECK(!k1dash::decode(h.data(), 17, &r, BF));  // channels never cross
}

void grid_against_tab5() {
  for (unsigned e = 0; e < 2; ++e) {
    for (unsigned s = 1; s <= 5; ++s) {
      const unsigned n = k1fx::grid_n(s);
      for (unsigned j = 0; j <= n; ++j) {
        const uint16_t raw = k1fx::encode_grid(j, n);
        const Bytes set = enc({(uint8_t)(k1fx::OP_SET + e * 8 + s), 7, raw});
        const bool tab5 = ssq::effects_command_packet(set.data(), 17);
        const bool mine = k1fx::set_index(e, s, raw) == (int)j;
        CHECK(tab5 == mine);
        CHECK(mine == (j <= k1fx::max_index(e, s)));
        // Stored physical value reads back as exactly the grid integer.
        const double native = s == 4 ? j * 0.25f : (s == 5 ? (double)j : (double)(j / 100.0f));
        CHECK(k1fx::encode_native(native, s >= 4 ? 10.0 : 1.0) == raw);
        if (raw > 0 && raw < 16383) {
          const Bytes off = enc({(uint8_t)(k1fx::OP_SET + e * 8 + s), 7, (uint16_t)(raw + 1)});
          CHECK(!ssq::effects_command_packet(off.data(), 17) && k1fx::set_index(e, s, raw + 1) < 0);
        }
      }
    }
    for (unsigned v = 0; v < 260; ++v) {
      CHECK(k1fx::valid_observation(e, 0, v) == (v < 8 || (e == 1 && v == 255)));
    }
  }
}

void identity() {
  uint8_t id[36] = {0x08, 0xe0, 1, 2, 0, 0, 0, 0, 0x78, 0xfb, 0x9a, 0xf9, 0x86, 0xda, 0x36, 0x92,
                    0x2f, 0xae, 0x33, 0xcb, 0x09, 0xde, 0x3b, 0x4b, 0x0f, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0};
  K1Enc8IdentityV1 d{};
  CHECK(k1_enc8_identity_decode(id, 36, &d) == K1_ENC8_IDENTITY_OK && k1_enc8_identity_validate_for_k1(&d) == K1_ENC8_IDENTITY_OK);
  CHECK(k1dash::identity_admits(d.protocol_major, d.protocol_minor, d.capability_bits, true));  // 0.1.11 Home
  CHECK(k1fx::identity_offers(d.protocol_major, d.protocol_minor, d.capability_bits, true));    // 0.1.11 Effects
  CHECK(!k1fx::identity_offers(1, 1, 7, true));   // 0.1.10: Home only
  CHECK(!k1fx::identity_offers(1, 2, 7, true));   // no bit 3
  CHECK(!k1fx::identity_offers(1, 2, 0xF, false));
}

void both_profiles_and_26_controls() {
  Bench b;
  b.open();
  CHECK(b.dash.synchronized() && b.tfx.synchronized(Edge::Top) && b.tfx.synchronized(Edge::Bottom));
  CHECK(b.tval(Edge::Bottom, 0) == 255 && b.tval(Edge::Top, 0) == 1);  // Bottom Look inherits
  CHECK(b.tval(Edge::Bottom, 5) == 16383 && b.tval(Edge::Top, 4) == k1fx::encode_grid(7, 40));
  // Home: ten controls (one change each) in the combined session.
  const unsigned home_t[10] = {7, 43, 0, 32, 0, 7760, 1317, 6, 1, 2};
  for (unsigned f = 0; f < 10; ++f) {
    CHECK(b.dash.request(b.link, (ssq::DashboardControl)f, home_t[f], b.now));
    b.run(60);
    CHECK(!b.dash.value((ssq::DashboardControl)f).pending && b.dash.value((ssq::DashboardControl)f).received == home_t[f]);
  }
  // Effects: sixteen controls, each changing only its own edge and slot.
  const unsigned look_t[2] = {6, 0};
  for (unsigned e = 0; e < 2; ++e) {
    const Edge edge = e ? Edge::Bottom : Edge::Top;
    const unsigned targets[8] = {look_t[e], k1fx::encode_grid(33, 100), k1fx::encode_grid(90, 100), k1fx::encode_grid(0, 100),
                                 k1fx::encode_grid(e ? 40u : 32u, 40), k1fx::encode_grid(e ? 3u : 8u, 10), 1, e ? 0u : 1u};
    for (unsigned s = 0; s < 8; ++s) {
      const k1fx::FxState before = b.fe.fx;
      CHECK(b.tfx.request(b.link, edge, s, targets[s], b.now));
      b.run(60);
      CHECK(!b.tfx.value(edge, s).pending && b.tval(edge, s) == targets[s]);
      CHECK(b.tfx.evidence(edge, s).matched_requests == 1);
      const unsigned o = 1 - e;  // the other edge holds
      CHECK(b.fe.fx.look[o] == before.look[o] && b.fe.fx.mood[o] == before.mood[o] && b.fe.fx.prism[o] == before.prism[o] &&
            b.fe.fx.contrast[o] == before.contrast[o] && b.fe.fx.reverse[o] == before.reverse[o]);
    }
  }
  CHECK(b.fe.fx.prism[0] == 8.0f && b.fe.fx.prism[1] == 10.0f && b.fe.fx.contrast[0] == 8 && b.fe.fx.contrast[1] == 3);
  CHECK(b.fe.fx.mood[1] == 0.33f && b.fe.fx.look[0] == 6 && b.fe.fx.look[1] == 0 && b.fe.fx.reverse[1] == false);
  CHECK(b.home.counters().applied == 10 && b.fx.counters().applied == 16);
  CHECK(b.rx_malformed == 0);
}

void edge_limits_and_look() {
  Bench b;
  b.open();
  // Top Prism/Contrast SET above 8 is not a Tab5 target and the receiver refuses it too.
  b.to_s31.push_back(enc({(uint8_t)(k1fx::OP_SET + 4), 900, k1fx::encode_grid(36, 40)}));
  b.to_s31.push_back(enc({(uint8_t)(k1fx::OP_SET + 5), 901, k1fx::encode_grid(9, 10)}));
  b.to_s31.push_back(enc({(uint8_t)(k1fx::OP_SET + 0), 902, 255}));  // Top cannot inherit
  b.to_s31.push_back(enc({(uint8_t)(k1fx::OP_SET + 8), 903, 8}));    // Look 8 does not exist
  b.run(40);
  CHECK(b.fx.counters().rejected[k1dash::RJ_INVALID] == 4 && b.fe.writes == 0);
  // Externally stored Top Prism 9.0 reads back unclipped; a positive Tab5 turn leaves it, negative -> 8.
  b.fe.fx.prism[0] = 9.0f;
  b.run(100);
  CHECK(b.tval(Edge::Top, 4) == k1fx::encode_grid(36, 40));
  CHECK(!b.tfx.nudge(b.link, Edge::Top, 4, 1, b.now) || b.fe.fx.prism[0] == 9.0f);
  b.run(60);
  CHECK(b.fe.fx.prism[0] == 9.0f);
  CHECK(b.tfx.nudge(b.link, Edge::Top, 4, -1, b.now));
  b.run(60);
  CHECK(b.fe.fx.prism[0] == 8.0f && b.tval(Edge::Top, 4) == k1fx::encode_grid(32, 40));
  // Bottom Look cycles with Inherit before 0; a Top Look change keeps Bottom at 255.
  b.fe.fx.look[1] = 0;
  b.run(100);
  CHECK(b.tfx.nudge(b.link, Edge::Bottom, 0, -1, b.now));
  b.run(60);
  CHECK(b.fe.fx.look[1] == 255 && b.tval(Edge::Bottom, 0) == 255);
  CHECK(b.tfx.request(b.link, Edge::Top, 0, 4, b.now));
  b.run(60);
  CHECK(b.fe.fx.look[0] == 4 && b.fe.fx.look[1] == 255 && b.tval(Edge::Bottom, 0) == 255);
  // A product block returns REJECT 3 and changes nothing.
  b.fe.blocked[0][4] = true;
  const float p = b.fe.fx.prism[0];
  CHECK(b.tfx.request(b.link, Edge::Top, 4, k1fx::encode_grid(4, 40), b.now));
  b.run(60);
  CHECK(b.fe.fx.prism[0] == p && b.tfx.last_rejection(Edge::Top, 4) == 3);
  CHECK(b.tval(Edge::Top, 4) == k1fx::encode_grid(32, 40));
}

void local_changes_and_independent_resync() {
  Bench b;
  b.open();
  const unsigned tx = b.tfx.tx_count();
  b.fe.fx.saturation[1] = 0.42f;  // off-grid value from another path
  b.fe.fx.incandescent[0] = true;
  b.run(200);
  CHECK(b.tval(Edge::Bottom, 3) == k1fx::encode_native(0.42f, 1.0) && b.tval(Edge::Top, 6) == 1);
  CHECK(b.tfx.tx_count() == tx);
  const unsigned top_snaps = b.fx.counters().snapshots[0], bot_snaps = b.fx.counters().snapshots[1];
  b.to_s31.push_back(enc({k1fx::OP_RESYNC_BOTTOM, 0, 255}));
  b.run(100);
  CHECK(b.fx.counters().snapshots[1] == bot_snaps + 1 && b.fx.counters().snapshots[0] == top_snaps);
  CHECK(b.tfx.synchronized(Edge::Top) && b.tfx.synchronized(Edge::Bottom));
  const size_t n = b.s31_wire.size();
  b.run(2000);
  CHECK(b.s31_wire.size() == n);  // quiet: no traffic
}

void lost_ack_reconnect() {
  Bench b;
  b.open(1);
  CHECK(b.tfx.request(b.link, Edge::Bottom, 7, 0, b.now));  // Direction -> Normal
  const Bytes set = b.tab5_wire.back();
  b.drop_next = true;  // APPLIED lost on air
  b.run(40);
  CHECK(b.fe.fx.reverse[1] == false && b.tfx.value(Edge::Bottom, 7).pending);
  b.run(2200);  // Tab5 expires the field, asks for a Bottom refresh, never repeats the SET
  CHECK(!b.tfx.value(Edge::Bottom, 7).pending && b.tval(Edge::Bottom, 7) == 0);
  CHECK(b.fx.counters().resync[1] >= 1);
  // Disconnect with an edit in flight: the old edit cannot land after reconnect.
  CHECK(b.tfx.request(b.link, Edge::Top, 7, 1, b.now));
  const Bytes pending_set = b.tab5_wire.back();
  b.home.end(); b.fx.end();
  b.ready = false; b.dash.reset(); b.tfx.reset(); b.enc8.reset();
  b.to_s31.clear();  // the binding drops records of the old generation; replay it after the new link opens
  b.run(500);
  b.ready = true;
  b.open(2);
  CHECK(b.dash.synchronized() && b.tfx.synchronized(Edge::Top) && b.tfx.synchronized(Edge::Bottom));
  CHECK(b.fe.fx.reverse[0] == false && b.tval(Edge::Top, 7) == 0);
  // The next turn works on the new link.
  CHECK(b.tfx.request(b.link, Edge::Top, 7, 1, b.now));
  b.run(60);
  CHECK(b.fe.fx.reverse[0] == true && b.tval(Edge::Top, 7) == 1);
  (void)set; (void)pending_set;
}

void declined_effects_keeps_home() {
  Bench b(false);
  b.open();
  CHECK(b.fx.declined() && b.fx.counters().hello_sent == 0);
  CHECK(b.dash.synchronized() && !b.tfx.negotiated());
  for (const auto& w : b.s31_wire) CHECK(w[2] == BF);  // nothing on channel 15
}
}  // namespace

int main() {
  golden();
  grid_against_tab5();
  identity();
  both_profiles_and_26_controls();
  edge_limits_and_look();
  local_changes_and_independent_resync();
  lost_ack_reconnect();
  declined_effects_keeps_home();
  std::printf("%s effects host: %d checks, %d failed\n", g_fail ? "FAIL" : "PASS", g_checks, g_fail);
  return g_fail ? 1 : 0;
}
