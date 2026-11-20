// Host proof for the K1 A/B bench colour shift (visual/k1_ab_hue_core.h).
// The production process_color_shift() text is extracted by the pytest driver
// into prod_shift.h and compiled twice: once as today's rule (leg::) and once
// with K1_HUE_DRIVE_EQ_V1 (eq::). The A/B core is checked against both.
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <FixedPointsCommon.h>
#include "k1_ab_hue_core.h"

#define SPECTRAL_HISTORY_LENGTH 5

static int g_fail = 0;
#define CHECK(cond, ...) do { if (!(cond)) { std::printf("FAIL: " __VA_ARGS__); std::printf("\n"); g_fail = 1; } } while (0)

#define K1_AB_PROD_GLOBALS                                                   \
  int16_t spectral_history_index = 1;                                        \
  SQ15x16 novelty_curve[SPECTRAL_HISTORY_LENGTH];                            \
  bool silence = false;                                                      \
  SQ15x16 hue_position = 0.0;                                                \
  SQ15x16 hue_shift_speed = 0.0;                                             \
  SQ15x16 hue_push_direction = -1.0;                                         \
  SQ15x16 hue_destination = 0.0;                                             \
  SQ15x16 hue_shifting_mix = -0.35;                                          \
  SQ15x16 hue_shifting_mix_target = 1.0;                                     \
  uint32_t rng = K1_AB_HUE_RNG_SEED;                                         \
  inline float random_float() { return k1_ab_rng_float(rng); }               \
  inline SQ15x16 fabs_fixed(SQ15x16 input) {                                 \
    if (input < SQ15x16(0.0)) { input *= SQ15x16(-1.0); }                    \
    return input;                                                            \
  }                                                                          \
  inline void feed(float nv) { novelty_curve[0] = SQ15x16(nv); spectral_history_index = 1; }

namespace leg {
K1_AB_PROD_GLOBALS
#include "prod_shift.h"
}
#define K1_HUE_DRIVE_EQ_V1
namespace eq {
K1_AB_PROD_GLOBALS
#include "prod_shift.h"
}
#undef K1_HUE_DRIVE_EQ_V1

// Deterministic novelty sources (spiky, exponential, tied plateaus, music-like).
struct Lcg {
  uint32_t s;
  float u() { s = s * 1664525u + 1013904223u; return (s >> 8) * (1.0f / 16777216.0f); }
};
static float novelty(int kind, Lcg& g, int frame) {
  const float u = g.u();
  switch (kind) {
    case 0: return u * u * u * u * u * u;                       // spiky: most frames low
    case 1: return -logf(1.0f - u * 0.999f) * 0.12f;           // exponential tail
    case 2: return (u < 0.8f) ? 0.0f : floorf(u * 8.0f) * 0.125f; // ties: 80% exact zeros + 2 hit levels
    default: {                                                  // music-like: noise + beat spikes
      const float base = 0.02f + 0.03f * u;
      return (frame % 47 == 0 || frame % 47 == 23) ? base + 0.6f + 0.3f * g.u() : base;
    }
  }
}
static const char* kind_name(int k) {
  static const char* n[] = { "spiky", "exponential", "tied-plateaus", "music-like" };
  return n[k];
}

// Advance two channels on one shared analysis, as k1_ab_colour_shift_tick() does.
static void tick(K1AbHueChannel ch[2], K1AbNoveltyRank& rank, float nv, bool a_on, bool b_on) {
  const SQ15x16 n = SQ15x16(nv);
  k1_ab_rank_update(rank, float(n), false);
  const SQ15x16 legacy = k1_ab_legacy_target(n);
  if (a_on) k1_ab_hue_step(ch[0], legacy, rank); else k1_ab_hue_rest(ch[0]);
  if (b_on) k1_ab_hue_step(ch[1], legacy, rank); else k1_ab_hue_rest(ch[1]);
}

static bool same(const K1AbHueChannel& a, const K1AbHueChannel& b) {
  return a.position.getInternal() == b.position.getInternal() &&
         a.mix.getInternal() == b.mix.getInternal() &&
         a.shift_speed.getInternal() == b.shift_speed.getInternal();
}

int main(int argc, char** argv) {
  const int FRAMES = 120000;

  // 1. drive 0 == today's rule; drive 1 == the K1_HUE_DRIVE_EQ_V1 rule. Exact,
  //    on every frame. One source per process: the production copies keep
  //    function-static state, so each source needs a fresh process.
  if (argc > 1) {
    const int kind = std::atoi(argv[1]);
    Lcg g{ 12345u + uint32_t(kind) };
    K1AbHueChannel d0, d1;
    d1.drive = 1;
    K1AbNoveltyRank rank;
    int mism0 = -1, mism1 = -1;
    for (int f = 0; f < FRAMES; f++) {
      const float nv = novelty(kind, g, f);
      leg::feed(nv); leg::process_color_shift();
      eq::feed(nv);  eq::process_color_shift();
      const SQ15x16 n = SQ15x16(nv);
      k1_ab_rank_update(rank, float(n), false);
      const SQ15x16 legacy = k1_ab_legacy_target(n);
      k1_ab_hue_step(d0, legacy, rank);
      k1_ab_hue_step(d1, legacy, rank);
      if (mism0 < 0 && (d0.position.getInternal() != leg::hue_position.getInternal() ||
                        d0.mix.getInternal() != leg::hue_shifting_mix.getInternal())) mism0 = f;
      if (mism1 < 0 && (d1.position.getInternal() != eq::hue_position.getInternal() ||
                        d1.mix.getInternal() != eq::hue_shifting_mix.getInternal())) mism1 = f;
    }
    CHECK(mism0 < 0, "drive 0 departs from today's process_color_shift at frame %d (%s)", mism0, kind_name(kind));
    CHECK(mism1 < 0, "drive 1 departs from the K1_HUE_DRIVE_EQ_V1 rule at frame %d (%s)", mism1, kind_name(kind));
    std::printf("EXACT %-13s drive0==today:%s drive1==EQ:%s over %d frames\n", kind_name(kind),
                mism0 < 0 ? "yes" : "NO", mism1 < 0 ? "yes" : "NO", FRAMES);
    std::printf(g_fail ? "RESULT FAIL\n" : "RESULT PASS\n");
    return g_fail;
  }

  // 2. drive 1 and drive 2 have equal mean advance on the same input.
  for (int kind = 0; kind < 4; kind++) {
    Lcg g{ 777u + uint32_t(kind) };
    K1AbNoveltyRank rank;
    double s1 = 0.0, s2 = 0.0;
    int n = 0;
    for (int f = 0; f < FRAMES; f++) {
      k1_ab_rank_update(rank, novelty(kind, g, f), false);
      if (f < 256) continue;  // ring not yet full
      s1 += k1_ab_ranked_advance(1, rank.pct, rank.wake);
      s2 += k1_ab_ranked_advance(2, rank.pct, rank.wake);
      n++;
    }
    const double ratio = (s1 > 0.0) ? s2 / s1 : 0.0;
    std::printf("MEAN  %-13s drive1=%.4e drive2=%.4e ratio=%.4f\n", kind_name(kind), s1 / n, s2 / n, ratio);
    const bool tied = (kind == 2);
    if (!tied) {
      CHECK(std::fabs(ratio - 1.0) <= 0.03, "drive 2 / drive 1 mean ratio %.4f outside 3%% (%s)", ratio, kind_name(kind));
    } else {
      // Heavy ties: every tied frame shares one mid-rank pct, so ranks are not
      // uniform and the 4.5 * pct^8 equivalence only holds approximately.
      CHECK(ratio > 0.5 && ratio < 1.5, "tied-input ratio %.4f implausible", ratio);
    }
  }

  // 3. Equal settings → both edges identical (boot = today's shared phase).
  {
    Lcg g{ 99u };
    K1AbHueChannel ch[2];
    K1AbNoveltyRank rank;
    int diverge = -1;
    for (int f = 0; f < FRAMES; f++) {
      tick(ch, rank, novelty(3, g, f), true, true);
      if (diverge < 0 && !same(ch[0], ch[1])) diverge = f;
    }
    CHECK(diverge < 0, "edges diverge at frame %d on equal settings", diverge);
    std::printf("BOOT  equal settings: edges identical for %d frames: %s\n", FRAMES, diverge < 0 ? "yes" : "NO");
  }

  // 4. Edge A's settings never change edge B's output. Run 1: A at defaults.
  //    Run 2: A cycles every drive, speed, map and its auto switch. B fixed.
  {
    Lcg g1{ 4242u }, g2{ 4242u };
    K1AbHueChannel r1[2], r2[2];
    K1AbNoveltyRank k1r, k2r;
    r1[1].drive = 2; r1[1].pal_map = 1; r1[1].speed_mult = 1.5f;
    r2[1] = r1[1];
    int diverge = -1;
    for (int f = 0; f < FRAMES; f++) {
      const int phase = (f / 9000) % 6;
      r2[0].drive = uint8_t(phase % 3);
      r2[0].speed_mult = 0.25f + 2.0f * float(phase);
      r2[0].pal_map = uint8_t(phase & 1);
      const bool a_on2 = (phase != 4);
      tick(r1, k1r, novelty(3, g1, f), true, true);
      tick(r2, k2r, novelty(3, g2, f), a_on2, true);
      if (diverge < 0 && !same(r1[1], r2[1])) diverge = f;
    }
    CHECK(diverge < 0, "edge B changed when only edge A's settings changed (frame %d)", diverge);
    CHECK(!same(r1[0], r2[0]), "edge A settings had no effect (test did not exercise A)");
    std::printf("ISOL  edge B unchanged while edge A cycled drive/speed/map/auto for %d frames: %s\n",
                FRAMES, diverge < 0 ? "yes" : "NO");
  }

  // 5. pal_map=1 has no jump at either palette end, including across the
  //    phase wrap; pal_map=0 is shown for comparison.
  {
    const double step = 1e-4;
    double max1 = 0.0, max0 = 0.0, at0 = 0.0;
    float prev1 = k1_ab_pal_map(-2.0f, 1), prev0 = k1_ab_pal_map(-2.0f, 0);
    for (double h = -2.0 + step; h <= 3.0; h += step) {
      const float v1 = k1_ab_pal_map(float(h), 1), v0 = k1_ab_pal_map(float(h), 0);
      if (std::fabs(v1 - prev1) > max1) max1 = std::fabs(v1 - prev1);
      if (std::fabs(v0 - prev0) > max0) { max0 = std::fabs(v0 - prev0); at0 = h; }
      CHECK(v1 >= 0.0f && v1 <= 1.0f, "pal_map=1 out of range at h=%f", h);
      prev1 = v1; prev0 = v0;
    }
    CHECK(max1 <= 4.0 * step, "pal_map=1 jumps by %.6f", max1);
    CHECK(k1_ab_pal_map(0.0f, 1) == 0.0f && k1_ab_pal_map(1.0f, 1) == 0.0f && k1_ab_pal_map(0.5f, 1) == 1.0f,
          "pal_map=1 end points wrong");
    std::printf("FOLD  largest step: pal_map=1 %.6f (sample step %.4f); pal_map=0 %.6f at h=%.4f\n",
                max1, step, max0, at0);
  }

  std::printf(g_fail ? "RESULT FAIL\n" : "RESULT PASS\n");
  return g_fail;
}
