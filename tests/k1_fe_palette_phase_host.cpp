#include <algorithm>
#include <cassert>
#include <cmath>
#include "k1_palette_phase.h"
#include "k1_audio_frame.h"

// Audio and settings presented to the production producer.
constexpr int SPECTRAL_HISTORY_LENGTH = 5;
static unsigned spectral_history_index;
static float novelty_curve[SPECTRAL_HISTORY_LENGTH];
static bool silence, SECONDARY_AUTO_COLOR_SHIFT;
static struct { bool AUTO_COLOR_SHIFT; } CONFIG;
#include "fe_palette_producer.inc"

static K1AudioFrame tick(unsigned hop, bool prepared) {
  novelty_curve[spectral_history_index] = hop % 24 == 0 ? 0.17f : 0.003f;
  spectral_history_index = (spectral_history_index + 1) % SPECTRAL_HISTORY_LENGTH;
  K1AudioFrame producer{}, consumer{};
  producer.ap_generation = hop + 1;
  k1_fe_palette_phase_publish(producer, prepared);
  k1_audio_frame_publish(producer);
  assert(k1_audio_frame_acquire(&consumer));
  for (unsigned i = 0; i < 2; ++i) {
    assert(consumer.palette_travel[i] == producer.palette_travel[i]);
    assert(consumer.palette_mix[i] == producer.palette_mix[i]);
  }
  return consumer;
}

int main() {
  K1PaletteDrive drive;
  K1PaletteEdgePhase independent;
  K1PaletteEdgePhase restarted;
  unsigned turns = 0;
  for (unsigned hop = 0; hop < 120000; ++hop) {
    // Interleave manual, music and prepared, including a reset after active motion.
    CONFIG.AUTO_COLOR_SHIFT = hop % 1300 < 50;
    SECONDARY_AUTO_COLOR_SHIFT = true;
    k1_fe_publish_shift_switches(CONFIG.AUTO_COLOR_SHIFT, SECONDARY_AUTO_COLOR_SHIFT);
    // An incoming crossfade can temporarily invert both globals during this hop.
    CONFIG.AUTO_COLOR_SHIFT = !CONFIG.AUTO_COLOR_SHIFT;
    SECONDARY_AUTO_COLOR_SHIFT = false;
    const bool prepared = hop % 7000 >= 6950;
    const auto frame = tick(hop, prepared);
    CONFIG.AUTO_COLOR_SHIFT = !CONFIG.AUTO_COLOR_SHIFT;
    if (prepared) {
      for (unsigned edge = 0; edge < 2; ++edge) {
        assert(frame.palette_travel[edge] == 0.0f);
        assert(frame.palette_mix[edge] == -0.35f);
      }
      continue;
    }
    const float novelty = hop % 24 == 0 ? 0.17f : 0.003f;
    const float step = drive.advance(novelty, false);
    const int old_direction = independent.direction;
    const float old_position = independent.travel;
    independent.step(true, step);
    if (CONFIG.AUTO_COLOR_SHIFT) {
      restarted.step(true, step);
    } else {
      restarted = K1PaletteEdgePhase{};
    }
    assert(frame.palette_travel[0] == restarted.travel);
    assert(frame.palette_mix[0] == restarted.mix);
    assert(frame.palette_travel[1] == independent.travel);
    assert(frame.palette_mix[1] == independent.mix);
    assert(independent.travel >= 0.0f && independent.travel < 2.0f);
    const float change = std::fabs(independent.travel - old_position);
    assert(std::min(change, 2.0f - change) <= step + 2e-7f);
    turns += independent.direction != old_direction;
  }
  assert(turns > 2);

  // Fixed oracle for the published drive law, independent of the implementation.
  K1PaletteDrive ranks;
  assert(ranks.advance(0, true) == 0.0f);
  assert(ranks.advance(0, false) == 0.0f);
  assert(ranks.advance(0, false) == 0.0f);
  assert(std::fabs(ranks.advance(1, false) - 0.0003f * 0.02f) < 1e-10f);
}
