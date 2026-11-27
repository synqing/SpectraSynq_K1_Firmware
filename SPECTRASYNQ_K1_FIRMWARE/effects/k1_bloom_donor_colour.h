#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>

namespace sb_audio {

struct BloomColour {
  uint8_t channels[3] = {};
  float linear[3] = {};
  bool peak_limited = false;
};

inline BloomColour compose_bloom_colour(const float (&features)[12], const uint8_t (&palette)[12][3],
                                        unsigned square_iter, float exposure) {
  BloomColour colour;
  // Match the existing square_iter control's 0–10 range.
  const unsigned squarings = std::min(square_iter, 10u) + 1u;
  for (unsigned pitch = 0; pitch < 12; ++pitch) {
    const float feature = features[pitch];
    float shaped = std::isfinite(feature) ? std::min(1.0f, std::max(0.0f, feature)) : 0.0f;
    for (unsigned step = 0; step < squarings; ++step) shaped *= shaped;

    // Keep Bloom's half-value contrast and FastLED's value square, without
    // converting each faint note to an RGB byte before summing the chord.
    const float brightness = 0.5f * shaped;
    const float intensity = brightness * brightness;
    for (unsigned channel = 0; channel < 3; ++channel) {
      colour.linear[channel] += palette[pitch][channel] * intensity;
    }
  }

  const float peak = std::max(colour.linear[0], std::max(colour.linear[1], colour.linear[2]));
  const float gain = std::isfinite(exposure) ? std::max(0.0f, exposure) : 0.0f;
  if (peak == 0.0f || gain == 0.0f) return colour;

  // Limit the entire colour by one scale so bright chords keep their hue.
  const float peak_scale = 255.0f / peak;
  colour.peak_limited = gain > peak_scale;
  const float scale = std::min(gain, peak_scale);
  for (unsigned channel = 0; channel < 3; ++channel) {
    colour.channels[channel] = static_cast<uint8_t>(std::lround(colour.linear[channel] * scale));
  }
  return colour;
}

// Keep pitch contrast in the hue, while fresh broadband loudness sets the
// brightness of each new deposit. Old deposits continue their authored motion.
inline BloomColour compose_reactive_bloom_colour(const float (&features)[12],
    const uint8_t (&palette)[12][3], unsigned square_iter, float exposure, float pulse_amplitude,
    bool response = false) {
  float relative[12] = {}, maximum = 0.0f;
  for (unsigned pitch = 0; pitch < 12; ++pitch) {
    relative[pitch] = std::isfinite(features[pitch]) ?
      std::min(1.0f, std::max(0.0f, features[pitch])) : 0.0f;
    maximum = std::max(maximum, relative[pitch]);
  }
  if (maximum == 0.0f) return BloomColour{};
  // Normalise before repeated squaring: otherwise tiny valid features can
  // underflow to zero and delay colour even when the audio onset is clear.
  for (float &value : relative) value /= maximum;
  auto colour = compose_bloom_colour(relative, palette, square_iter, 0.0f);
  const float peak = std::max(colour.linear[0], std::max(colour.linear[1], colour.linear[2]));
  const float gain = std::isfinite(exposure) ? std::max(0.0f, exposure) : 0.0f;
  const float pulse = std::isfinite(pulse_amplitude) ?
    std::min(response ? 8.0f : 1.0f, std::max(0.0f, pulse_amplitude)) : 0.0f;
  // Contrast must shape the brightness of a new deposit as well as its hue.
  // Pivot at half-scale: weak material falls away, stronger hits gain definition,
  // and contrast zero retains the original linear pulse transfer. This is a
  // stateless display curve; it adds no audio history, threshold or gain follower.
  const unsigned contrast = std::min(square_iter, 10u);
  const float relative_pulse = 2.0f * pulse;
  float pulse_contrast = 1.0f;
  for (unsigned step = 0; step < contrast / 2u; ++step) pulse_contrast *= relative_pulse;
  if (contrast & 1u) pulse_contrast *= std::sqrt(relative_pulse);
  const float requested = 63.75f * (gain * pulse * pulse_contrast);
  float target = std::min(255.0f, requested);
  if (response) {
    // Keep the noise floor and zero intact. Lift the middle of the musical
    // range, then approach full drive smoothly above the original 128-count knee.
    const float mid = std::max(0.0f, 1.0f - std::fabs(2.0f * pulse - 1.0f));
    const float lifted = requested * (1.0f + 0.5f * mid);
    const float above = std::max(0.0f, lifted - 128.0f);
    target = std::min(lifted, 128.0f) + 127.0f * above / (127.0f + above);
  }
  colour.peak_limited = requested > 255.0f;
  if (peak == 0.0f || target == 0.0f) return colour;
  for (unsigned channel = 0; channel < 3; ++channel)
    colour.channels[channel] = static_cast<uint8_t>(std::lround((colour.linear[channel] / peak) * target));
  return colour;
}

// Bloom note novelty (27 Nov 2026, ported from SB-MainRPL image p21, where it was measured on the unit: the share
// of the light in the biggest palette band fell 33 -> 24 %, 29 -> 22 %, 36 -> 28 % with this step alone). The loudest
// pitch class is the same one for most of a track (usually the bass), so one palette colour dominates Bloom. Each
// class is measured against its own recent average (one pole, 4 s, on power) before the unchanged loudest-note law.
// order: 2 when the features are amplitudes (this firmware's chromagram), 4 for fourth-root features (SB-MainRPL).
struct BloomNovelty {
  float average[12] = {};
  bool ready = false;
  void apply(const float (&features)[12], float seconds, float (&shaped)[12], unsigned order = 2) {
    constexpr float kTau = 4.0f, kFloor = 0.02f;
    const float alpha = seconds > 0.0f ? -std::expm1(-std::min(seconds, 0.5f) / kTau) : 0.0f;
    float ratio[12] = {}, maximum = 0.0f;
    for (unsigned pitch = 0; pitch < 12; ++pitch) {
      const float feature = std::isfinite(features[pitch]) ? std::min(1.0f, std::max(0.0f, features[pitch])) : 0.0f;
      const float power = order == 4 ? (feature * feature) * (feature * feature) : feature * feature;
      if (!ready) average[pitch] = power;
      else average[pitch] += (power - average[pitch]) * alpha;
      ratio[pitch] = power / (average[pitch] + kFloor);
      maximum = std::max(maximum, ratio[pitch]);
    }
    ready = true;
    for (unsigned pitch = 0; pitch < 12; ++pitch) {
      const float relative = maximum > 0.0f ? ratio[pitch] / maximum : 0.0f;
      shaped[pitch] = order == 4 ? std::sqrt(std::sqrt(relative)) : std::sqrt(relative);
    }
  }
};

}  // namespace sb_audio
