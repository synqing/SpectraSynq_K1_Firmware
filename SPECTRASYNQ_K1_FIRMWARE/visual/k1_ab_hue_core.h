#pragma once
// k1_ab_hue_core.h — K1_AB_BENCH_V1 per-channel colour shift (bench only).
// ============================================================================
// Dependency-free core (stdint, math, FixedPoints) so the firmware and the
// host test compile the SAME arithmetic. Firmware glue lives in k1_ab_bench.h.
//
// Each LED channel owns one K1AbHueChannel. The shared novelty analysis is
// sampled once per audio frame (K1AbNoveltyRank), then every channel advances
// its own phase with its own drive rule. Nothing in one channel's struct is
// read by the other, so channel A's settings cannot reach channel B.
//
//   drive 0  today's rule: strip-floor + cube + cap, attack 0.25 / decay 0.99
//            (same SQ15x16 arithmetic as process_color_shift's legacy branch)
//   drive 1  K1_HUE_DRIVE_EQ_V1 ranked rule as written: 0.0003 * pct * wake
//   drive 2  ranked, moved onto hits: 0.0003 * 4.5 * pct^8 * wake
//            (E[pct] = 1/2 and E[pct^8] = 1/9 for uniform ranks, so the mean
//            advance equals drive 1's; discrete mid-ranks make it ~1% high)
//   speed_mult scales drives 1 and 2 only.
//
//   pal_map 0  today's wrap:      h -= floorf(h)
//   pal_map 1  there and back:    h = 1 - |2*frac(h) - 1|
//
// Destinations use a per-channel xorshift32 with ONE shared seed, so two
// channels on equal settings follow the same trajectory (boot = today's
// single shared phase on both edges) and one channel reaching a destination
// never moves the other channel's draws.
// ============================================================================
#include <stdint.h>
#include <math.h>
#include <FixedPointsCommon.h>

#define K1_AB_HUE_RNG_SEED 0x9E3779B9u

struct K1AbHueChannel {
  // Phase state — initial values equal the globals in system/globals.h.
  SQ15x16 position = 0.0;
  SQ15x16 shift_speed = 0.0;
  SQ15x16 push_direction = -1.0;
  SQ15x16 destination = 0.0;
  SQ15x16 mix = -0.35;
  SQ15x16 mix_target = 1.0;
  uint32_t rng = K1_AB_HUE_RNG_SEED;
  // Settings (serial, routed on secondaryMode). Not persisted.
  uint8_t drive = 0;        // 0 today, 1 ranked, 2 ranked-on-hits
  uint8_t pal_map = 0;      // 0 wrap, 1 there-and-back
  float speed_mult = 1.0f;  // drives 1 and 2 only
};

// Shared rank of the novelty stream (one per device, not per channel).
struct K1AbNoveltyRank {
  float ring[256] = { 0.0f };
  uint16_t idx = 0;
  uint16_t fill = 0;
  float wake = 1.0f;
  float pct = 0.5f;
};

// Verbatim law of the K1_HUE_DRIVE_EQ_V1 block in process_color_shift():
// mid-rank percentile over the last 256 frames plus the temporal-structure
// wake ramp. Writes r.pct and r.wake.
inline void k1_ab_rank_update(K1AbNoveltyRank& r, float nv, bool silence) {
  if (!isfinite(nv) || nv < 0.0f) nv = 0.0f;
  r.ring[r.idx] = nv;
  r.idx = (r.idx + 1) & 255U;
  if (r.fill < 256U) r.fill++;
  uint16_t below = 0, equal = 0;
  for (uint16_t ni = 0; ni < r.fill; ni++) {
    if (r.ring[ni] < nv) below++;
    else if (r.ring[ni] == nv) equal++;
  }
  r.pct = (r.fill > 1U)
      ? (float(below) + 0.5f * float(equal - 1U)) / float(r.fill - 1U)
      : 0.5f;
  float ring_max = 0.0f, ring_sum = 0.0f;
  for (uint16_t wi = 0; wi < r.fill; wi++) {
    if (r.ring[wi] > ring_max) ring_max = r.ring[wi];
    ring_sum += r.ring[wi];
  }
  const float ring_mean = (r.fill > 0U) ? ring_sum / float(r.fill) : 0.0f;
  const bool structured = (ring_max > 1e-4f) && (ring_max > ring_mean * 2.5f);
  const float wake_target = (!silence && structured) ? 1.0f : 0.0f;
  r.wake += (wake_target - r.wake) * 0.02f;
}

// Today's legacy novelty shaping (process_color_shift #else branch), up to the
// attack/decay comparison, which needs the channel's own speed.
inline SQ15x16 k1_ab_legacy_target(SQ15x16 novelty_now) {
  novelty_now -= SQ15x16(0.10);
  if (novelty_now < 0.0) {
    novelty_now = 0.0;
  }
  novelty_now *= SQ15x16(1.111111);
  novelty_now = novelty_now * novelty_now * novelty_now;
  if (novelty_now > 0.05) {
    novelty_now = 0.05;
  }
  return novelty_now;
}

// Ranked advance for drives 1 and 2 (before the channel's speed multiplier).
inline float k1_ab_ranked_advance(uint8_t drive, float pct, float wake) {
  if (drive == 2) {
    const float p2 = pct * pct;
    const float p4 = p2 * p2;
    return 0.0003f * 4.5f * (p4 * p4) * wake;
  }
  return 0.0003f * pct * wake;
}

// Same law as fabs_fixed() in system/utilities.h (kept local: no firmware deps).
inline SQ15x16 k1_ab_fabs(SQ15x16 input) {
  if (input < SQ15x16(0.0)) {
    input *= SQ15x16(-1.0);
  }
  return input;
}

inline float k1_ab_rng_float(uint32_t& s) {
  s ^= s << 13;
  s ^= s >> 17;
  s ^= s << 5;
  return s / (float)UINT32_MAX;
}

// One audio-frame step for one channel. legacy_target = k1_ab_legacy_target()
// of this frame's novelty; rank = this frame's shared rank.
inline void k1_ab_hue_step(K1AbHueChannel& c, SQ15x16 legacy_target, const K1AbNoveltyRank& rank) {
  if (c.drive == 0) {
    if (legacy_target > c.shift_speed) {
      c.shift_speed = legacy_target * SQ15x16(0.25);
    } else {
      c.shift_speed *= SQ15x16(0.99);
    }
  } else {
    c.shift_speed = SQ15x16(k1_ab_ranked_advance(c.drive, rank.pct, rank.wake) * c.speed_mult);
  }

  c.position += (c.shift_speed * c.push_direction);
  while (c.position < 0.0) {
    c.position += 1.0;
  }
  while (c.position >= 1.0) {
    c.position -= 1.0;
  }

  if (k1_ab_fabs(c.position - c.destination) <= 0.01) {
    c.push_direction *= -1.0;
    c.mix_target *= -1.0;
    c.destination = k1_ab_rng_float(c.rng);
  }

  SQ15x16 mix_distance = k1_ab_fabs(c.mix - c.mix_target);
  if (c.mix < c.mix_target) {
    c.mix += mix_distance * 0.01;
  } else if (c.mix > c.mix_target) {
    c.mix -= mix_distance * 0.01;
  }
}

// Auto colour shift off for this channel: today's else-branch.
inline void k1_ab_hue_rest(K1AbHueChannel& c) {
  c.position = 0;
  c.mix = -0.35;
}

// Palette coordinate mapping (palette_manual_colour), h already phase-added.
inline float k1_ab_pal_map(float h, uint8_t map) {
  const float f = h - floorf(h);
  if (map == 1) {
    return 1.0f - fabsf(2.0f * f - 1.0f);
  }
  return f;
}
