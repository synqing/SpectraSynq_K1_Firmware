"""Sample all FE gradients through the production HD sampler at native Q16 precision."""
import importlib.util
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "scripts/regression-harness/render_replay.py"

# Independent classification from the authored first and last RGB triplets.
CLOSED = {10, 35, 36, 38, 39, 40, 41}

MAIN = r'''
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#ifdef TEST_FE_SAMPLER
#define K1_FE_BOARD_V1
#define K1_AUDIO_FRAME_V1
#include "k1_audio_frame.h"
#include "k1_authored_source.h"
static K1AudioFrame test_frame;
bool k1_vp_audio_frame_valid() { return true; }
const K1AudioFrame& k1_vp_audio_frame() { return test_frame; }
#endif
#ifdef ENABLE_VP_PROBE_CMD
#include "effects/light_mode_gdft.cpp"
static void check_probe_phase() {
  uint32_t energy;
  test_frame.palette_travel[0] = 0.125f;
  const uint32_t a = vp_probe_render_hash(LIGHT_MODE_GDFT, true, .2f, .25f, SQ15x16(0), energy);
  test_frame.palette_travel[0] = 0.875f;
  const uint32_t b = vp_probe_render_hash(LIGHT_MODE_GDFT, true, .2f, .25f, SQ15x16(0), energy);
  const uint32_t c = vp_probe_render_hash(LIGHT_MODE_GDFT, true, .2f, .25f, SQ15x16(.37f), energy);
  if (a != b || a == c || !energy || vp_probe_uses_injected_phase ||
      test_frame.palette_travel[0] != .875f) std::exit(3);
}
#else
#include "lightshow_modes.h"
#endif

int main() {
#ifdef ENABLE_VP_PROBE_CMD
  check_probe_phase();
#endif
  // A palette-authored dark blue remains dark blue in FE live travel. Off
  // and prepared playback still use the legacy red presence cue at this stop.
  const CRGB16 dark = {SQ15x16(0), SQ15x16(0), SQ15x16(0.01)};
  const CRGB16 black = {};
  for (bool secondary : {false, true}) {
    for (bool shift : {false, true}) {
      RenderParams rp = build_primary_render_params();
      rp.CHROMA = 0;
      rp.SATURATION = 1;
      rp.AUTO_COLOR_SHIFT = secondary ? !shift : shift;
      SECONDARY_AUTO_COLOR_SHIFT = secondary ? shift : !shift;
      for (bool prepared : {false, true}) {
        bool keep = false;
#ifdef TEST_FE_SAMPLER
        test_frame.prepared.active = prepared;
        keep = shift && !prepared;
#endif
        for (CRGB16 sample : {dark, black}) {
          const auto got = waveform_palette_fallback(sample, &rp, secondary, 0.75f);
          const auto expect = keep ? sample : hsv(SQ15x16(0), SQ15x16(1), SQ15x16(0.75));
          if (got.r != expect.r || got.g != expect.g || got.b != expect.b) return 4;
        }
      }
    }
  }
#ifdef TEST_FE_SAMPLER
  test_frame.prepared.active = 0;
#endif
  if (gGradientPaletteCount != 44) return 1;
  const int bases[] = {-16384, 0, 1, 8192, 49152, 65535, 65536, 81920};
  unsigned long long manual_hash = 14695981039346656037ULL;
  for (int idx = 0; idx < 44; ++idx) {
    const unsigned char *stops = gGradientPalettes[idx];
    bool closed = CLOSED_PALETTES;
    for (bool secondary : {false, true}) {
      vp_render_secondary_channel = secondary;
      const auto& pal = cached_gradient_palette(idx, secondary);
      for (bool enabled : {false, true}) {
        CONFIG.AUTO_COLOR_SHIFT = secondary ? !enabled : enabled;
        SECONDARY_AUTO_COLOR_SHIFT = secondary ? enabled : !enabled;
        RenderParams params = build_primary_render_params();
        push_render_params(&params);
        for (int base : bases) {
          for (int step = -512; step <= 512; ++step) {
            double travel = step / 256.0;
#ifdef TEST_FE_SAMPLER
            test_frame.palette_travel[secondary] = travel;
            test_frame.palette_travel[!secondary] = 0.375f;
#else
            if (enabled) continue;
#endif
            hue_position = SQ15x16(0.37); // A second hue addition must fail.
            CRGB16 col = palette_manual_colour(pal, SQ15x16::fromInternal(base), SQ15x16(0.75));
            double u = (base & 65535) / 65536.0;
            if (enabled) {
              u += travel;
              u = closed ? u - std::floor(u) : std::fabs(std::remainder(u, 2.0));
            }
            double pos = u * 255.;
            unsigned s = 0;
            while (stops[s] != 255 && stops[s + 4] < pos) s += 4;
            unsigned t = stops[s] == 255 ? s : s + 4;
            double ratio = stops[t] == stops[s] ? 0. : (pos-stops[s]) / (stops[t]-stops[s]);
            int got[] = {col.r.getInternal(), col.g.getInternal(), col.b.getInternal()};
            for (int ch = 0; ch < 3; ++ch) {
              double a = stops[s + ch + 1], b = stops[t + ch + 1];
              double expected = (a + (b - a)*ratio) / 255.0 * 49152.0;
              if (std::fabs(expected - got[ch]) > 2.1) {
                std::fprintf(stderr, "palette=%d base=%d step=%d channel=%d got=%d expected=%.3f\n",
                             idx, base, step, ch, got[ch], expected);
                return 2;
              }
              if (!enabled) manual_hash = (manual_hash ^ got[ch]) * 1099511628211ULL;
            }
          }
        }
        pop_render_params();
      }
    }
  }
  std::printf("%016llx\n", manual_hash);
}
'''


def test_direct_and_reflected_travel_matches_authored_rgb(tmp_path):
    spec = importlib.util.spec_from_file_location("palette_test_replay", HARNESS)
    replay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(replay)
    checksums = []
    for build in ("legacy", "fe", "fe_probe"):
        # Only the harness TU includes the sampler, so its FE seam cannot be
        # replaced by an unrelated legacy inline definition at link time.
        replay.MODES = {"sampler": {"sources": []}}
        cpp = MAIN.replace("CLOSED_PALETTES", " || ".join(f"idx == {i}" for i in sorted(CLOSED)))
        if build != "legacy":
            cpp = "#define TEST_FE_SAMPLER\n" + cpp
        if build == "fe_probe":
            cpp = "#define ENABLE_VP_PROBE_CMD 1\n" + cpp
        replay._render_cpp = lambda *args, **kwargs: cpp
        ok, exe, info = replay.build_binary(tmp_path / build, mode="sampler")
        assert ok, info["stderr"]
        result = subprocess.run([exe], capture_output=True, text=True, check=False)
        assert result.returncode == 0, result.stderr
        checksums.append(result.stdout.strip())
    assert len(set(checksums)) == 1
