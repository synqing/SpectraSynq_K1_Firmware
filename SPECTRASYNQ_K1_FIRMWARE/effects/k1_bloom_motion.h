#pragma once
#include <FastLED.h>

// SB-MainRPL/lightshow_modes.h and led_utilities.h, modified Bloom path.
// Raw 128-pixel donor history belongs to each edge (and each queue transition).
struct K1BloomMotion {
  CRGB history[128];
  CRGB previous_input;
  uint32_t last_us;
  uint16_t phase_us;
  bool active;
  bool response;
};

inline CRGB bloom_lerp(const CRGB& a, const CRGB& b, uint8_t fraction) {
  return CRGB(lerp8by8(a.r, b.r, fraction), lerp8by8(a.g, b.g, fraction),
              lerp8by8(a.b, b.b, fraction));
}

inline void bloom_advance(K1BloomMotion& state, uint32_t now, CRGB input) {
  constexpr uint32_t period = 6000;
  const uint32_t elapsed = now - state.last_us;
  if (!state.active || elapsed > 4 * period) {
    memset(state.history, 0, sizeof(state.history));
    state.history[0] = input;
    state.phase_us = 0;
  } else if (elapsed) {
    for (uint32_t due = period - state.phase_us; due <= elapsed; due += period) {
      memmove(state.history + 1, state.history, 127 * sizeof(CRGB));
      state.history[0] = due == elapsed ? input
          : bloom_lerp(state.previous_input, input, uint8_t(due * 256 / elapsed));
    }
    state.phase_us = (state.phase_us + elapsed) % period;
  }
  state.active = true;
  state.previous_input = input;
  state.last_us = now;
}

// Keep the donor canvas through warp, fade and additive Prism. Resample each
// visible half for the 160-pixel FE edge so pixels 79/80 share the exact origin.
inline void bloom_canvas(const K1BloomMotion& state, float prism_count, CRGB image[128]) {
  static uint16_t warp[128];
  if (!warp[127]) {
    for (unsigned i = 0; i < 128; ++i)
      warp[i] = uint16_t(sqrtf(i / 127.0f) * 127.0f * 256.0f);
  }
  for (unsigned i = 0; i < 128; ++i) {
    const unsigned left = warp[i] >> 8;
    CRGB pixel = left == 127 ? state.history[127]
        : bloom_lerp(state.history[left], state.history[left+1], uint8_t(warp[i]));
    if (i < 64) {
      pixel.r = unsigned(pixel.r) * (63-i) / 64;
      pixel.g = unsigned(pixel.g) * (63-i) / 64;
      pixel.b = unsigned(pixel.b) * (63-i) / 64;
    }
    image[i] = pixel;
  }
  // FE fractional Prism settings scale the final pass, matching its knob.
  for (float remaining = prism_count; remaining > 0; remaining -= 1.0f) {
    CRGB overlay[64];
    const uint8_t opacity = uint8_t(64 * fminf(remaining, 1.0f));
    for (unsigned i = 0; i < 64; ++i) {
      overlay[i] = image[2*i];
      overlay[i].nscale8(opacity);
    }
    for (unsigned i = 0; i < 64; ++i) {
      image[63-i] += overlay[i];
      image[64+i] += overlay[i];
    }
  }
}
