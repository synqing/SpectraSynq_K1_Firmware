#pragma once
// K1-FE-S31-Gx (REV G02) physical controls: the state the render task reads.
// Bench image k1_fe_s31_ws2812 only (K1_FE_S31_WS2812_V1). Proposal of 4 Dec 2026, Captain's
// order confirmed the same day: MODE -> PALETTE -> BRIGHTNESS per edge.
//
// The main loop (k1_fe_controls_engine.h) owns the pick and publishes it here as ONE aligned
// 32-bit word; the render task only loads it (no lock, no clock, no heap, no print). The overlay
// draws the pick indicator into the FINAL 8-bit output bytes before the render-trace tap, so the
// dual rtrace capture proves what was drawn.
//
// Indicators. Source: Captain, 5 Dec 2026 ~03:54 (+08), answering "Build the proposed
// indicators?" with "Build proposed (Recommended)", on the picture
// docs/forensics/runtime-evidence/20261204-fe-g02-ws2812/controls-build/pictures/indicators.png. Designed by the agent; they replace the 2-3 LED
// amber end ticks the Captain called "SO POORLY FUCKING DESIGN" (they vanish over warm palettes).
//   edge MODE        show dimmed to ~45%, a cyan block at the mode's place in the enabled-mode list
//                    (left end = first mode), black LED either side
//   edge PALETTE     the whole edge shows the palette itself, still
//   edge BRIGHTNESS  show dimmed to ~12%, gold bar from the centre: lit steps = level, brighter
//                    the higher the step; unlit steps faint
//   colour modes     both edges dimmed to ~45%, violet boxes in the centre (7 edge colours,
//                    4 auto colour, 3 auto-pilot), the current one bright
//   SENSITIVITY      both edges dimmed to ~12%, teal bar from the centre, 11 steps
//
// Power (5 Dec 2026, Captain: "why ... does the overlay cause the entire top and bottom rendered
// output to wobble?"). Both strips share one FastLED power cap (800 mA build cap), and FastLED
// enforces it by scaling EVERY LED of both strips by cap / total each frame. The indicators as
// first drawn modelled 1.5-2.5 A, so while one was up both edges were cut to 26-50 % and the cut
// followed the music frame to frame (G02 run9 render trace). Now the overlay keeps the frame under
// the cap itself: the indicator gets a fixed share of the cap's colour budget (constant, so it
// never pulses) and the rest of the frame is scaled into what is left, so FastLED never scales.
//
// Word layout:
//   bits 0-2    target  0 none, 1 top edge, 2 bottom edge, 3 colour modes (both edges), 4 sensitivity
//   bits 3-4    setting 0/1/2 (edges: mode / palette / brightness; colour modes: edge colours /
//               auto colour / auto-pilot)
//   bits 8-15   value: mode position, palette index, brightness step, option, sensitivity step
//   bit  16     "nothing to step" cue (no shows saved): both edges' end ticks
//   bits 17-23  count: enabled modes, options or steps (for a palette: unused)
#include <stdint.h>
#include <string.h>
#include <atomic>
#include <FastLED.h>
#include "Palettes.h"

#ifndef K1_FE_CTRL_TOP_IS_PRIMARY
#define K1_FE_CTRL_TOP_IS_PRIMARY 1  // primary = north pad A (GPIO22); swap per enclosure
#endif
#ifndef K1FC_IND_SHARE_PCT
#define K1FC_IND_SHARE_PCT 50  // indicator's share of the cap's colour budget (cap minus idle draw)
#endif

enum K1FeCtrlTarget : uint8_t { K1FC_NONE = 0, K1FC_TOP = 1, K1FC_BOTTOM = 2, K1FC_BOTH = 3, K1FC_SENS = 4 };
enum K1FeCtrlSetting : uint8_t { K1FC_MODE = 0, K1FC_PALETTE = 1, K1FC_BRIGHT = 2 };

alignas(4) inline std::atomic<uint32_t> k1_fe_ctrl_word{0};

inline uint32_t k1_fe_ctrl_pack(uint8_t target, uint8_t setting, uint8_t value, uint8_t count, bool cue) {
  return (uint32_t)(target & 7u) | ((uint32_t)(setting & 3u) << 3) | ((uint32_t)value << 8) |
         (cue ? (1u << 16) : 0u) | ((uint32_t)(count & 0x7Fu) << 17);
}

// Cue colour (no shows saved): amber, never white.
static constexpr uint8_t K1FC_MARK_R = 110, K1FC_MARK_G = 44, K1FC_MARK_B = 0;
static constexpr uint16_t K1FC_MAX_PX = 320;

// Indicator pixels for one edge, drawn here first and merged into the frame after the power fit.
struct K1FcInd {
  CRGB px[K1FC_MAX_PX];
  uint8_t on[K1FC_MAX_PX];
};

inline void k1_fe_ctrl_px(K1FcInd& d, uint16_t n, int i, uint8_t r, uint8_t g, uint8_t b) {
  if (i < 0 || i >= (int)n || i >= (int)K1FC_MAX_PX) return;
  d.px[i] = CRGB(r, g, b);
  d.on[i] = 1;
}
inline void k1_fe_ctrl_dim(CRGB* e, uint16_t n, uint8_t scale) {
  if (e == nullptr) return;
  for (uint16_t i = 0; i < n; i++) e[i].nscale8(scale);
}
inline uint8_t k1_fe_ctrl_sc(uint8_t v, uint32_t s256) { return (uint8_t)(((uint32_t)v * s256) >> 8); }
// FastLED's power model (power_mgt.cpp: 16 / 11 / 15 mA per channel at full, 5 V), in mW x 256.
inline uint32_t k1_fe_ctrl_mw256(const CRGB& p) { return (uint32_t)p.r * 80u + (uint32_t)p.g * 55u + (uint32_t)p.b * 75u; }

// MODE: cyan block at position value of count along the edge.
inline void k1_fe_ctrl_draw_mode(CRGB* e, K1FcInd& d, uint16_t n, uint8_t value, uint8_t count) {
  if (count == 0) return;
  k1_fe_ctrl_dim(e, n, 115);
  const int a = (int)((uint32_t)value * n / count);
  const int b = (int)(((uint32_t)value + 1u) * n / count) + 1;
  k1_fe_ctrl_px(d, n, a - 1, 0, 0, 0);
  k1_fe_ctrl_px(d, n, b, 0, 0, 0);
  for (int i = a; i < b; i++) k1_fe_ctrl_px(d, n, i, 0, 150, 190);
}

// PALETTE: the real gradient table (visual/Palettes.cpp), interpolated per LED, at 75%.
inline void k1_fe_ctrl_draw_palette(K1FcInd& d, uint16_t n, uint8_t index) {
  if (n < 2 || index >= gGradientPaletteCount) return;
  const uint8_t* p = (const uint8_t*)gGradientPalettes[index];
  for (uint16_t i = 0; i < n; i++) {
    const uint32_t x = (uint32_t)i * 255u * 256u / (n - 1u);  // position 0..255, 8 fraction bits
    const uint8_t* a = p;
    const uint8_t* b = p;
    for (int k = 0; k < 64; k++) {  // stops: (pos, r, g, b), last pos = 255
      if (a[0] == 255) { b = a; break; }
      b = a + 4;
      if ((uint32_t)b[0] * 256u >= x) break;
      a = b;
    }
    const uint32_t span = ((uint32_t)b[0] - a[0]) * 256u;
    const uint32_t t = span ? ((x - (uint32_t)a[0] * 256u) * 256u / span) : 0u;  // 0..256
    uint8_t c[3];
    for (int k = 0; k < 3; k++) c[k] = (uint8_t)((a[1 + k] * (256u - t) + b[1 + k] * t) >> 8);
    k1_fe_ctrl_px(d, n, i, k1_fe_ctrl_sc(c[0], 192), k1_fe_ctrl_sc(c[1], 192), k1_fe_ctrl_sc(c[2], 192));
  }
}

// Level bar from the centre outward: steps with a 2-LED gap, steps 0..value lit.
inline void k1_fe_ctrl_draw_bar(CRGB* e, K1FcInd& d, uint16_t n, uint8_t value, uint8_t steps, uint8_t r, uint8_t g,
                                uint8_t b, bool glow_by_level) {
  if (steps == 0 || n < 16) return;
  k1_fe_ctrl_dim(e, n, 31);
  const int half = n / 2;
  for (int s = 0; s < steps; s++) {
    const int a = (int)((uint32_t)s * (half - 4) / steps) + 1;
    const int z = (int)((uint32_t)(s + 1) * (half - 4) / steps) - 1;
    uint32_t f = 26;  // unlit step ~10%
    if (s <= value) f = glow_by_level ? (90u + 166u * (value + 1u) / steps) : 256u;
    for (int q = a; q < z; q++) {
      k1_fe_ctrl_px(d, n, half + q, k1_fe_ctrl_sc(r, f), k1_fe_ctrl_sc(g, f), k1_fe_ctrl_sc(b, f));
      k1_fe_ctrl_px(d, n, half - 1 - q, k1_fe_ctrl_sc(r, f), k1_fe_ctrl_sc(g, f), k1_fe_ctrl_sc(b, f));
    }
  }
}

// Options: count violet boxes (12 LEDs, 5-LED gaps) in the centre, the current one bright.
inline void k1_fe_ctrl_draw_options(CRGB* e, K1FcInd& d, uint16_t n, uint8_t value, uint8_t count) {
  if (count == 0) return;
  k1_fe_ctrl_dim(e, n, 115);
  const int segw = 12, gap = 5;
  const int x0 = ((int)n - (count * segw + (count - 1) * gap)) / 2;
  for (int k = 0; k < count; k++) {
    const int a = x0 + k * (segw + gap);
    const uint32_t f = (k == value) ? 256 : 46;
    k1_fe_ctrl_px(d, n, a - 1, 0, 0, 0);
    k1_fe_ctrl_px(d, n, a + segw, 0, 0, 0);
    for (int i = a; i < a + segw; i++) k1_fe_ctrl_px(d, n, i, k1_fe_ctrl_sc(150, f), 0, k1_fe_ctrl_sc(230, f));
  }
}

// Render task, after the final bytes are written and before the trace tap / FastLED.show().
// cap_mw: the power cap FastLED was given (5 V x cap mA), counted over both strips.
inline void k1_fe_controls_overlay(CRGB* primary, uint16_t n_primary, CRGB* secondary, uint16_t n_secondary,
                                   uint32_t cap_mw) {
  const uint32_t w = k1_fe_ctrl_word.load(std::memory_order_acquire);
  if (w == 0) return;
  const uint8_t target = w & 7u, setting = (w >> 3) & 3u, value = (w >> 8) & 0xFFu, count = (w >> 17) & 0x7Fu;
  CRGB* e[2] = {K1_FE_CTRL_TOP_IS_PRIMARY ? primary : secondary, K1_FE_CTRL_TOP_IS_PRIMARY ? secondary : primary};
  uint16_t n[2] = {K1_FE_CTRL_TOP_IS_PRIMARY ? n_primary : n_secondary, K1_FE_CTRL_TOP_IS_PRIMARY ? n_secondary : n_primary};
  for (int k = 0; k < 2; k++) {
    if (n[k] > K1FC_MAX_PX) n[k] = K1FC_MAX_PX;
  }
  static K1FcInd ind[2];  // render task only
  for (int k = 0; k < 2; k++) memset(ind[k].on, 0, sizeof(ind[k].on));

  if (w & (1u << 16)) {  // nothing to step: a single tick at each end of both edges
    for (int k = 0; k < 2; k++) {
      k1_fe_ctrl_px(ind[k], n[k], 0, K1FC_MARK_R, K1FC_MARK_G, K1FC_MARK_B);
      k1_fe_ctrl_px(ind[k], n[k], n[k] - 1, K1FC_MARK_R, K1FC_MARK_G, K1FC_MARK_B);
    }
  } else if (target == K1FC_SENS) {
    for (int k = 0; k < 2; k++) k1_fe_ctrl_draw_bar(e[k], ind[k], n[k], value, count, 0, 190, 120, false);
  } else if (target == K1FC_BOTH) {
    for (int k = 0; k < 2; k++) k1_fe_ctrl_draw_options(e[k], ind[k], n[k], value, count);
  } else if (target == K1FC_TOP || target == K1FC_BOTTOM) {
    const int k = (target == K1FC_TOP) ? 0 : 1;
    if (setting == K1FC_MODE) k1_fe_ctrl_draw_mode(e[k], ind[k], n[k], value, count);
    else if (setting == K1FC_PALETTE) k1_fe_ctrl_draw_palette(ind[k], n[k], value);
    else k1_fe_ctrl_draw_bar(e[k], ind[k], n[k], value, count, 230, 140, 0, true);
  } else {
    return;
  }

  // Power fit (see header). Model in mW x 256; FastLED adds 5 mW idle per LED of both strips.
  uint64_t ind256 = 0, rest256 = 0;
  for (int k = 0; k < 2; k++) {
    if (e[k] == nullptr) { memset(ind[k].on, 0, sizeof(ind[k].on)); continue; }
    for (uint16_t i = 0; i < n[k]; i++) {
      if (ind[k].on[i]) ind256 += k1_fe_ctrl_mw256(ind[k].px[i]);
      else rest256 += k1_fe_ctrl_mw256(e[k][i]);
    }
  }
  const uint64_t idle256 = (uint64_t)5u * ((uint64_t)n_primary + n_secondary) * 256u;
  const uint64_t cap256 = (uint64_t)cap_mw * 256u;
  const uint64_t colour256 = cap256 > idle256 ? cap256 - idle256 : 0u;
  const uint64_t budget256 = colour256 * K1FC_IND_SHARE_PCT / 100u;
  // Indicator: constant bytes, so a constant scale, so it never pulses with the music.
  if (ind256 > budget256) {
    const uint32_t s = (uint32_t)(budget256 * 256u / ind256);  // 0..255
    ind256 = 0;
    for (int k = 0; k < 2; k++) {
      for (uint16_t i = 0; i < n[k]; i++) {
        if (!ind[k].on[i]) continue;
        CRGB& p = ind[k].px[i];
        p = CRGB(k1_fe_ctrl_sc(p.r, s), k1_fe_ctrl_sc(p.g, s), k1_fe_ctrl_sc(p.b, s));
        ind256 += k1_fe_ctrl_mw256(p);
      }
    }
  }
  // The rest of the frame (show) into what is left, so the total stays at or under the cap.
  const uint64_t avail256 = colour256 > ind256 ? colour256 - ind256 : 0u;
  const uint32_t s_rest = rest256 > avail256 ? (uint32_t)(avail256 * 256u / rest256) : 256u;
  for (int k = 0; k < 2; k++) {
    if (e[k] == nullptr) continue;
    for (uint16_t i = 0; i < n[k]; i++) {
      if (ind[k].on[i]) {
        e[k][i] = ind[k].px[i];
      } else if (s_rest < 256u) {
        CRGB& p = e[k][i];
        p = CRGB(k1_fe_ctrl_sc(p.r, s_rest), k1_fe_ctrl_sc(p.g, s_rest), k1_fe_ctrl_sc(p.b, s_rest));
      }
    }
  }
}
