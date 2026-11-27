#include "lightshow_modes.h"

#ifdef K1_FE_BLOOM_PITCH_PULSE
#include "k1_bloom_donor_colour.h"
#ifdef K1_BLOOM_REF_PROBE_V1
void k1_bloom_ref_note_chroma(const float strengths[12]);   // audio/k1_bloom_ref_probe.h
#endif
#ifdef K1_BLOOM_HYBRID_V1
#include <cstring>
uint8_t k1_bloom_colour();   // effects/k1_bloom_hybrid.h (included below)
#endif

static CRGB16 bloom_pitch_pulse(const CRGBPalette16& palette, const RenderParams& params,
                                bool response = false) {
  const auto& audio = k1_vp_audio_snapshot_read();
#ifdef K1_BLOOM_REF_PROBE_V1
  {  // bench recorder: one note record per audio frame (first caller of the frame)
    static uint32_t noted_ms = 0;
    static bool noted = false;
    if (!noted || audio.frame_ms != noted_ms) {
      float strengths[12];
      for (unsigned pitch = 0; pitch < 12; ++pitch) strengths[pitch] = float(chromagram_pregate[pitch]);
      k1_bloom_ref_note_chroma(strengths);
      noted_ms = audio.frame_ms; noted = true;
    }
  }
#endif
  const float pulse = response ? audio.bloom_response_level : audio.bloom_pulse;
  if (pulse <= 0.0f) return {};
  float pitches[12];
  uint8_t colours[12][3];
  for (unsigned pitch = 0; pitch < 12; ++pitch) {
    pitches[pitch] = float(chromagram_pregate[pitch]);
    const auto sample = palette_manual_colour(palette, SQ15x16(pitch / 12.0f), SQ15x16(1));
    colours[pitch][0] = uint8_t(lroundf(float(sample.r) * 255.0f));
    colours[pitch][1] = uint8_t(lroundf(float(sample.g) * 255.0f));
    colours[pitch][2] = uint8_t(lroundf(float(sample.b) * 255.0f));
  }
#ifdef K1_BLOOM_HYBRID_V1
  if (k1_bloom_colour() & 2) {
    // One update per audio frame; both edges and every render of that frame read the same result.
    static sb_audio::BloomNovelty novelty;
    static float shaped[12];
    static uint32_t last_ms = 0;
    static bool primed = false;
    if (!primed || audio.frame_ms != last_ms) {
      novelty.apply(pitches, primed ? float(uint32_t(audio.frame_ms - last_ms)) * 0.001f : 0.0f, shaped);
      last_ms = audio.frame_ms;
      primed = true;
    }
    memcpy(pitches, shaped, sizeof(shaped));
  }
#endif
  const auto deposit = sb_audio::compose_reactive_bloom_colour(
      pitches, colours, unsigned(params.SQUARE_ITER), 1.0f, pulse, response);
  return {deposit.channels[0] / 255.0, deposit.channels[1] / 255.0, deposit.channels[2] / 255.0};
}
#ifdef K1_EMU_FIXTURE
#include "k1_emu_fixture.h"
#endif
#ifdef K1_BLOOM_HYBRID_V1
#include "k1_bloom_hybrid.h"
// Set only while render_fe_bloom_hybrid() runs (single render thread).
static bool s_fe_bloom_hybrid_call = false;
// Which motion last wrote each edge's history (0 = Bloom / Bloom Response, 1 = Hybrid).
static uint8_t s_fe_bloom_variant[2] = {0, 0};
#endif
bool render_fe_bloom_motion(ChannelEffectState& edge, CRGB16* history, bool response) {
  const RenderParams* rp = active_render_params();
  const bool secondary = vp_render_secondary_channel;
  if (!rp->MIRROR_ENABLED || !render_params_palette_owns_colour(rp, secondary) ||
      !render_params_auto_colour_shift(rp, secondary) || k1_vp_prepared_active()) return false;
  const auto& palette = cached_gradient_palette(render_params_palette_index(rp, secondary), secondary);
  if (edge.bloom_motion.response != response) edge.bloom_motion.active = false;
  edge.bloom_motion.response = response;
#ifdef K1_BLOOM_HYBRID_V1
  // Switching between Bloom and Bloom Hybrid starts a fresh history, as a mode change should.
  const uint8_t variant = s_fe_bloom_hybrid_call ? 1 : 0;
  if (s_fe_bloom_variant[secondary ? 1 : 0] != variant) edge.bloom_motion.active = false;
  s_fe_bloom_variant[secondary ? 1 : 0] = variant;
#endif
  const auto colour = bloom_pitch_pulse(palette, *rp, response);
  const CRGB deposit(lroundf(float(colour.r)*255), lroundf(float(colour.g)*255),
                     lroundf(float(colour.b)*255));
#ifdef K1_EMU_FIXTURE
  const uint32_t now = uint32_t(k1_emu_fixture_app_us());
#else
  const uint32_t now = uint32_t(esp_timer_get_time());
#endif
#ifdef K1_BLOOM_HYBRID_V1
  if (s_fe_bloom_hybrid_call) k1_bloom_hybrid_advance(edge.bloom_motion, now, deposit); else
#endif
  bloom_advance(edge.bloom_motion, now, deposit);
  CRGB image[128];
  const float prism = rp->xfade_incoming ? rp->xfade_prism_count
                                        : (secondary ? SECONDARY_PRISM_COUNT : CONFIG.PRISM_COUNT);
#ifdef K1_BLOOM_HYBRID_V1
  if (s_fe_bloom_hybrid_call) k1_bloom_hybrid_canvas(edge.bloom_motion, VP_FIX_PRISM_DEFAULT_OFF ? 0.0f : prism, image); else
#endif
  bloom_canvas(edge.bloom_motion, VP_FIX_PRISM_DEFAULT_OFF ? 0.0f : prism, image);
  constexpr unsigned half = NATIVE_RESOLUTION / 2;
  for (unsigned i = 0; i < half; ++i) {
    const unsigned coord = i * 63 * 256 / (half - 1);
    const unsigned left = coord >> 8;
    const CRGB pixel = left == 63 ? image[63] : bloom_lerp(image[left], image[left+1], uint8_t(coord));
    leds_16[half-1-i] = leds_16[half+i] = crgb_to_crgb16(pixel);
  }
  memcpy(history, leds_16, sizeof(CRGB16) * NATIVE_RESOLUTION);
  return true;
}

#ifdef K1_BLOOM_HYBRID_V1
// Bloom Hybrid (bench A/B): the same deposit, palette, Prism and mirror as Bloom; only the
// motion differs (effects/k1_bloom_hybrid.h).
bool render_fe_bloom_hybrid(ChannelEffectState& edge, CRGB16* history) {
  s_fe_bloom_hybrid_call = true;
  const bool rendered = render_fe_bloom_motion(edge, history, false);
  s_fe_bloom_hybrid_call = false;
  return rendered;
}
#endif

#endif

void light_mode_bloom(CRGB16* leds_prev_buffer, SQ15x16 shift_multiplier, bool response) { // Accept previous buffer as argument
  const RenderParams* rp = active_render_params();
  // Clear output
  memset(leds_16, 0, sizeof(CRGB16) * NATIVE_RESOLUTION);

  // Draw previous frame shifted with mood scaling.
  // Shift speed is in *pixels per frame*; the original 0.250..2.000 range was tuned for
  // NATIVE_RESOLUTION=128. Scale by NR/128.0 so the bloom propagates at the same visual
  // speed regardless of strip length (otherwise wider strips look like a static sheet).
  const float bloom_scale = (float(NATIVE_RESOLUTION) / 128.0f) * VP_BLOOM_SHIFT_SCALE;
  SQ15x16 vp_bloom_alpha = SQ15x16(VP_FIX_BLOOM_DECAY ? 0.88f : VP_BLOOM_ALPHA);
  draw_sprite(leds_16, leds_prev_buffer, NATIVE_RESOLUTION, NATIVE_RESOLUTION,
              (0.250 + 1.750 * rp->MOOD) * bloom_scale * float(shift_multiplier), vp_bloom_alpha);

  //-------------------------------------------------------
  // Calculate new color input based on chromagram
  CRGB16 sum_color;
  SQ15x16 share = 1 / 6.0; // Normalization factor if summing all 12 bins
  memset(&sum_color, 0, sizeof(CRGB16)); // Initialize sum_color

  // Phase 1 2026-05-20: hoist palette construction OUT of the per-bin loop (was 12x redundant).
  bool render_secondary = vp_render_secondary_channel;
  bool palette_owns_colour = render_params_palette_owns_colour(rp, render_secondary);
  uint8_t palette_to_use_bl = render_params_palette_index(rp, render_secondary);
  const CRGBPalette16& pal_bl = cached_gradient_palette(palette_to_use_bl, render_secondary);

  for (uint8_t i = 0; i < 12; i++) {
    float prog = i / 12.0;
    SQ15x16 bin = chromagram_smooth[i];

    CRGB16 add_color;
    if (palette_owns_colour) {
        add_color = {0, 0, 0};
    } else {
         // Bloom Classic: sum every note colour before applying global contrast.
         add_color = hsv(SQ15x16(prog), SQ15x16(rp->SATURATION), bin * bin * share);
    }

    sum_color.r += add_color.r;
    sum_color.g += add_color.g;
    sum_color.b += add_color.b;
  }

  // Clamp color values
  if (sum_color.r > 1.0) { sum_color.r = 1.0; };
  if (sum_color.g > 1.0) { sum_color.g = 1.0; };
  if (sum_color.b > 1.0) { sum_color.b = 1.0; };

  if (!palette_owns_colour) {
    for (uint8_t i = 0; i < rp->SQUARE_ITER; i++) {
      sum_color.r *= sum_color.r;
      sum_color.g *= sum_color.g;
      sum_color.b *= sum_color.b;
    }
#ifdef K1_FE_BLOOM_PITCH_PULSE
  } else if (shift_multiplier == SQ15x16(1.0) && render_params_auto_colour_shift(rp, render_secondary) && !k1_vp_prepared_active()) {
    sum_color = bloom_pitch_pulse(pal_bl, *rp, response);
#endif
  } else {
    sum_color = palette_chroma_colour(pal_bl, SQ15x16(0.0), rp->CHROMA);
  }

  // Apply saturation and hue adjustments (similar to original logic but using fixed point)
  CRGB temp_col_rgb = { uint8_t(sum_color.r * 255), uint8_t(sum_color.g * 255), uint8_t(sum_color.b * 255) };
  if (!palette_owns_colour || (VP_BLOOM_FORCE_SATURATION && !VP_FIX_BLOOM_DECAY)) {
    temp_col_rgb = force_saturation(temp_col_rgb, 255 * rp->SATURATION);
  }

  if (!palette_owns_colour && chromatic_mode == false) {
    SQ15x16 led_hue = chroma_val + hue_position + SQ15x16(0.05);
    temp_col_rgb = force_hue(temp_col_rgb, 255*float(led_hue));
  }

  CRGB16 final_insert_color = { temp_col_rgb.r / 255.0, temp_col_rgb.g / 255.0, temp_col_rgb.b / 255.0 };

  // If in palette mode (non-chromatic), override final_insert_color with the palette sum
  if (palette_owns_colour) {
      // Clamp the summed palette color before assigning
      if (sum_color.r > 1.0) sum_color.r = 1.0; else if (sum_color.r < 0.0) sum_color.r = 0.0;
      if (sum_color.g > 1.0) sum_color.g = 1.0; else if (sum_color.g < 0.0) sum_color.g = 0.0;
      if (sum_color.b > 1.0) sum_color.b = 1.0; else if (sum_color.b < 0.0) sum_color.b = 0.0;
      final_insert_color = sum_color; 
  }

  // Insert the new color at the center of the strip
  uint16_t center_idx1 = (NATIVE_RESOLUTION / 2) - 1;
  uint16_t center_idx2 = NATIVE_RESOLUTION / 2;
  leds_16[center_idx1] = final_insert_color;
  leds_16[center_idx2] = final_insert_color; // Insert in two center pixels for symmetry

  // Snapshot bounded transport history before display-only edge fade and mirror.
  finalize_additive_frame(leds_16, leds_prev_buffer, true);

  //-------------------------------------------------------

  // Apply fade towards the ends of the strip (adjust fade range if needed)
  uint16_t fade_width = NATIVE_RESOLUTION / 4; // Fade over the outer quarters
  for(uint16_t i = 0; i < fade_width; i++) {
    float prog = (float)i / (fade_width - 1);
    SQ15x16 fade_amount = SQ15x16(prog * prog); // Quadratic fade, ensure SQ15x16

    // Fade right end
    leds_16[NATIVE_RESOLUTION - 1 - i].r *= fade_amount;
    leds_16[NATIVE_RESOLUTION - 1 - i].g *= fade_amount;
    leds_16[NATIVE_RESOLUTION - 1 - i].b *= fade_amount;

    // Fade left end
    leds_16[i].r *= fade_amount;
    leds_16[i].g *= fade_amount;
    leds_16[i].b *= fade_amount;
  }

  // Mirroring is implicitly handled by the structure? Or apply explicitly if needed.
  // If the sprite shift + center insert doesn't create symmetry, uncomment:
   mirror_image_downwards(leds_16); // Re-enabled mirroring
}

void light_mode_bloom_fast(CRGB16* leds_prev_buffer) {
  light_mode_bloom(leds_prev_buffer, SQ15x16(2.0));
}
