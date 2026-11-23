// SB 3.2.0 Bloom (slow) — bench-only port.
//
// Source: github.com/connornishijima/SensoryBridge, tag 3.2.0 (MIT, Connor Nishijima):
// lightshow_modes.h (calc_chromagram_color, light_mode_bloom(false)), led_utilities.h
// helpers, and the led_thread post chain in SENSORY_BRIDGE_FIRMWARE.ino.
//
// Kept from 3.2.0: whole-pixel shift by one pixel on an 8-bit CRGB canvas, one step every
// second light frame (odd frames replay the saved image), square-iter note law, logarithmic
// distort, top-half fade, prism before mirror at 64/255 additive opacity, Bloom not scaled
// before mirroring. The warm (incandescent) filter at 0.80 and the bulb cover are applied
// per channel by the output stage, not here.
//
// Differs from 3.2.0: the note input is rebuilt from the K1 spectrogram_smooth to the scale
// 3.2.0's Bloom law expects (strongest octave, peak-relative, fourth root - see
// sb320_note_chromagram; SB's own analysis is not ported); the canvas is
// NATIVE_RESOLUTION (160) wide, so SB's 64/63 become N/2 and N/2-1; the colour-shift phase is the K1 hue_position; CHROMA, SATURATION, SQUARE_ITER,
// MIRROR_ENABLED and prism count are read per channel; history is kept per channel.

#ifdef K1_SB320_BLOOM_V1

#include "lightshow_modes.h"

static constexpr uint16_t SB320_N = NATIVE_RESOLUTION;
static constexpr uint16_t SB320_HALF = NATIVE_RESOLUTION >> 1;  // SB: 64
static constexpr uint8_t SB320_PRISM_OPACITY = 64;               // SB: apply_prism_effect(.., 64)

// Per-channel history (0 = primary, 1 = secondary). SB: leds_last, leds_aux, static iter.
static CRGB s_sb320_last[2][SB320_N];
static CRGB s_sb320_aux[2][SB320_N];
static uint32_t s_sb320_iter[2] = {0, 0};

// Shared scratch (single render thread, channels render one after the other).
static CRGB s_sb320_leds[SB320_N];  // SB: leds
static CRGB s_sb320_fx[SB320_N];    // SB: leds_fx
static CRGB s_sb320_temp[SB320_N];  // SB: leds_temp

static inline float sb320_clamp01(float v) {
  if (v < 0.0f) return 0.0f;
  if (v > 1.0f) return 1.0f;
  return v;
}

// SB lerp_led_NEW, N = 160.
static CRGB sb320_lerp_led_NEW(float index, const CRGB* led_array) {
  const uint16_t NUM_LEDS_NATIVE = SB320_N - 1;  // count from zero
  uint32_t index_fp = (uint32_t)(index * (float)NUM_LEDS_NATIVE * 256.0f);

  if (index_fp > ((uint32_t)NUM_LEDS_NATIVE << 8)) {
    return CRGB::Black;
  }

  uint16_t index_i = index_fp >> 8;
  uint8_t index_f_frac = index_fp & 0xFF;
  // SB reads led_array[index_i + 1] even at the last pixel (one past the end). The fraction is
  // 0 there, so lerp8by8 returns the first operand; clamping the index gives the same result.
  uint16_t index_j = (index_i < NUM_LEDS_NATIVE) ? (uint16_t)(index_i + 1) : index_i;

  CRGB out_col;
  out_col.r = lerp8by8(led_array[index_i].r, led_array[index_j].r, index_f_frac);
  out_col.g = lerp8by8(led_array[index_i].g, led_array[index_j].g, index_f_frac);
  out_col.b = lerp8by8(led_array[index_i].b, led_array[index_j].b, index_f_frac);

  return out_col;
}

// SB distort_logarithmic: leds_fx[i] = lerp(sqrt(prog), leds); then load_leds_from_fx().
static void sb320_distort_logarithmic() {
  for (uint16_t i = 0; i < SB320_N; i++) {
    float prog = i / float(SB320_N - 1);
    float prog_distorted = sqrtf(prog);
    s_sb320_fx[i] = sb320_lerp_led_NEW(prog_distorted, s_sb320_leds);
  }
  memcpy(s_sb320_leds, s_sb320_fx, sizeof(CRGB) * SB320_N);
}

// SB fade_top_half: shift of -64 becomes -N/2.
static void sb320_fade_top_half(bool shifted) {
  int16_t shift = 0;
  if (shifted == true) {
    shift -= SB320_HALF;
  }
  for (uint16_t i = 0; i < SB320_HALF; i++) {
    float fade = i / float(SB320_HALF);
    CRGB& px = s_sb320_leds[(SB320_N - 1 - i) + shift];
    px.r *= fade;
    px.g *= fade;
    px.b *= fade;
  }
}

// SB scale_image_to_half: leds_temp[64 + i] becomes [N/2 + i].
static void sb320_scale_image_to_half(CRGB* led_array) {
  for (uint16_t i = 0; i < SB320_HALF; i++) {
    s_sb320_temp[i] = led_array[i << 1];
    s_sb320_temp[SB320_HALF + i] = CRGB(0, 0, 0);
  }
  memcpy(led_array, s_sb320_temp, sizeof(CRGB) * SB320_N);
}

// SB shift_leds_up.
static void sb320_shift_leds_up(CRGB* led_array, uint16_t offset) {
  memcpy(s_sb320_temp, led_array, sizeof(CRGB) * SB320_N);
  memcpy(led_array + offset, s_sb320_temp, (SB320_N - offset) * sizeof(CRGB));
  memset(led_array, 0, offset * sizeof(CRGB));
}

// SB mirror_image_downwards: 64 + i / 63 - i become N/2 + i / N/2 - 1 - i.
static void sb320_mirror_image_downwards(CRGB* led_array) {
  for (uint16_t i = 0; i < SB320_HALF; i++) {
    s_sb320_temp[SB320_HALF + i] = led_array[SB320_HALF + i];
    s_sb320_temp[(SB320_HALF - 1) - i] = led_array[SB320_HALF + i];
  }
  memcpy(led_array, s_sb320_temp, sizeof(CRGB) * SB320_N);
}

// SB apply_prism_effect(iterations, opacity) with BLEND_ADD: leds = temp + fx.scale8(opacity).
static void sb320_apply_prism_effect(uint8_t iterations, uint8_t opacity) {
  for (uint8_t it = 0; it < iterations; it++) {
    memcpy(s_sb320_fx, s_sb320_leds, sizeof(CRGB) * SB320_N);  // save_leds_to_fx

    sb320_scale_image_to_half(s_sb320_fx);
    sb320_shift_leds_up(s_sb320_fx, SB320_HALF);
    sb320_mirror_image_downwards(s_sb320_fx);

    memcpy(s_sb320_temp, s_sb320_leds, sizeof(CRGB) * SB320_N);  // save_leds_to_temp
    for (uint16_t i = 0; i < SB320_N; i++) {
      s_sb320_leds[i] = s_sb320_temp[i] + s_sb320_fx[i].scale8(opacity);  // saturating add
    }
  }
}

// Note input for the 3.2.0 Bloom law, built from K1's own spectrogram_smooth
// (none of SB's analysis chain is ported).
//
// What 3.2.0 feeds Bloom (GDFT.h): each bin is its magnitude RELATIVE TO A
// RUNNING PEAK (max_mags followers, 0.0125 per frame both ways), stored as a
// FOURTH ROOT (sqrt(sqrt())); note_chromagram is the strongest octave per note.
// Bloom's 2^(SQUARE_ITER+1) power (default: fourth power) undoes the root, so a
// note's brightness is 0.5 x its peak-relative level.
//
// K1's spectrogram is LINEAR, with an AGC that holds the average bin near 0.25
// and soft-limits peaks. Fed raw into the fourth-power law a typical bin gives
// 0.004: measured on the emulator (15 Nov 2026) mode 38 put out 0.3-0.8x the
// existing Bloom's light, against about 2x on the real 3.2.0 firmware. (K1's
// chromagram_smooth is worse still: an octave average with a flatness gate that
// zeroes dense music - 0.5% of pixels lit on a loud chorus.)
//
// So: strongest octave per note from K1's spectrum, divided by a per-edge
// running peak with 3.2.0's follower rule, then the fourth root - and the
// 3.2.0 squaring law below runs unchanged. The follower is per edge so one
// edge's mode never changes the other edge's light.
static constexpr float SB320_LEVEL_FLOOR = 0.10f;    // K1 spectrum units; below this is treated as quiet
static constexpr float SB320_LEVEL_FOLLOW = 0.0125f; // SB max_mags_followers rate
static float s_sb320_level[2] = { SB320_LEVEL_FLOOR, SB320_LEVEL_FLOOR };

static void sb320_note_chromagram(uint8_t ch, float out[12]) {
  float oct_max[12];
  for (uint8_t n = 0; n < 12; n++) oct_max[n] = 0.0f;
  uint8_t range = CONFIG.CHROMAGRAM_RANGE;
  if (range > NUM_FREQS) range = NUM_FREQS;
  for (uint8_t i = 0; i < range; i++) {
    float v = float(spectrogram_smooth[i]);
    if (!(v > 0.0f)) v = 0.0f;
    if (v > 1.0f) v = 1.0f;
    if (v > oct_max[i % 12]) oct_max[i % 12] = v;
  }
  float frame_max = SB320_LEVEL_FLOOR;
  for (uint8_t n = 0; n < 12; n++) {
    if (oct_max[n] > frame_max) frame_max = oct_max[n];
  }
  s_sb320_level[ch] += (frame_max - s_sb320_level[ch]) * SB320_LEVEL_FOLLOW;
  const float ref = (s_sb320_level[ch] > SB320_LEVEL_FLOOR) ? s_sb320_level[ch] : SB320_LEVEL_FLOOR;
  for (uint8_t n = 0; n < 12; n++) {
    float level = oct_max[n] / ref;   // peak-relative, linear
    if (level > 1.0f) level = 1.0f;   // SB clamps the normalised bin to 1.0
    out[n] = sqrtf(sqrtf(level));     // SB stores the fourth root
  }
}

// SB calc_chromagram_color, per-channel params, SB-style note chromagram as input.
static CRGB sb320_calc_chromagram_color(const RenderParams* rp) {
  // K1 knob law (persistence/knobs.h) applied to this channel's CHROMA.
  const float chroma = float(rp->CHROMA);
  const bool chromatic_mode = (chroma >= 0.95f);
  const float chroma_val = chromatic_mode ? 1.0f : chroma * 1.05263157f;

  const uint8_t sat = (uint8_t)(255.0f * sb320_clamp01(rp->SATURATION));
  // SB SQUARE_ITER is uint8_t; K1 stores a float, so the fractional part is dropped.
  const float sq = rp->SQUARE_ITER < 0.0f ? 0.0f : (rp->SQUARE_ITER > 254.0f ? 254.0f : rp->SQUARE_ITER);
  const uint8_t square_iter = (uint8_t)sq;
  // SB hue = 255 * chroma_val + hue_shift; K1 phase is hue_position in 0..1.
  const uint8_t shifted_hue =
      (uint8_t)((int32_t)floorf(255.0f * chroma_val + 255.0f * float(hue_position)) & 0xFF);

  float note_chromagram[12];
  sb320_note_chromagram(vp_render_secondary_channel ? 1 : 0, note_chromagram);

  CRGB sum_color = CRGB(0, 0, 0);
  for (uint8_t i = 0; i < 12; i++) {
    float prog = i / 12.0f;

    float bright = note_chromagram[i];
    for (uint8_t s = 0; s < square_iter + 1; s++) {
      bright *= bright;
    }
    bright *= 0.5f;

    if (bright > 1.0f) {
      bright = 1.0f;
    }

    if (chromatic_mode == true) {
      CRGB out_col = CHSV((uint8_t)(255.0f * prog), sat, (uint8_t)(255.0f * bright));
      sum_color += out_col;
    } else {
      sum_color += CRGB(CHSV(shifted_hue, sat, (uint8_t)(255.0f * bright)));
    }
  }

  if (chromatic_mode == false) {
    sum_color = force_saturation(sum_color, sat);
  }

  return sum_color;
}

void light_mode_sb320_bloom() {
  const RenderParams* rp = active_render_params();
  const uint8_t ch = vp_render_secondary_channel ? 1 : 0;
  CRGB* leds_last = s_sb320_last[ch];
  CRGB* leds_aux = s_sb320_aux[ch];

  s_sb320_iter[ch]++;

  if (bitRead(s_sb320_iter[ch], 0) == 0) {
    CRGB sum_color = sb320_calc_chromagram_color(rp);

    // Slow mode only scrolls one LED at a time.
    for (uint16_t i = 0; i < SB320_N - 1; i++) {
      s_sb320_fx[(SB320_N - 1) - i] = leds_last[(SB320_N - 1) - i - 1];
    }
    s_sb320_fx[0] = sum_color;  // New information goes here

    memcpy(s_sb320_leds, s_sb320_fx, sizeof(CRGB) * SB320_N);  // load_leds_from_fx
    memcpy(leds_last, s_sb320_leds, sizeof(CRGB) * SB320_N);   // save_leds_to_last

    sb320_distort_logarithmic();
    sb320_fade_top_half(rp->MIRROR_ENABLED);

    memcpy(leds_aux, s_sb320_leds, sizeof(CRGB) * SB320_N);  // save_leds_to_aux
  } else {
    memcpy(s_sb320_leds, leds_aux, sizeof(CRGB) * SB320_N);  // load_leds_from_aux
  }

  // led_thread post chain, SB order. History (last/aux) is already saved and is not touched.
  // (1) Prism before mirror. SB takes the count as uint8_t, so the fractional part is ignored.
  const float prism_count = vp_render_secondary_channel ? SECONDARY_PRISM_COUNT : CONFIG.PRISM_COUNT;
  if (prism_count > 0.0f) {
    const float pc = prism_count > 255.0f ? 255.0f : prism_count;
    sb320_apply_prism_effect((uint8_t)floorf(pc), SB320_PRISM_OPACITY);
  }

  // (2) Mirror. SB does not scale Bloom to half before mirroring.
  if (rp->MIRROR_ENABLED) {
    sb320_shift_leds_up(s_sb320_leds, SB320_HALF);
    sb320_mirror_image_downwards(s_sb320_leds);
  }

  // (3) Hand the 8-bit image to the K1 output buffer (fully overwritten).
  for (uint16_t i = 0; i < SB320_N; i++) {
    leds_16[i] = crgb_to_crgb16(s_sb320_leds[i]);
  }
}

#endif  // K1_SB320_BLOOM_V1
