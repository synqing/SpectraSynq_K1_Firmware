#pragma once
#include <algorithm>
#include <cmath>
#include <stdint.h>

// Isolated streak layer from k1_prism_lab.h. The existing Bloom canvas supplies
// the base picture and retains the selected Prism algorithm. Each edge owns a layer.
struct K1BloomStreakOverlay {
  struct Streak {
    float position{}, remaining{}, lifetime{};
    CRGB colour{};
  };
  Streak streaks[8]{};
  unsigned next{};
  float level{}, since_hit{};
  uint32_t last_us{};
  bool active{};

  static unsigned peak(CRGB pixel) {
    return std::max(pixel.r, std::max(pixel.g, pixel.b));
  }

  void draw(CRGB* image, CRGB source, unsigned length, float prism, uint32_t now) {
    if (!length || length > 12 || !(prism > 0.0f)) {
      active = false;
      return;
    }
    const uint32_t elapsed = now - last_us;
    const bool restart = !active || elapsed > 100000;
    const float dt = restart ? 0.006f : float(elapsed) * 1e-6f;
    if (restart) {
      for (auto& streak : streaks) streak.remaining = 0.0f;
      next = 0;
      level = 0.0f;
      since_hit = 1.0f;
      active = true;
    }
    last_us = now;
    const float amplitude = float(peak(source));
    const bool hit = amplitude - level > std::max(14.0f, 0.5f * level) && since_hit >= 0.095f;
    level += (amplitude - level) * (1.0f - std::exp(-dt / 0.0834f));
    since_hit = hit ? 0.0f : since_hit + dt;
    const float gain = std::min(1.0f, prism * 0.5f);
    const CRGB colour(uint8_t(source.r * gain), uint8_t(source.g * gain), uint8_t(source.b * gain));
    if (hit) {
      auto& streak = streaks[next];
      next = (next + 1) % 8;
      streak.position = 64.0f - float(length);
      streak.remaining = streak.lifetime = 0.190f + 0.095f * std::min(10.0f, prism);
      streak.colour = colour;
    } else {
      auto& last = streaks[(next + 7) % 8];
      if (last.remaining > 0 && last.lifetime - last.remaining <= 0.048f && peak(colour) > peak(last.colour))
        last.colour = colour;
    }
    for (auto& streak : streaks) {
      if (streak.remaining <= 0.0f) continue;
      float weight = std::min(1.0f, 2.0f * streak.remaining / streak.lifetime);
      for (unsigned t = 0; t < length; ++t) {
        if (t > 1) weight *= 0.5f;
        const int x = int(streak.position) + int(t);
        if (x < 0 || x >= 64) continue;
        const CRGB pixel(uint8_t(std::lround(streak.colour.r * weight)),
                         uint8_t(std::lround(streak.colour.g * weight)),
                         uint8_t(std::lround(streak.colour.b * weight)));
        if (peak(pixel) > peak(image[x])) image[x] = pixel;
      }
      streak.remaining -= dt;
      streak.position -= 42.0f * dt;
    }
  }
};
