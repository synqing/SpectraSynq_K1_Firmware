#pragma once
// K1-FE-S31-Gx (REV G02) physical controls engine. Included by k1_fe_board.cpp, and by
// network/k1_fe_dashboard_fe.cpp for its absolute setters (Tab5 dashboard image
// k1_fe_s31_ws2812_enc8); state is C++17 inline, so both share one copy. Only for the bench images
// k1_fe_s31_ws2812* (K1_FE_S31_WS2812_V1). Runs in the main loop (the same place the BLE remote
// applies controls), never in the render task.
//
// Behaviour (Captain, 4 Dec 2026: single and double press only, holds only for resets; the
// thumb switch is the browser; every edge gets mode, palette and brightness):
//   Button 1 (top edge) / Button 3 (bottom edge):
//     1st press picks that edge's MODE, press again -> PALETTE, again -> BRIGHTNESS, again -> MODE.
//   Button 2 (colour modes, 5 Dec 2026: "assign the middle button to engage some of these modes"):
//     1st press picks EDGE COLOURS (EdgeMixer: off, analogous, complementary, split, veil,
//     triadic, tetradic), again -> AUTO COLOUR SHIFT (off, top, bottom, both), again -> AUTO-PILOT
//     (smart director: off, assist, auto), again -> EDGE COLOURS.
//   Thumb switch push = OK / DONE (Captain's pick A, 5 Dec 2026): with anything picked it ends the
//     pick. With nothing picked it picks SENSITIVITY (one microphone, shared); push again = done.
//   Thumb switch nudge left / right: previous / next (or less / more) of the pick, one step per
//     nudge. With nothing picked: previous / next SHOW (preset slot pair 2k = top, 2k+1 = bottom).
//   No timeout (Captain, 5 Dec 2026): a pick stays, and its marker stays on the light, until the
//   user changes it or pushes. No double presses: the Captain's real presses (G02 run6, 5 Dec 2026)
//   put an exit try at 405 ms and deliberate quick steps at 383 / 420 ms, so no time window can
//   tell them apart.
//   Buttons 1 + 3 held together 8 s: factory reset (the only hold).
// Mode steps go through the command-channel scene (both edges switch in the render task's next
// frame, no fade); the app/BLE path's fade-to-black dimmed the top edge ~0.3 s per step (G02
// render trace, 4 Dec 2026). Every press acts at once on press-down. Every event prints one
// [FECTRL] line. Harness: :fe_ctrl=b1|b2|b3|push|left|right|status injects one press through the
// same debounce path (bench image only).
#include <Arduino.h>
#include <driver/gpio.h>
#include <math.h>
#include <string.h>

#include "config_types.h"
#include "globals.h"
#include "Palettes.h"
#include "k1_command_channels.h"
#include "k1_control_facade.h"
#include "k1_edgemixer.h"
#include "k1_effect_queue.h"
#include "k1_mode_selection.h"
#include "k1_smart_director.h"
#include "k1_fe_controls_state.h"
#ifdef K1_FE_DASHBOARD_V1
#include "k1_look.h"
#include "k1_performance_streak.h"
#endif
extern void save_config_delayed();  // persistence/bridge_fs.h (sketch translation unit)

extern void factory_reset();  // persistence/bridge_fs.h (sketch translation unit)

namespace k1fc {

enum Input : uint8_t { IN_B1 = 0, IN_B2, IN_B3, IN_LEFT, IN_PUSH, IN_RIGHT, IN_COUNT };
static const char* const kName[IN_COUNT] = {"b1", "b2", "b3", "left", "push", "right"};
static const int kPin[IN_COUNT] = {K1_FE_USER1_N_PIN, K1_FE_USER2_N_PIN, K1_FE_USER3_N_PIN,
                                   K1_FE_NAV_LEFT_PIN, K1_FE_NAV_PRESS_PIN, K1_FE_NAV_RIGHT_PIN};
#ifndef K1_FE_CTRL_NUDGE_SWAP
#define K1_FE_CTRL_NUDGE_SWAP 0  // 1 = the lever's "next" is the other way (per enclosure)
#endif

static constexpr uint32_t kDebounceMs = 20;
static constexpr uint32_t kCueMs = 600;
static constexpr uint32_t kModeCacheMs = 200;  // scene publish lands on the next render frame
static constexpr uint32_t kResetHoldMs = 8000;
static constexpr uint32_t kSimPressMs = 60;

static constexpr float kBright[] = {0.05f, 0.08f, 0.12f, 0.18f, 0.25f, 0.35f, 0.50f, 0.65f, 0.80f, 1.00f};
static constexpr int kBrightN = sizeof(kBright) / sizeof(kBright[0]);
static constexpr float kSens[] = {0.43f, 0.60f, 0.85f, 1.20f, 1.70f, 2.40f, 3.39f, 4.79f, 6.77f, 9.55f, 13.5f};
static constexpr int kSensN = sizeof(kSens) / sizeof(kSens[0]);

struct State {
  int raw[IN_COUNT] = {1, 1, 1, 1, 1, 1};
  uint32_t raw_since[IN_COUNT] = {0};
  int stable[IN_COUNT] = {1, 1, 1, 1, 1, 1};
  uint32_t sim_until[IN_COUNT] = {0};
  uint8_t target = K1FC_NONE, setting = K1FC_MODE;
  uint32_t cue_until = 0;
  // Modes as last published through the scene channel (CONFIG catches up on the next frame).
  uint8_t pub_top_mode = 0, pub_bot_mode = 0;
  uint32_t pub_ms = 0;
  bool pub_valid = false;
  uint32_t reset_since = 0;
  bool reset_fired = false;
  bool reset_armed = false;
  int show = -1;  // last show applied (0..4), -1 = none yet
  bool inited = false;
  // Cost of handling one input edge in the main loop (incl. its serial prints), for the stall check.
  uint32_t ev_last_us = 0, ev_max_us = 0, ev_n = 0, ev_over_5ms = 0;
  // :fe_ctrl=later — a scripted press sequence that starts 20 s later (bench: lets the port be closed first).
  uint32_t later_at = 0;
  uint8_t later_step = 0;
};
inline State s;

// Target K1FC_BOTH is the middle button: the colour modes.
inline const char* target_name(uint8_t t) {
  static const char* const n[] = {"none", "top", "bottom", "colour-modes", "sensitivity"};
  return t < 5 ? n[t] : "?";
}
inline const char* setting_name(uint8_t v) {
  if (s.target == K1FC_BOTH) {
    static const char* const m[] = {"edge-colours", "auto-colour", "auto-pilot"};
    return v < 3 ? m[v] : "?";
  }
  static const char* const n[] = {"mode", "palette", "brightness"};
  return v < 3 ? n[v] : "?";
}

inline int nearest(const float* t, int n, float v) {
  int best = 0;
  float bd = 1e9f;
  for (int i = 0; i < n; i++) {
    const float d = fabsf(logf(t[i]) - logf(v > 1e-4f ? v : 1e-4f));
    if (d < bd) { bd = d; best = i; }
  }
  return best;
}
inline int clampi(int v, int lo, int hi) { return v < lo ? lo : (v > hi ? hi : v); }

inline uint8_t step_mode(uint8_t cur, int dir) {
  const int start = ((int)cur + dir + NUM_MODES) % NUM_MODES;
  return light_mode_next_enabled((uint8_t)start, dir);
}
inline uint8_t step_palette(uint8_t cur, int dir) {
  return (uint8_t)(((int)cur + dir + gGradientPaletteCount) % gGradientPaletteCount);
}
inline bool pub_fresh() { return s.pub_valid && (millis() - s.pub_ms) < kModeCacheMs; }
// The primary edge's mode as SHOWN. With auto-pilot on, the render task shows the director's
// resolved mode, not CONFIG.LIGHTSHOW_MODE, so a step starts from what is on screen (review item 2).
inline uint8_t primary_mode_now() {
  if (pub_fresh()) return K1_FE_CTRL_TOP_IS_PRIMARY ? s.pub_top_mode : s.pub_bot_mode;
  const int32_t pending = k1_mode_request_peek();
  if (pending >= 0) return (uint8_t)pending;
  if (k1_smart_director_config().enabled) return k1_mode_selection_read_state().applied_mode;
  return (uint8_t)CONFIG.LIGHTSHOW_MODE;
}
inline uint8_t secondary_mode_now() {
  if (pub_fresh()) return K1_FE_CTRL_TOP_IS_PRIMARY ? s.pub_bot_mode : s.pub_top_mode;
  return SECONDARY_LIGHTSHOW_MODE;
}
// Instant mode switch for both edges in the render task's next frame (no fade): the
// command-channel scene, which the render task applies at frame start (sketch, K1_COMMAND_CHANNELS_V1).
// Only a MODE step marks manual control (it takes the top edge back from auto-pilot, as the app's
// mode control does); other settings never touch the director (review item 2).
inline void publish_modes(uint8_t primary_mode, uint8_t secondary_mode, bool primary_changed) {
  if (k1_mode_request_peek() != K1_MODE_REQUEST_NONE) k1_mode_request_cancel();  // no stale fade
  if (!primary_changed) ENABLE_SECONDARY_LEDS = true;  // a bottom-mode step shows the bottom edge
  k1_cmd_publish_dual_scene(primary_mode, secondary_mode, 0);
  if (primary_changed) {
    k1_smart_director_mark_manual_control(millis(), K1_MANUAL_REASON_SERIAL_COMMAND);
    save_config_delayed();  // CONFIG holds only the primary mode (review item 10)
  }
  s.pub_top_mode = K1_FE_CTRL_TOP_IS_PRIMARY ? primary_mode : secondary_mode;
  s.pub_bot_mode = K1_FE_CTRL_TOP_IS_PRIMARY ? secondary_mode : primary_mode;
  s.pub_ms = millis();
  s.pub_valid = true;
}

// Direct setters for everything except mode: the same fields the app's control path writes, minus
// its "manual control" mark, which made auto-pilot snap the top edge to its saved mode on every
// palette/brightness/sensitivity nudge (review item 2). CONFIG fields are saved; SECONDARY_* are
// RAM only, exactly as the app path does today (review item 4, unchanged here).
inline void set_palette(bool primary, uint8_t p) {
  if (primary) { CONFIG.PALETTE_INDEX = p; CONFIG.PALETTE_MODE_ENABLED = true; save_config_delayed(); }
  else { SECONDARY_PALETTE_INDEX = p; SECONDARY_PALETTE_MODE_ENABLED = true; }
}
inline void set_photons(bool primary, float v) {
  if (primary) { CONFIG.PHOTONS = v; save_config_delayed(); }
  else { SECONDARY_PHOTONS = v; }
}
inline void set_auto_colour(bool primary, bool on) {
  if (primary) { CONFIG.AUTO_COLOR_SHIFT = on; save_config_delayed(); }
  else { SECONDARY_AUTO_COLOR_SHIFT = on; }
}

static const char* const kEdgeCol[] = {"off", "analogous", "complementary", "split", "veil", "triadic", "tetradic"};
static constexpr int kEdgeColN = 7;
static const char* const kPilot[] = {"off", "assist", "auto"};
static constexpr int kPilotN = 3;
static const char* const kAutoCol[] = {"off", "top", "bottom", "both"};

// Values per edge, in "top"/"bottom" terms (top = primary unless swapped).
inline bool top_is_primary() { return K1_FE_CTRL_TOP_IS_PRIMARY != 0; }
inline uint8_t edge_mode(bool top) { return (top == top_is_primary()) ? primary_mode_now() : secondary_mode_now(); }
inline uint8_t edge_palette(bool top) { return (top == top_is_primary()) ? CONFIG.PALETTE_INDEX : SECONDARY_PALETTE_INDEX; }
inline float edge_photons(bool top) { return (top == top_is_primary()) ? CONFIG.PHOTONS : SECONDARY_PHOTONS; }

// Current option of each colour mode (shared by the nudge and the indicator).
inline int edge_colours_cur() {
  const K1EdgeMixerConfig ec = k1_edgemixer_config();
  const int cur = ec.enabled ? (int)ec.mode : 0;
  return (cur < 0 || cur >= kEdgeColN) ? 0 : cur;
}
inline int auto_colour_cur() {  // 0 off, 1 top, 2 bottom, 3 both
  const bool t = (top_is_primary() ? CONFIG.AUTO_COLOR_SHIFT : SECONDARY_AUTO_COLOR_SHIFT) != 0;
  const bool b = (top_is_primary() ? SECONDARY_AUTO_COLOR_SHIFT : CONFIG.AUTO_COLOR_SHIFT) != 0;
  return (t ? 1 : 0) + (b ? 2 : 0);
}
inline int pilot_cur() {
  // Director on with neither assist nor autonomy switches nothing, so it counts as off (review item 11).
  const K1SmartDirectorConfig sd = k1_smart_director_config();
  return !sd.enabled ? 0 : (sd.director_autonomy_enabled ? 2 : (sd.assist_switching_enabled ? 1 : 0));
}

// Absolute setters: the one side-effect path for the physical controls (nudge_pick below) and the
// Tab5 BLE dashboard (network/k1_fe_dashboard_fe.cpp, image k1_fe_s31_ws2812_enc8).
// Each setter range-checks its own input: the BLE dashboard is an external caller (controls lane
// review, 5 Dec 2026). Main loop only, like every k1fc entry point.
inline void apply_sensitivity(float v) {
  if (!isfinite(v)) return;
  v = v < kSens[0] ? kSens[0] : (v > kSens[kSensN - 1] ? kSens[kSensN - 1] : v);
  CONFIG.SENSITIVITY = v;
  save_config_delayed();
}
inline void apply_edge_colours(int i) {  // 0 off, 1..6 EdgeMixer modes
  i = clampi(i, 0, kEdgeColN - 1);
  const K1EdgeMixerConfig ec = k1_edgemixer_config();
  K1EdgeMixerConfig next = ec;  // one config write, so no frame sees a half-applied state
  next.mode = (K1EdgeMixerMode)i;
  next.enabled = i != 0;
  // A strength of 0 makes every edge-colour mode look like "off" (e.g. after an app scene
  // "off"); give it the firmware's own scene value 0.35 so the step is visible.
  if (i != 0 && next.strength < 0.05f) next.strength = 0.35f;
  k1_edgemixer_set_config(next);
}
inline void apply_auto_colour(int i) {  // 0 off, 1 top, 2 bottom, 3 both
  i &= 3;
  set_auto_colour(top_is_primary(), (i & 1) != 0);   // top edge
  set_auto_colour(!top_is_primary(), (i & 2) != 0);  // bottom edge
}
// Auto-pilot (smart director). NOT scene.smart: those presets also reset the edge colours
// (scene "off" sets edge mode off, strength 0; G02 run3, 5 Dec 2026).
inline void apply_pilot(int i) {  // 0 off, 1 assist, 2 auto
  i = clampi(i, 0, kPilotN - 1);
  const K1SmartDirectorConfig sd = k1_smart_director_config();
  K1SmartDirectorConfig next = sd;  // one config write (review item 12)
  next.enabled = i > 0;
  next.assist_switching_enabled = i > 0;
  next.director_autonomy_enabled = i == 2;
  k1_smart_director_set_config(next);
}
inline void apply_mode(bool top, uint8_t m) {  // instant, through the command-channel scene
  if (m >= NUM_MODES || !light_mode_is_enabled(m)) return;
  const bool prim = (top == top_is_primary());
  publish_modes(prim ? m : primary_mode_now(), prim ? secondary_mode_now() : m, prim);
}

inline void nudge_pick(int dir) {
  char out[96] = {0};
  if (s.target == K1FC_SENS) {
    const int i = clampi(nearest(kSens, kSensN, CONFIG.SENSITIVITY) + dir, 0, kSensN - 1);
    apply_sensitivity(kSens[i]);
    snprintf(out, sizeof(out), "sensitivity=%.2f step=%d/%d", (double)kSens[i], i + 1, kSensN);
  } else if (s.target == K1FC_BOTH) {  // middle button: colour modes
    if (s.setting == 0) {  // edge colours (EdgeMixer)
      const int cur = edge_colours_cur();
      const int i = (cur + dir + kEdgeColN) % kEdgeColN;
      apply_edge_colours(i);
      snprintf(out, sizeof(out), "edge-colours=%s (%d/%d) strength=%.2f", kEdgeCol[i], i + 1, kEdgeColN,
               (double)k1_edgemixer_config().strength);
    } else if (s.setting == 1) {  // auto colour shift: off, top, bottom, both
      const int cur = auto_colour_cur();
      const int i = (cur + dir + 4) % 4;
      apply_auto_colour(i);
      snprintf(out, sizeof(out), "auto-colour=%s", kAutoCol[i]);
    } else {  // auto-pilot
      const int cur = pilot_cur();
      const int i = (cur + dir + kPilotN) % kPilotN;
      apply_pilot(i);
      snprintf(out, sizeof(out), "auto-pilot=%s (was %s)", kPilot[i], kPilot[cur]);
    }
  } else if (s.setting == K1FC_MODE) {
    const bool top = s.target == K1FC_TOP;
    const uint8_t m = step_mode(edge_mode(top), dir);
    apply_mode(top, m);
    snprintf(out, sizeof(out), "mode %s=%u (instant)", top ? "top" : "bottom", m);
  } else if (s.setting == K1FC_PALETTE) {
    const bool top = s.target == K1FC_TOP;
    const uint8_t p = step_palette(edge_palette(top), dir);
    set_palette(top == top_is_primary(), p);
    snprintf(out, sizeof(out), "palette %s=%u", top ? "top" : "bottom", p);
  } else {  // brightness
    const bool top = s.target == K1FC_TOP;
    const int i = clampi(nearest(kBright, kBrightN, edge_photons(top)) + dir, 0, kBrightN - 1);
    set_photons(top == top_is_primary(), kBright[i]);
    snprintf(out, sizeof(out), "brightness %s=%.2f step=%d/%d", top ? "top" : "bottom", (double)kBright[i], i + 1, kBrightN);
  }
  USBSerial.printf("[FECTRL] nudge %s pick=%s/%s -> %s\n", dir > 0 ? "next" : "prev", target_name(s.target),
                   setting_name(s.setting), out);
}

#ifdef K1_FE_DASHBOARD_V1
inline K1PairExtras capture_pair_extras() {
  const auto e = k1_edgemixer_config();
  return {e.strength, VP_WAVEFORM_SHIFT_RATE, CONFIG.SQUARE_ITER, SECONDARY_SQUARE_ITER,
          k1_look_slot, k1_look_slot_sec, k1_streak_length(), static_cast<uint8_t>(ENABLE_SECONDARY_LEDS),
          static_cast<uint8_t>(e.enabled), static_cast<uint8_t>(e.mode), e.spreadDegrees,
          static_cast<uint8_t>(e.rotationSpace),static_cast<uint8_t>(e.spatialUniform),
          static_cast<uint8_t>(e.dualEdge)};
}
inline void restore_pair_extras(const K1PairExtras& x) {
  K1EdgeMixerConfig e{};
  e.enabled = x.mixer_on; e.mode = static_cast<K1EdgeMixerMode>(x.mixer_mode);
  e.strength=x.blend; e.spreadDegrees=x.spread;
  e.rotationSpace=static_cast<K1EdgeMixerRotationSpace>(x.rotation);
  e.spatialUniform=x.uniform; e.dualEdge=static_cast<K1EdgeMixerDualEdge>(x.dual);
  k1_edgemixer_set_config(e);
  VP_WAVEFORM_SHIFT_RATE=x.wave_speed;
  k1_set_streak_length(x.streak);
  k1_look_publish(x.top_look); k1_look_publish_sec(x.bottom_look);
  CONFIG.LOOK=x.top_look; CONFIG.SECONDARY_LOOK=x.bottom_look;
  CONFIG.SQUARE_ITER=x.top_contrast; SECONDARY_SQUARE_ITER=x.bottom_contrast;
  ENABLE_SECONDARY_LEDS=x.secondary_on;
}
#endif
// Main-loop owned. The metadata travels with the channel-commit sequence. A
// superseding render request discards it before it changes any shared control.
inline uint32_t pair_seq = 0;
inline unsigned pair_number = 0;
#ifdef K1_FE_DASHBOARD_V1
inline bool pair_has_extras = false;
inline K1PairExtras pair_extras{};
#endif
inline void finish_pair() {
  if (!pair_seq) return;
  const int result = k1_queue_pair_result(pair_seq);
  if (!result) return;
  pair_seq = 0;
  if (result < 0) return;
#ifdef K1_FE_DASHBOARD_V1
  if (pair_has_extras) restore_pair_extras(pair_extras);
#endif
  s.show = static_cast<int>(pair_number);
}
inline uint32_t recall_show(unsigned pair, uint32_t now) {
  finish_pair();
  if (pair_seq || pair >= K1_PRESET_SLOT_COUNT / 2 || k1_queue_any_armed() || k1_queue_commit_pending()) return false;
  K1ChannelPreset top{}, bottom{};
  if (!k1_preset_slot_get(2*pair, &top) || !k1_preset_slot_get(2*pair+1, &bottom)) return false;
  const uint32_t seq = k1_queue_request_pair(top_is_primary()?top:bottom,top_is_primary()?bottom:top,now);
  if (!seq) return 0;
#ifdef K1_FE_DASHBOARD_V1
  pair_has_extras = k1_preset_pair_extras(pair, &pair_extras);
#endif
  pair_number = pair;
  pair_seq = seq;
  return seq;
}

// Shows: preset slot pairs (2k = top, 2k+1 = bottom). Which shows ship is the Captain's pick;
// none are compiled in. With no complete pair saved, the nudge gives the "nothing to step" cue.
inline void nudge_show(int dir, uint32_t now) {
  int valid[K1_PRESET_SLOT_COUNT / 2];
  int n = 0;
  const int mask = k1_preset_pair_mask();
  for (int k = 0; mask >= 0 && k < K1_PRESET_SLOT_COUNT / 2; ++k)
    if (mask & (1u << k)) valid[n++] = k;
  if (n == 0) {
    s.cue_until = now + kCueMs;
    USBSerial.println("[FECTRL] nudge show: no shows saved (slot pairs 0+1 .. 8+9 empty) -> cue only");
    return;
  }
  int pos = -1;
  for (int i = 0; i < n; i++) if (valid[i] == s.show) pos = i;
  pos = (pos < 0) ? (dir > 0 ? 0 : n - 1) : (pos + dir + n) % n;
  const int k = valid[pos];
  const bool ok = recall_show(k, now);
  USBSerial.printf("[FECTRL] nudge %s show=%d/%d (slots %d+%d) commit=%d\n", dir > 0 ? "next" : "prev", pos + 1, n,
                   2 * k, 2 * k + 1, ok ? 1 : 0);
}

// Publish the pick and the value its indicator shows (system/k1_fe_controls_state.h) as one word.
inline void publish(uint32_t now) {
  // Deadlines are 0 when unused; compare only when set and clear them once passed, so a
  // millis() value past 2^31 (about 24.9 days) never reads as "still running" (review item 1).
  if (s.cue_until != 0 && (int32_t)(s.cue_until - now) <= 0) s.cue_until = 0;
  const bool cue = s.cue_until != 0;
  if (s.target == K1FC_NONE) {
    k1_fe_ctrl_word.store(cue ? k1_fe_ctrl_pack(K1FC_NONE, 0, 0, 0, true) : 0u, std::memory_order_release);
    return;
  }
  int value = 0, count = 0;
  if (s.target == K1FC_SENS) {
    value = nearest(kSens, kSensN, CONFIG.SENSITIVITY);
    count = kSensN;
  } else if (s.target == K1FC_BOTH) {
    if (s.setting == 0) { value = edge_colours_cur(); count = kEdgeColN; }
    else if (s.setting == 1) { value = auto_colour_cur(); count = 4; }
    else { value = pilot_cur(); count = kPilotN; }
  } else {
    const bool top = s.target == K1FC_TOP;
    if (s.setting == K1FC_MODE) {  // position among the enabled modes
      const uint8_t m = edge_mode(top);
      for (int k = 0; k < NUM_MODES; k++) {
        if (!light_mode_is_enabled((uint8_t)k)) continue;
        if (k == m) value = count;
        count++;
      }
    } else if (s.setting == K1FC_PALETTE) {
      value = edge_palette(top);
    } else {
      value = nearest(kBright, kBrightN, edge_photons(top));
      count = kBrightN;
    }
  }
  k1_fe_ctrl_word.store(k1_fe_ctrl_pack(s.target, s.setting, (uint8_t)value, (uint8_t)count, cue),
                        std::memory_order_release);
}

inline void on_press(int in, uint32_t now) {
  if (in == IN_B1 || in == IN_B2 || in == IN_B3) {
    const uint8_t t = in == IN_B1 ? K1FC_TOP : (in == IN_B3 ? K1FC_BOTTOM : K1FC_BOTH);
    const bool active = s.target == t;  // no timeout: a pick stays until changed
    s.target = t;
    s.setting = active ? (uint8_t)((s.setting + 1) % 3) : (uint8_t)0;
    USBSerial.printf("[FECTRL] press %s -> pick=%s/%s\n", kName[in], target_name(s.target), setting_name(s.setting));
  } else if (in == IN_PUSH && s.target != K1FC_NONE) {  // OK / done: ends any pick, changes nothing
    USBSerial.printf("[FECTRL] press push -> done, pick %s/%s ended\n", target_name(s.target), setting_name(s.setting));
    s.target = K1FC_NONE;
    s.setting = K1FC_MODE;
  } else if (in == IN_PUSH) {
    s.target = K1FC_SENS;
    s.setting = 0;
    USBSerial.printf("[FECTRL] press push -> pick=sensitivity (%.2f)\n", (double)CONFIG.SENSITIVITY);
  } else {
    int dir = (in == IN_RIGHT) ? 1 : -1;
    if (K1_FE_CTRL_NUDGE_SWAP) dir = -dir;
    if (s.target != K1FC_NONE) {
      nudge_pick(dir);
    } else {
      nudge_show(dir, now);
    }
  }
}

inline void poll(uint32_t now) {
  finish_pair();
  if (!s.inited) {
    for (int i = 0; i < IN_COUNT; i++) {
      if (kPin[i] >= 0) {
        s.raw[i] = s.stable[i] = gpio_get_level((gpio_num_t)kPin[i]);
      }
      s.raw_since[i] = now;
    }
    s.inited = true;
  }
  if (s.later_at != 0 && (int32_t)(now - s.later_at) >= 0) {  // b3, right x3, left x3, one per second
    static const uint8_t seq[] = {IN_B3, IN_RIGHT, IN_RIGHT, IN_RIGHT, IN_LEFT, IN_LEFT, IN_LEFT};
    s.sim_until[seq[s.later_step]] = now + kSimPressMs;
    s.later_step++;
    s.later_at = (s.later_step < sizeof(seq)) ? now + 1000u : 0u;
  }
  for (int i = 0; i < IN_COUNT; i++) {
    if (kPin[i] < 0) continue;
    int level = gpio_get_level((gpio_num_t)kPin[i]);
    if (s.sim_until[i] != 0) {  // 0 = no injected press (review item 1: no wrap after 24.9 days)
      if ((int32_t)(s.sim_until[i] - now) > 0) level = 0;
      else s.sim_until[i] = 0;
    }
    if (level != s.raw[i]) {
      s.raw[i] = level;
      s.raw_since[i] = now;
    }
    if (level != s.stable[i] && (now - s.raw_since[i]) >= kDebounceMs) {
      const uint32_t t0 = micros();
      s.stable[i] = level;
      USBSerial.printf("[FECTRL] %s=%d gpio=%d%s\n", kName[i], level, kPin[i], level == 0 ? " pressed" : "");
      const bool both_outer = s.stable[IN_B1] == 0 && s.stable[IN_B3] == 0;
      if (level == 0 && !both_outer) on_press(i, now);
      s.ev_last_us = micros() - t0;
      if (s.ev_last_us > s.ev_max_us) s.ev_max_us = s.ev_last_us;
      if (s.ev_last_us > 5000u) s.ev_over_5ms++;
      s.ev_n++;
    }
  }
  // The only hold: buttons 1 + 3 together for 8 s. Armed only after both have been seen released
  // since boot, so buttons held or stuck at power-up cannot reset the lamp in a loop (review item 14).
  if (s.stable[IN_B1] == 1 && s.stable[IN_B3] == 1) s.reset_armed = true;
  if (s.reset_armed && s.stable[IN_B1] == 0 && s.stable[IN_B3] == 0 && s.stable[IN_B2] == 1 && s.stable[IN_PUSH] == 1) {
    if (s.reset_since == 0) {
      s.reset_since = now ? now : 1;
      USBSerial.println("[FECTRL] reset hold started (buttons 1+3); release to cancel");
    } else if (!s.reset_fired && now - s.reset_since >= kResetHoldMs) {
      s.reset_fired = true;
      USBSerial.println("[FECTRL] reset hold 8 s reached -> factory_reset()");
      factory_reset();
    }
  } else if (s.reset_since != 0) {
    if (!s.reset_fired) USBSerial.printf("[FECTRL] reset hold cancelled after %lu ms\n", (unsigned long)(now - s.reset_since));
    s.reset_since = 0;
    s.reset_fired = false;
  }
  publish(now);
}

// :fe_ctrl=b1|b2|b3|push|left|right|status  (bench image only)
inline bool dispatch(const char* command_type, char* data) {
  if (strcmp(command_type, "fe_ctrl") != 0) return false;
  const uint32_t now = millis();
  if (strcmp(data, "status") == 0 || data[0] == 0) {
    const K1EdgeMixerConfig ec = k1_edgemixer_config();
    K1WirelessControlState st = {};
    k1_control_snapshot(&st);
    USBSerial.printf("[FECTRL] status pick=%s/%s top: mode=%u pal=%u bright=%.2f auto=%d  bottom: mode=%u pal=%u "
                     "bright=%.2f auto=%d  sens=%.2f edge=%s/%d pilot=%s word=0x%08lx\n",
                     target_name(s.target), setting_name(s.setting), edge_mode(true), edge_palette(true),
                     (double)edge_photons(true), (top_is_primary() ? CONFIG.AUTO_COLOR_SHIFT : SECONDARY_AUTO_COLOR_SHIFT) ? 1 : 0,
                     edge_mode(false), edge_palette(false), (double)edge_photons(false),
                     (top_is_primary() ? SECONDARY_AUTO_COLOR_SHIFT : CONFIG.AUTO_COLOR_SHIFT) ? 1 : 0,
                     (double)CONFIG.SENSITIVITY, ((int)ec.mode < kEdgeColN) ? kEdgeCol[(int)ec.mode] : "?",
                     ec.enabled ? 1 : 0, st.scene_smart, (unsigned long)k1_fe_ctrl_word.load());
    USBSerial.printf("[FECTRL] cost events=%lu last_us=%lu max_us=%lu over_5ms=%lu\n", (unsigned long)s.ev_n,
                     (unsigned long)s.ev_last_us, (unsigned long)s.ev_max_us, (unsigned long)s.ev_over_5ms);
    return true;
  }
  // Every setting any control could touch, one key=value per field, for before/after diffs
  // (a test fails on any change outside the picked field).
  if (strcmp(data, "state") == 0) {
    const K1EdgeMixerConfig ec = k1_edgemixer_config();
    const K1SmartDirectorConfig sd = k1_smart_director_config();
    const K1ModeSelectionState ms = k1_mode_selection_read_state();
    USBSerial.printf("[FESTATE] p_mode=%u p_applied=%u p_pal=%u p_palmode=%d p_photons=%.3f p_auto=%d "
                     "s_mode=%u s_pal=%u s_palmode=%d s_photons=%.3f s_auto=%d s_enabled=%d "
                     "sens=%.3f edge_mode=%u edge_en=%d edge_str=%.3f dir_en=%d dir_assist=%d dir_auto=%d "
                     "master=%.3f save_pending=%d fade=%d\n",
                     (unsigned)CONFIG.LIGHTSHOW_MODE, (unsigned)ms.applied_mode, (unsigned)CONFIG.PALETTE_INDEX,
                     CONFIG.PALETTE_MODE_ENABLED ? 1 : 0, (double)CONFIG.PHOTONS, CONFIG.AUTO_COLOR_SHIFT ? 1 : 0,
                     (unsigned)SECONDARY_LIGHTSHOW_MODE, (unsigned)SECONDARY_PALETTE_INDEX,
                     SECONDARY_PALETTE_MODE_ENABLED ? 1 : 0, (double)SECONDARY_PHOTONS, SECONDARY_AUTO_COLOR_SHIFT ? 1 : 0,
                     ENABLE_SECONDARY_LEDS ? 1 : 0, (double)CONFIG.SENSITIVITY, (unsigned)ec.mode, ec.enabled ? 1 : 0,
                     (double)ec.strength, sd.enabled ? 1 : 0, sd.assist_switching_enabled ? 1 : 0,
                     sd.director_autonomy_enabled ? 1 : 0, (double)MASTER_BRIGHTNESS, settings_updated ? 1 : 0,
                     mode_transition_queued ? 1 : 0);
    return true;
  }
  if (strcmp(data, "later") == 0) {
    s.later_at = now + 20000u;
    s.later_step = 0;
    USBSerial.println("[FECTRL] later: b3, right x3, left x3 start in 20 s (one per second)");
    return true;
  }
  if (strcmp(data, "cost_reset") == 0) {
    s.ev_n = s.ev_max_us = s.ev_last_us = s.ev_over_5ms = 0;
    USBSerial.println("[FECTRL] cost counters reset");
    return true;
  }
  for (int i = 0; i < IN_COUNT; i++) {
    if (strcmp(data, kName[i]) == 0) {
      s.sim_until[i] = now + kSimPressMs;
      USBSerial.printf("[FECTRL] sim press %s (%lu ms, same debounce path)\n", kName[i], (unsigned long)kSimPressMs);
      return true;
    }
  }
  USBSerial.println("[FECTRL] usage: fe_ctrl=b1|b2|b3|push|left|right|status");
  return true;
}

}  // namespace k1fc
