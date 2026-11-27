// K1 Bloom Hybrid motion (bench A/B mode). See k1_bloom_hybrid.h. Named light_mode_* so the
// build source filter (effects/light_mode_*.cpp) picks it up; empty without K1_BLOOM_HYBRID_V1.
#ifdef K1_BLOOM_HYBRID_V1
#include <math.h>
#include <string.h>
#include <stdlib.h>
#include <FastLED.h>
#include "k1_bloom_motion.h"
#include "k1_bloom_hybrid.h"

static constexpr uint8_t K1_BLOOM_FIX_C2 = 1;      // zero the mirror-discarded half after the fade
static constexpr uint8_t K1_BLOOM_FIX_C1 = 2;      // 3000 us per pixel instead of 6000 us
static constexpr uint8_t K1_BLOOM_FIX_WARP = 4;    // warp pow 0.75 instead of sqrt
static constexpr uint8_t K1_BLOOM_FIX_DEFAULT = K1_BLOOM_FIX_C1 | K1_BLOOM_FIX_C2;
static constexpr uint32_t K1_BLOOM_PERIOD_US = 6000;         // Bloom (k1_bloom_motion.h)
static constexpr uint32_t K1_BLOOM_HYBRID_PERIOD_US = 3000;  // C1
static constexpr float K1_BLOOM_HYBRID_PRISM_MAX = 10.0f;    // the Prism knob's range

static volatile uint8_t s_fix = K1_BLOOM_FIX_DEFAULT;
// The Hybrid's own warp table. Bloom keeps the one inside bloom_canvas().
static uint16_t s_warp[128];
static uint8_t s_warp_built_for = 0xFF;   // warp bit the table was built with; 0xFF = not built

// Default 0 (off). 27 Nov 2026 08:25, bench unit, 30 s cells at volume 44, reference 36: with 2 the share of the light
// in the biggest palette band fell on some cells (upper edge dense 59 -> 33 %, lower drum loop 57 -> 24 %) and ROSE on
// others (upper techno 56 -> 70 %), so the step is not proven on this firmware's note data. The Main RPL result
// (33 -> 24 %, 29 -> 22 %, 36 -> 28 %) does not carry over as is. Evidence: _scratch/20261127-s31-bloom-colour/run/.
static volatile uint8_t s_colour = 0;   // :bloom_colour, see k1_bloom_hybrid.h
uint8_t k1_bloom_colour() { return s_colour; }
uint8_t k1_bloom_hybrid_fix() { return s_fix; }
void k1_bloom_hybrid_set_fix(uint8_t fix) { s_fix = fix & 7U; }

static const uint16_t* hybrid_warp(uint8_t fix) {
  const uint8_t want = fix & K1_BLOOM_FIX_WARP;
  if (s_warp_built_for != want) {
    for (unsigned i = 0; i < 128; ++i) {
      const float progress = i / 127.0f;
      const float warped = want ? powf(progress, 0.75f) : sqrtf(progress);
      s_warp[i] = uint16_t(warped * 127.0f * 256.0f);
    }
    s_warp_built_for = want;
  }
  return s_warp;
}

void k1_bloom_hybrid_advance(K1BloomMotion& state, uint32_t now, CRGB input) {
  const uint32_t period = (s_fix & K1_BLOOM_FIX_C1) ? K1_BLOOM_HYBRID_PERIOD_US : K1_BLOOM_PERIOD_US;
  const uint32_t elapsed = now - state.last_us;
  // Same restart rule as Bloom: a gap longer than 24 ms starts a fresh history.
  if (!state.active || elapsed > 4 * K1_BLOOM_PERIOD_US) {
    memset((void*)state.history, 0, sizeof(state.history));
    state.history[0] = input;
    state.phase_us = 0;
  } else if (elapsed) {
    // phase_us may hold a value from the other period after a switch change; fold it first.
    const uint32_t phase = state.phase_us % period;
    for (uint32_t due = period - phase; due <= elapsed; due += period) {
      memmove(state.history + 1, state.history, 127 * sizeof(CRGB));
      state.history[0] = due == elapsed ? input
          : bloom_lerp(state.previous_input, input, uint8_t(due * 256 / elapsed));
    }
    state.phase_us = uint16_t((phase + elapsed) % period);
  }
  state.active = true;
  state.previous_input = input;
  state.last_us = now;
}

void k1_bloom_hybrid_canvas(const K1BloomMotion& state, float prism_count, CRGB image[128]) {
  const uint8_t fix = s_fix;
  const uint16_t* warp = hybrid_warp(fix);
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
  // C2: the mirror shows image[0..63] only. Without this, Prism reads image[2*i] for
  // i >= 32, which is the unfaded image[64..126], and adds it back at the centre.
  if (fix & K1_BLOOM_FIX_C2) memset((void*)(image + 64), 0, 64 * sizeof(CRGB));
  // FE fractional Prism settings scale the final pass, matching its knob.
  float remaining = prism_count;
  if (!(remaining > 0.0f)) remaining = 0.0f;                      // also rejects NaN
  if (remaining > K1_BLOOM_HYBRID_PRISM_MAX) remaining = K1_BLOOM_HYBRID_PRISM_MAX;
  for (; remaining > 0; remaining -= 1.0f) {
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

#ifndef K1_BLOOM_HYBRID_HOST_TEST
#include <Arduino.h>
#include "../system/globals.h"

bool k1_bloom_hybrid_dispatch(const char* command_type, char* command_data) {
  if (strcmp(command_type, "bloom_colour") == 0) {
    if (command_data && command_data[0]) {
      if ((command_data[0] != '0' && command_data[0] != '2') || command_data[1]) {
        USBSerial.printf("[BLOOMCOL] FAIL: value must be 0 or 2 (now %u)\n", (unsigned)s_colour);
        return true;
      }
      s_colour = (uint8_t)(command_data[0] - '0');
    }
    USBSerial.printf("[BLOOMCOL] bloom_colour=%u (RAM only; 2=note novelty, 0=off; restart returns to the build default)\n", (unsigned)s_colour);
    return true;
  }
  if (strcmp(command_type, "bloom_fix") != 0) return false;
  if (command_data && command_data[0]) {
    const long v = atol(command_data);
    if (v < 0 || v > 7) {
      USBSerial.printf("[BLOOMFIX] FAIL: value must be 0..7 (now %u)\n", (unsigned)s_fix);
      return true;
    }
    k1_bloom_hybrid_set_fix((uint8_t)v);
  }
  USBSerial.printf("[BLOOMFIX] bloom_fix=%u (RAM only; Bloom Hybrid mode %u only; 1=C2 no returning V, "
                   "2=C1 3 ms per pixel, 4=warp pow 0.75; restart returns to %u)\n",
                   (unsigned)s_fix, (unsigned)LIGHT_MODE_BLOOM_HYBRID, (unsigned)K1_BLOOM_FIX_DEFAULT);
  return true;
}
#endif  // K1_BLOOM_HYBRID_HOST_TEST
#endif  // K1_BLOOM_HYBRID_V1
