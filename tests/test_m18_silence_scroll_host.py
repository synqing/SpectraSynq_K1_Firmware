"""DEF-003: mode 18 (Waveform Tempo) must not stop travelling while a live sound is present.

Compiles the PRODUCT effect file effects/light_mode_waveform_tempo.cpp on the host,
unmodified, against a small stand-in for the firmware headers. The strip helpers it
calls (scroll, mirror, amplitude-to-position) are the product functions, cut out of
visual/lightshow_modes.h and visual/led_utilities.h by brace matching at test time; the
audio snapshot and tempo event structs are the product headers themselves. Only the
colour source, the clock and the audio inputs are stand-ins, set by the scenario.

The defect (docs/defects/DEF-003-mode18-scroll-halts-under-latched-silence.md): the
scroll was halted on the raw silence flag while the dark gate, a few lines below,
already treated "silence flag set but a live peak present" as live. With the flag
latched and a steady sound present the picture kept being painted but stopped
travelling. Flag K1_M18_LIVE_SCROLL_V1 makes the scroll use the same live test.

What is checked:
  * with the flag, the picture travels outward under a latched silence flag with a live
    peak (this test fails on source without the fix);
  * without the flag, every frame of every scenario equals the reference recorded from
    the source before the fix (fixtures/m18_silence_scroll/golden.json), so a build that
    does not set the flag is unchanged;
  * with the flag, true silence (flag set, no live peak) still drains to dark, and every
    frame is identical to the build without the flag in true silence, in normal
    not-silent play and under the deterministic probe path;
  * a live signal is never blanked by the latched flag (Captain ruling, 9 Aug 2026).
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "SPECTRASYNQ_K1_FIRMWARE"
SRC = FW / "effects/light_mode_waveform_tempo.cpp"
GOLDEN = Path(__file__).resolve().parent / "fixtures/m18_silence_scroll/golden.json"
FLAG = "K1_M18_LIVE_SCROLL_V1"
PX = 160
FRAME_MS = 5          # 200 frames a second, close to the 205 measured on the S31 bench unit


def _function(src: str, signature: str) -> str:
    start = src.index(signature)
    brace = src.index("{", start)
    depth = 0
    for i in range(brace, len(src)):
        depth += (src[i] == "{") - (src[i] == "}")
        if depth == 0:
            return src[start:i + 1]
    raise AssertionError(signature)


def _fixedpoints_include() -> Path:
    for cand in sorted((ROOT / ".pio/libdeps").glob("*/FixedPoints/src")) + [ROOT / "libraries/FixedPoints/src"]:
        if (cand / "FixedPoints.h").exists():
            return cand
    pytest.skip("FixedPoints library not found (.pio/libdeps or libraries/)")


STUB_MODES = r"""#pragma once
// Host stand-in for visual/lightshow_modes.h: only what light_mode_waveform_tempo.cpp uses.
#include <cmath>
#include <cstdint>
#include <cstring>
#include <FixedPoints.h>
#include <FixedPointsCommon.h>
#define NATIVE_RESOLUTION 160
struct CRGB16 { SQ15x16 r, g, b; };
struct CRGBPalette16 { int unused; };
struct RenderParams { bool MIRROR_ENABLED; float CHROMA; float SATURATION; };
struct ChannelEffectState { float tempo_scroll_accum; uint32_t tempo_last_ms; };
inline CRGB16 leds_16[NATIVE_RESOLUTION];
inline CRGB16 leds_16_temp[NATIVE_RESOLUTION];
inline bool led_thread_halt = false;
inline bool vp_render_secondary_channel = false;
inline float waveform_peak_scaled = 0.0f;
inline float VP_WAVEFORM_FALLBACK_BRIGHTNESS = 1.0f;
inline uint32_t host_ms = 0;
inline uint32_t millis() { return host_ms; }
inline RenderParams host_rp = {true, 0.0f, 1.0f};
inline const RenderParams* active_render_params() { return &host_rp; }
inline CRGB16 host_inject = {SQ15x16(0.20f), SQ15x16(0.60f), SQ15x16(1.0f)};
inline CRGB16 effect_palette_or_chroma_colour(const RenderParams*, bool, SQ15x16) { return host_inject; }
inline bool render_params_palette_owns_colour(const RenderParams*, bool) { return true; }
inline uint8_t render_params_palette_index(const RenderParams*, bool) { return 0; }
inline const CRGBPalette16& cached_gradient_palette(uint8_t, bool) { static CRGBPalette16 p{}; return p; }
inline CRGB16 palette_manual_colour(const CRGBPalette16&, SQ15x16, SQ15x16 b) { return CRGB16{b, b, b}; }
inline CRGB16 hsv(SQ15x16, SQ15x16, SQ15x16 v) { return CRGB16{v, v, v}; }
inline CRGB16 clamp_crgb16(CRGB16 c) {
  const SQ15x16 one = SQ15x16(1.0f), zero = SQ15x16(0.0f);
  if (c.r > one) c.r = one; if (c.r < zero) c.r = zero;
  if (c.g > one) c.g = one; if (c.g < zero) c.g = zero;
  if (c.b > one) c.b = one; if (c.b < zero) c.b = zero;
  return c;
}
// waveform_palette_fallback (lightshow_modes.h, 20 Nov 2026) as built without K1_FE_BOARD_V1:
// the legacy HSV rescue the golden frames were recorded with.
inline CRGB16 waveform_palette_fallback(const CRGB16& sample, const RenderParams* rp, bool, float brightness) {
  const float peak = fmaxf(fmaxf(float(sample.r), float(sample.g)), float(sample.b));
  if (brightness > 0.0f && peak < 0.02f) return hsv(SQ15x16(rp->CHROMA), SQ15x16(rp->SATURATION), SQ15x16(brightness));
  return sample;
}
// ---- product helpers, copied from the firmware headers by the test ----
@@PRODUCT_HELPERS@@
"""

STUB_ACCESS = r"""#pragma once
// Host stand-in for audio/k1_vp_audio_access.h. The structs are the product headers.
#include "k1_tempo.h"
inline K1TempoEvent host_tempo{};
inline K1AudioSnapshot host_snap{};
inline bool host_prepared = false;
inline K1TempoEvent k1_vp_tempo_read() { return host_tempo; }
inline K1AudioSnapshot k1_vp_audio_snapshot_read() { return host_snap; }
inline bool k1_vp_prepared_active() { return host_prepared; }
"""

DRIVER = r"""
#include <cstdio>
#include <cstdlib>
#include "lightshow_modes.h"
#include "k1_vp_audio_access.h"
void light_mode_waveform_tempo(ChannelEffectState& fx);
// argv: frame_ms mirror probe then steps "seconds,silence,peak_lo,peak_hi,vu,spectral,novelty,conf"
int main(int argc, char** argv) {
  const int frame_ms = atoi(argv[1]);
  host_rp.MIRROR_ENABLED = atoi(argv[2]) != 0;
  led_thread_halt = atoi(argv[3]) != 0;
  ChannelEffectState fx = {0.0f, 0u};
  memset(leds_16, 0, sizeof(leds_16));
  host_ms = 1000;
  double t = 0.0;
  for (int a = 4; a < argc; a++) {
    float sec, sil, plo, phi, vu, spec, nov, conf;
    if (sscanf(argv[a], "%f,%f,%f,%f,%f,%f,%f,%f", &sec, &sil, &plo, &phi, &vu, &spec, &nov, &conf) != 8) return 2;
    const int frames = (int)(sec * 1000.0f / frame_ms + 0.5f);
    for (int f = 0; f < frames; f++) {
      host_ms += frame_ms; t += frame_ms / 1000.0;
      // peak moves between lo and hi on a fixed 1.3 Hz triangle; lo == hi gives a steady peak
      double ph = fmod(t * 1.3, 1.0); double tri = ph < 0.5 ? ph * 2.0 : 2.0 - ph * 2.0;
      const float peak = plo + (phi - plo) * (float)tri;
      host_snap.frame_ms = host_ms; host_snap.peak_scaled = peak; host_snap.vu_level = vu;
      host_snap.novelty = nov; host_snap.spectral_energy = spec; host_snap.low_energy = spec;
      host_snap.mid_energy = spec; host_snap.high_energy = spec; host_snap.chroma_strength = 0.5f;
      host_snap.silence = sil != 0.0f;
      waveform_peak_scaled = peak;
      host_tempo.bpm = 120.0f; host_tempo.phase01 = (float)fmod(t * 2.0, 1.0); host_tempo.confidence = conf;
      host_tempo.beat_tick = false; host_tempo.locked = conf >= 0.6f; host_tempo.beat_strength = 0.5f;
      light_mode_waveform_tempo(fx);
      uint16_t out[NATIVE_RESOLUTION * 3];
      for (int i = 0; i < NATIVE_RESOLUTION; i++) {
        const float c[3] = {float(leds_16[i].r), float(leds_16[i].g), float(leds_16[i].b)};
        for (int k = 0; k < 3; k++) {
          float v = c[k]; if (v < 0.0f) v = 0.0f; if (v > 1.0f) v = 1.0f;
          out[i * 3 + k] = (uint16_t)(v * 65535.0f + 0.5f);
        }
      }
      fwrite(out, sizeof(out), 1, stdout);
    }
  }
  return 0;
}
"""

# name -> (mirror, probe, steps). Step: seconds, silence, peak_lo, peak_hi, vu, spectral, novelty, tempo confidence.
SCENARIOS = {
    # 0.5 s of true silence, then 3 s of a steady live sound with the silence flag still latched.
    "latched_live_steady": (1, 0, ["0.5,1,0,0,0,0,0,0", "3.0,1,0.4,0.4,0.3,0.3,0.1,0"]),
    # the same with a peak only just above the presence floor (dot next to the centre).
    "latched_live_low": (1, 0, ["0.5,1,0,0,0,0,0,0", "3.0,1,0.03,0.03,0.03,0.3,0.1,0"]),
    # the same on the un-mirrored path (full-strip scroll helper).
    "latched_live_unmirrored": (0, 0, ["0.5,1,0,0,0,0,0,0", "3.0,1,0.4,0.4,0.3,0.3,0.1,0"]),
    # the three sounds above with the silence flag clear: what "travelling" looks like.
    "clear_live_steady": (1, 0, ["0.5,1,0,0,0,0,0,0", "3.0,0,0.4,0.4,0.3,0.3,0.1,0"]),
    "clear_live_low": (1, 0, ["0.5,1,0,0,0,0,0,0", "3.0,0,0.03,0.03,0.03,0.3,0.1,0"]),
    "clear_live_unmirrored": (0, 0, ["0.5,1,0,0,0,0,0,0", "3.0,0,0.4,0.4,0.3,0.3,0.1,0"]),
    # live play, then true silence: must drain to dark and stay dark.
    "true_silence_drains": (1, 0, ["1.0,0,0.2,0.7,0.3,0.3,0.2,0", "2.0,1,0,0,0,0,0,0"]),
    # ordinary not-silent play, tempo unlocked then locked.
    "not_silent": (1, 0, ["1.5,0,0.1,0.8,0.3,0.3,0.2,0", "1.5,0,0.1,0.8,0.3,0.3,0.2,0.7"]),
    # the deterministic probe path (render thread halted).
    "probe_path": (1, 1, ["1.0,1,0.4,0.4,0.3,0.3,0.1,0"]),
}


def _compiler():
    # Homebrew GCC, as the other host tests use: the FixedPoints library's in-class constexpr
    # constants do not compile with Apple clang.
    cxx = shutil.which("g++-16") or shutil.which("g++-15") or shutil.which("g++-14")
    assert cxx, "Homebrew GCC (g++-16) is required; put /opt/homebrew/bin first on PATH"
    return cxx


def build(tmp: Path, with_flag: bool) -> Path:
    tmp.mkdir(parents=True, exist_ok=True)
    modes = (FW / "visual/lightshow_modes.h").read_text()
    utils = (FW / "visual/led_utilities.h").read_text()
    helpers = "\n".join([
        _function(utils, "inline void shift_leds_up(CRGB16* led_array, uint16_t offset)"),
        _function(utils, "inline void mirror_image_downwards(CRGB16* led_array)"),
        _function(modes, "inline uint16_t waveform_full_strip_position(float amp)"),
        _function(modes, "inline uint16_t waveform_upper_half_source_position(float amp)"),
        _function(modes, "inline void waveform_shift_upper_half_up(CRGB16* led_array, uint8_t steps)"),
    ])
    (tmp / "lightshow_modes.h").write_text(STUB_MODES.replace("@@PRODUCT_HELPERS@@", helpers))
    (tmp / "k1_vp_audio_access.h").write_text(STUB_ACCESS)
    (tmp / "Arduino.h").write_text("#pragma once\n#include <stdint.h>\n")     # FixedPoints asks for it
    # prepared-show level (visual/k1_prepared_level.h): no scenario runs a prepared show
    (tmp / "k1_prepared_level.h").write_text(
        "#pragma once\ninline bool k1_prepared_level_colour(const CRGB16&, float, CRGB16*) { return false; }\n")
    (tmp / "driver.cpp").write_text(DRIVER)
    exe = tmp / ("m18_on" if with_flag else "m18_off")
    cmd = [_compiler(), "-std=c++17", "-O1", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
           f"-I{tmp}", f"-I{FW / 'audio'}", f"-I{_fixedpoints_include()}",
           str(tmp / "driver.cpp"), str(SRC), "-o", str(exe)]
    if with_flag:
        cmd.insert(1, f"-D{FLAG}")
    subprocess.run(cmd, check=True)
    return exe


def run(exe: Path, name: str) -> np.ndarray:
    mirror, probe, steps = SCENARIOS[name]
    raw = subprocess.check_output([str(exe), str(FRAME_MS), str(mirror), str(probe), *steps])
    return np.frombuffer(raw, dtype="<u2").reshape(-1, PX, 3)


def digest(frames: np.ndarray) -> str:
    return hashlib.sha256(frames.tobytes()).hexdigest()


def outboard_lit(frames: np.ndarray, source_px: int) -> np.ndarray:
    """Per frame: how many LEDs beyond the source pixel, towards the end of the strip, are lit."""
    lum = frames.max(axis=2)
    return (lum[:, source_px + 1:] > 256).sum(axis=1)       # above one 8-bit step


@pytest.fixture(scope="module")
def exes(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("m18")
    return {False: build(tmp, False), True: build(tmp, True)}


def test_source_has_the_flag():
    assert FLAG in SRC.read_text(), f"{SRC.name} has no {FLAG} branch: the scroll still halts on the raw silence flag"


# source pixel, and how many LEDs beyond it must be lit 2 s into the sound. The trail is short
# for a loud sound by design (the fade is 1 - 0.10 x peak per frame) and long for a quiet one.
TRAVEL = {"steady": (112, 10), "low": (82, 40), "unmirrored": (112, 10)}


@pytest.mark.parametrize("kind", sorted(TRAVEL))
def test_picture_travels_under_latched_silence_with_live_sound(exes, kind):
    source_px, need = TRAVEL[kind]
    frames = run(exes[True], f"latched_live_{kind}")
    lit = outboard_lit(frames, source_px)
    two_seconds_in = int((0.5 + 2.0) * 1000 / FRAME_MS)
    assert lit[two_seconds_in] >= need, (
        f"latched_live_{kind}: {int(lit[two_seconds_in])} LEDs lit beyond the source pixel 2 s into a live "
        f"sound with the silence flag latched; the picture is not travelling (the freeze)")


@pytest.mark.parametrize("kind", sorted(TRAVEL))
def test_latched_flag_with_live_sound_renders_like_flag_clear(exes, kind):
    """The whole rule in one comparison: a latched silence flag changes nothing while a live
    sound is present. Same sound, flag set against flag clear, every frame identical."""
    latched = run(exes[True], f"latched_live_{kind}")
    clear = run(exes[True], f"clear_live_{kind}")
    differing = int((latched != clear).any(axis=(1, 2)).sum())
    assert differing == 0, f"{kind}: {differing} of {len(clear)} frames differ between flag set and flag clear"


@pytest.mark.parametrize("name", ["latched_live_steady", "latched_live_low", "latched_live_unmirrored"])
def test_live_signal_is_lit_with_or_without_the_flag(exes, name):
    for flag in (False, True):
        frames = run(exes[flag], name)
        after = frames[int(1.0 * 1000 / FRAME_MS):]
        assert (after.max(axis=(1, 2)) > 256).all(), f"{name} flag={flag}: a live signal went dark under the latched flag"


def test_true_silence_still_drains_to_dark(exes):
    for flag in (False, True):
        frames = run(exes[flag], "true_silence_drains")
        half_second_after = int((1.0 + 0.5) * 1000 / FRAME_MS)
        assert frames[half_second_after:].max() == 0, f"flag={flag}: not dark 0.5 s into true silence"


@pytest.mark.parametrize("name", ["true_silence_drains", "not_silent", "probe_path", "clear_live_steady",
                                  "clear_live_low", "clear_live_unmirrored"])
def test_flag_changes_nothing_outside_the_freeze_state(exes, name):
    assert digest(run(exes[True], name)) == digest(run(exes[False], name)), (
        f"{name}: the flag changed frames in a state it must not touch")


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_without_the_flag_output_is_unchanged(exes, name):
    golden = json.loads(GOLDEN.read_text())
    assert digest(run(exes[False], name)) == golden["frames_sha256"][name], (
        f"{name}: a build without {FLAG} no longer renders the frames recorded before the fix")
