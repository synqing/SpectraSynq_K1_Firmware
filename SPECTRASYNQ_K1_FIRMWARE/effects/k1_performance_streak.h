#pragma once
#include <stdint.h>
#include <atomic>

// Shared between edges. Zero bypasses the overlay. Setters never touch render state.
// Performance v1 field 3 (Streak Length 0-12), set by the Tab5 receiver and paired presets; the
// Bloom pitch-pulse render reads it for its streak overlay (effects/k1_bloom_streak_overlay.h).
// The state lives here (C++17 inline), not in light_mode_bloom.cpp, so the receiver and the
// preset code build and link without the Bloom file's draw hook (c10 close-out, 6 Dec 2026).
constexpr bool k1_streak_available() {
#ifdef K1_FE_BLOOM_PITCH_PULSE
  return true;
#else
  return false;
#endif
}
inline std::atomic<unsigned> g_k1_performance_streak_length{0};
inline uint8_t k1_streak_length() {
  return uint8_t(g_k1_performance_streak_length.load(std::memory_order_relaxed));
}
inline bool k1_set_streak_length(unsigned steps) {
  if (!k1_streak_available() || steps > 12) return false;
  g_k1_performance_streak_length.store(steps, std::memory_order_relaxed);
  return true;
}
