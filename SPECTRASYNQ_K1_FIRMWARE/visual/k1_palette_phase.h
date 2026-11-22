#pragma once

#include <stdint.h>
#include <atomic>

// Written at boot and by the outgoing render pass. Both edges reach the
// audio owner together. Temporary crossfade settings never enter this mailbox.
alignas(4) inline std::atomic<uint32_t> k1_fe_shift_switches{0};
static_assert(sizeof(k1_fe_shift_switches) == 4, "FE shift mailbox must stay one word");

inline void k1_fe_publish_shift_switches(bool primary, bool secondary) {
  k1_fe_shift_switches.store(unsigned(primary) | (unsigned(secondary) << 1),
                             std::memory_order_release);
}

// FE audio owner. The rank follows the bench controller's mid-rank rule;
// ties at the current novelty count half, excluding the current hop.
struct K1PaletteDrive {
  float history[256] = {};
  unsigned next = 0;
  unsigned count = 0;
  float wake = 0.0f;

  float advance(float novelty, bool silent) {
    history[next] = novelty;
    next = (next + 1) % 256;
    if (count < 256) ++count;
    unsigned below = 0;
    unsigned equal = 0;
    float sum = 0.0f;
    float peak = 0.0f;
    for (unsigned i = 0; i < count; ++i) {
      const float sample = history[i];
      below += sample < novelty;
      equal += sample == novelty;
      sum += sample;
      if (sample > peak) peak = sample;
    }
    const float percentile = count == 1 ? 0.5f
        : (float(below) + 0.5f * float(equal - 1)) / float(count - 1);
    const bool structured = peak > 1e-4f && peak > 2.5f * (sum / float(count));
    wake += ((structured && !silent ? 1.0f : 0.0f) - wake) * 0.02f;
    // Same gain as bench drive 1, applied once per 96-sample FE audio hop.
    return 0.0003f * percentile * wake;
  }
};

struct K1PaletteEdgePhase {
  float travel = 0.0f;        // Two palette lengths preserve reflected endpoint parity.
  float mix = -0.35f;
  float remaining = 0.5f;    // Distance along the path until the next turn.
  int direction = 1;
  uint32_t rng = 0x9e3779b9u;

  void step(bool enabled, float distance) {
    if (!enabled) {
      *this = K1PaletteEdgePhase{};
      return;
    }
    if (distance <= 0.0f) return;
    if (distance >= remaining) {
      travel += direction * remaining;
      distance -= remaining;
      direction = -direction;
      rng ^= rng << 13;
      rng ^= rng >> 17;
      rng ^= rng << 5;
      // Avoid a second turn in the same hop and retain independent trajectories.
      remaining = 0.01f + 0.99f * (float(rng) / float(UINT32_MAX));
    }
    remaining -= distance;
    travel += direction * distance;
    if (travel < 0.0f) travel += 2.0f;
    if (travel >= 2.0f) travel -= 2.0f;
    mix += (float(direction) - mix) * 0.01f;
  }
};
