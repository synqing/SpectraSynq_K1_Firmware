---
abstract: "Read-only source audit (23 Nov 2026) of where the K1 visual-pipeline controls are written, saved, restored, overridden and read on the per-frame render path, for the S31-Zero bench image k1_s31_zero_bench_trace2. Ranked defects with device tests that use the two-edge render trace."
---

# Visual-pipeline control map: k1_s31_zero_bench_trace2

Read-only audit. No source was edited, built, flashed or opened on a serial port.

## Plain-English summary

Most of the controls do reach the code that draws the lights. The trouble is what happens on the way there and after a restart:

1. **The edge colour modes are mostly invisible while palette mode is on, and palette mode is forced on.** With a palette active, analogous, complementary, split, triadic and tetradic stop rotating hue. Each one shifts the pixel to another position in the same palette. On the boot palette (40, blue to violet with one gold accent) the lower edge stays blue in all five modes. On the upper edge, four of the five give the same gold flip.
2. **Two edge commands silently leave the mixer switched off.** `edge_mode=analogous` does not switch the mixer back on after `edge_mode=off`. After `smart_scene=off` or `assist`, the strength stays at 0, so every later edge change has no effect.
3. **A restart throws settings away in a fixed order.** Saved settings load first. The boot palette lock then forces palette mode on. Last, the saved show file (`save_show`) overwrites palette mode, palette index and every other channel setting with whatever it held when it was saved. Edge settings and all secondary settings survive a restart only through `save_show`. The registry notes that opening the port resets this chip.
4. **Prism count does nothing on this image.** A hidden switch, `VP_FIX_PRISM_DEFAULT_OFF`, is on by default, is never saved, and blocks prism in all four places it is drawn.
5. **The serial receiver can stop obeying.** The hotkey `P` (mood down) is always swallowed, because `P` is the first byte of a prepared-show frame. Typing `P`, `R` and then a third key within 200 ms, or sending any byte that is not text, locks out every `:` command and hotkey until `:prsm_exit` is sent.
6. **Some controls never reach the lower edge.** `square_iter`, the chroma "force hue" decision and the mood smoothing always use the upper-edge (primary) values. Secondary base coat and the secondary warm filter are switched off by `VP_FIX_SECONDARY_CLEAN`.
7. **`chroma` does nothing while palette mode is on.** The palette colour function takes it as an argument and never reads it.

I could not trace these, and none were proved on the device:
- The exact settings in the unit's saved show file, which I did not read.
- Which modes the bench is running now.
- How the edge modes look at real strength once the centre mask is applied. My palette arithmetic is a model of the code, not a capture.

---

## 0. Build gate resolution (FACT)

The S31 image is built by `targets/esp32s31/build.sh`, not PlatformIO. That script reads the env's flags from `platformio.ini` through `targets/esp32s31/tools/k1_pio_profile.py`. The resolved list sits in `targets/esp32s31/build/k1_s31_zero_bench_trace2/k1_profile.cmake`. Its `K1_BUILD_EPOCH=1795389791` matches the registry row for the flashed image (`docs/hardware/device-build-registry.md:222`). `CMakeLists.txt` adds `-DK1_PLATFORM_S31`.

`git diff --stat c011fe26 HEAD -- SPECTRASYNQ_K1_FIRMWARE platformio.ini targets` is empty, and `git status` shows no changes under the firmware tree. **The audited source is the flashed source.**

**Defined:** `K1_HARDWARE`, `K1_EDGE_PALETTE_HONOUR_V1`, `K1_PALETTE_VIBRANCY_V1`, `K1_VIVID_PRECOMP_V1`, `K1_FE_BOARD_V1`, `K1_FE_BLOOM_PITCH_PULSE`, `K1_FE_BENCH_B489_V1`, `K1_BENCH_REFERENCE_PINMAP`, `K1_LOOK_LIB_WS2812_V1`, `K1_COLOUR_LAB_V1`, `K1_RENDER_TRACE_V1`, `K1_RTRACE_DUAL_WS2812_V1`, `K1_S31_ZERO_BENCH_EDGE_V1`, `K1_COMMAND_CHANNELS_V1`, `K1_AUDIO_FRAME_V1`, `K1_DROP_CUT_V1`, `K1_BOOTLOOP_GUARD_V1`, `K1_WFHYB_M32_VARIANTS_V1`, `K1_RMT_ALLOC_ON_VP_CORE_V1=1` and `K1_PLATFORM_S31`. Header-defined: `K1_AFE2_V1=1` (`audio/k1_afe2.h:52`), `PHOTONS_CURVE_MODE=0`, i.e. photons squared (`system/constants.h:763`), `ENABLE_VPAB_PROBE=0` (`constants.h:185`), `ENABLE_FASTLED_DITHER=0` (`constants.h:686`), `ENABLE_AMBIENT_FLOOR=0` (`constants.h:785`), and `K1_HAS_ROTATE8=0` because `K1_HARDWARE` is defined (`constants.h:209-214`).

**Not defined:** `K1_STM` (no STM edge modes; modes stop at 6), `K1_EFFECT_FRAMEWORK_V1` and `K1_EFFECT_REGISTRY_V1` (legacy dispatch), `K1_WS2816_LEVER2_V1`, `K1_LOOK_LIB_V1` and `K1_FE_BOARD_GX` (all removed by `build_unflags` in `k1_fe_bench_b489`), `K1_B489_WS2816_V1`, `K1_TUNABLE_REGISTRY_V1` (no `:tune`), `K1_FALLBACK_HELD_U_V1`, `K1_INCANDESCENT_OUTPUT_V1`, `K1_PALETTE_BRIGHT_EXCURSION_V1`, `K1_PALETTE_ENERGY_EXCURSION_V1`, `K1_HUE_DRIVE_EQ_V1`, `K1_BLE_REMOTED` and `K1_WIRELESS_ENABLED`. No `network/` source is compiled.

**Consequences:**
- The Lever-2 / WS2816 packing blocks in `show_leds()` (`visual/led_utilities.h:1322-1511`) and `show_secondary_leds()` (`3203-3272`) are **not compiled**. The single-wire 8-bit path runs.
- `control/k1_control_facade.cpp` is compiled, but its only callers (`network/k1_wireless.cpp:930`, `network/ble_remoted_central.cpp:1008`) are not. Its control handlers (`primary.palette_mode`, `edge.mode` and the rest) are **unreachable** in this image.
- Encoders (`persistence/encoders.h`) are compiled out (`K1_HAS_ROTATE8=0`).

## 1. Render path (one frame, Core 1, `led_thread`, `SPECTRASYNQ_K1_FIRMWARE.ino:1480`)

```
[Core 0 loop()]  check_knobs() .ino:992 -> knobs.h:58-64 derives chroma_val / chromatic_mode from CONFIG.CHROMA (PRIMARY only)
                 + MOOD smoothing (global)    serial parse -> handlers write CONFIG / SECONDARY_* / edge config
[Core 1 frame]
 1 k1_audio_frame_acquire -> k1_vp_bundle_begin_frame                .ino:1565-1589   (audio snapshot for this frame)
 2 command-channel scene: SECONDARY_LIGHTSHOW_MODE / CONFIG.LIGHTSHOW_MODE  .ino:1590-1604
 3 run_transition_fade (mode/noise)                                   .ino:1675-1677
 4 k1_effect_queue_frame_tick: lands committed 15-field presets       .ino:1683  (control/k1_effect_queue.cpp:294, 206)
 5 prepared-show check: if active, chromagram zeroed                  .ino:1693-1703
 6 PRIMARY: vpab_edge_base_config = k1_edgemixer_config() (snapshot)  .ino:1735
            build_primary_render_params (render_params.cpp:11) -> smart director / hooks scale it (.ino:1785-1787)
            push -> dispatch_legacy_lightshow(mode) (.ino:296) -> effect writes leds_16 -> pop
            prism (primary)      .ino:1812-1818  [gated: !VP_FIX_PRISM_DEFAULT_OFF && PRISM>0 && !bloom_motion.active]
            queue x-fade overlay .ino:1822 ; bulb cover .ino:1824
 7 SECONDARY (only if ENABLE_SECONDARY_LEDS) .ino:1837
            snapshot primary leds_16 -> build_secondary_render_params (render_params.cpp:42) -> push
            dispatch effect -> prism (secondary) .ino:1875-1881 -> x-fade .ino:1885
            store -> leds_16_secondary ; EdgeMixer k1_edgemixer_apply(secondary) .ino:1891-1896 ; clip
            pop, restore primary leds_16                                 .ino:1900-1905
            EdgeMixer k1_edgemixer_apply_primary(leds_16) if dual!=ONE_SIDED .ino:1925-1931
 8 show_leds() led_utilities.h:1172
      primary  : apply_brightness (CONFIG.PHOTONS^2 * silence * drop-cut * queue * AFE2) :585
                 incandescent filter (CONFIG) :1222-1233 ; base coat (CONFIG.BASE_COAT && INTENSITY>0) :1235-1276
                 vivid precomp + clip :1279-1280 ; scale_to_strip :1299 (:1151) ; colour lab :1302
      secondary: show_secondary_leds :1319 -> vivid+clip, scale, apply_brightness_secondary (SECONDARY_PHOTONS) :3196
                 incandescent (VP_FIX_SECONDARY_CLEAN) -> quantize_color_secondary (look, gamma) :3314
                 base coat (SECONDARY_BASE_COAT && !VP_FIX_SECONDARY_CLEAN) :3344 ; reverse :3362
      primary  : quantize_color (look, gamma, dither if TEMPORAL_DITHERING) :1519 ; reverse :1532-1534
      RTRACE TAP (both edges' final 8-bit bytes)  :1633-1666
      FastLED.show()                                 :1701
```

## 2. Persistence and boot order (FACT)

The boot sequence is `setup()` → `init_system()` (`system/system.h:418`) → `init_fs()` (`persistence/bridge_fs.h:708`):

1. `load_config()` (`bridge_fs.h:322`) adopts the CONFIG blob (`:372-374`) or defaults.
2. **The palette lock** `k1_apply_boot_palette_lock()` (`:315-320`) runs at the end of `load_config()` (`:443`), and also on the safe-mode path (`:332`) and the missing-file path (`:349`). It sets `CONFIG.PALETTE_INDEX`, `CONFIG.PALETTE_MODE_ENABLED`, `SECONDARY_PALETTE_INDEX` and `SECONDARY_PALETTE_MODE_ENABLED` to 40 and on.
3. **Then** `k1_show_state_load()` (`bridge_fs.h:737`; `control/k1_show_state.cpp:281-310`) runs, unless in boot-loop safe mode. With a valid `/SHOW_STATE_V1.BIN` it applies all 15 fields to both channels through `apply_preset_fields()` (`control/k1_effect_queue.cpp:149-185`), **including palette index and palette mode**, plus the whole EdgeMixer config (`k1_edgemixer_set_config`) and `ENABLE_SECONDARY_LEDS` (`k1_show_state.cpp:177-182`).
4. Nothing later in `init_system()` writes these fields (`system.h:418-600` checked). `setup()` re-applies the same edge config (`.ino:748`) and snaps disabled modes (`.ino:739-740`).

**Two views:**
- **Code order (FACT):** a valid show file beats the palette lock.
- **Registry statement:** "the boot palette lock still forces palette mode on at power-up" (`device-build-registry.md:222`). That holds on the device only if the saved show recorded palette mode on. **Untested.**

**What each kind of setting survives:**
- Primary channel: saved in the CONFIG blob by `save_config_delayed()` (5 s delay, `bridge_fs.h:286-299`). Palette index and palette mode are always overwritten at boot, by the lock and then by the show file if one exists.
- Secondary channel and EdgeMixer: saved **only** by `save_show` (`:save_show` / Shift+S → `k1_show_state_save`, `k1_show_state.cpp:255-279`).
- Never saved anywhere: `secondaryMode` (`secondary_control`), `VP_FIX_*` and `VP_PROFILE`, smart director, visual hooks, `MASTER_BRIGHTNESS` and the base-coat ramp.

**What the show file holds:** per channel, mode, mirror, photons, chroma, mood, saturation, prism, incandescent filter and mode, base coat, reverse, auto colour shift, base-coat intensity, palette index and palette mode (`k1_show_state.cpp:63-87`). Edge: enabled, mode, strength, spread, rotation, spatial and dual (`:128-143`). Plus `enable_secondary`.

**What the show file does not hold:** `secondary_control` (`secondaryMode`), `SQUARE_ITER` (it is in the CONFIG blob only and has no secondary copy), `LOOK` / `SECONDARY_LOOK` (CONFIG blob only), the smart-director and hook configs, and the `VP_FIX` flags.

## 3. Control-by-control map

Key: P = primary, S = secondary. Handlers are in `serial/serial_cmd_handlers.cpp` unless stated. The typed `name=value` form routes to the same handlers (`serial/serial_typed_dispatch.cpp:109-141`).

### 3.1 Edge enabled / edge_mode / EdgeMixer colour modes (analogous, complementary, split, veil, triadic, tetradic)

**Writers:**
- `edge_enabled` (`:1156`) sets `enabled` only.
- `edge_mode` (`:1168-1182`) sets `mode`. It clears `enabled` when the mode is `off`, but **does not set `enabled` true for a colour mode** (FACT).
- Hotkey `G`, `serial_edge_cycle_mode` (`serial/serial_menu.cpp:330-350`), **does** set `enabled = (mode != off)`, so the two paths disagree (FACT).
- Hotkey `g` toggles enabled (`serial_menu.cpp:320-327`).
- `smart_scene` (`:1106`) → `k1_apply_smart_scene` (`serial_menu.cpp:1060-1127`): `off` and `assist` set enabled false, mode off and **strength 0**. `l1` sets complementary at 0.35; `auto` sets complementary at 0.65.

Names are parsed by `k1_parse_edge_mode` (`serial_menu.cpp:179`): off, analogous, complementary, split or split_complementary, veil or saturation_veil, triadic, tetradic. Every edge command echoes status through `k1_print_edge_status` (`serial_menu.cpp:275-297`), including `EDGE_EFFECTIVE_SECONDARY` and `EDGE_EFFECTIVE_PRIMARY`.

**Variables:** one config shared by both strips, `k1_edge_config` (`director/k1_edgemixer.cpp:68-76`). Compiled default: enabled, split-complementary, strength 0.65, spread 33, OKLab, masked, dual SPLIT. `set_config` re-bakes the matrices and the palette deltas (`:842-929`).

**Saved:** in the show file only (FACT). After a restart without `save_show`, the compiled default (or the last saved show) returns.

**Readers, in render order:**
- `.ino:1735` takes a per-frame snapshot.
- Only if `ENABLE_SECONDARY_LEDS` is true (`.ino:1837`):
  - `.ino:1892-1895` applies hook scaling, then `k1_edgemixer_apply` to the S buffer (`edgemixer.cpp:1114-1160`).
  - `.ino:1925-1931` applies `k1_edgemixer_apply_primary` (`:1162-1220`) when dual is not one-sided.

**Inert or altered when:**
- `!enabled`, mode is `off`, or strength ≤ 0. Strength is 0 after `smart_scene=off/assist` (FACT).
- Secondary LEDs are disabled. Both edge passes sit inside that block (FACT).
- **Palette ownership** (`K1_EDGE_PALETTE_HONOUR_V1` is defined):
  - If `SECONDARY_PALETTE_MODE_ENABLED` (for S) or `CONFIG.PALETTE_MODE_ENABLED` (for P) is set, the five chroma modes run `k1_edge_apply_palette_run` (`:965-1040`). That is a shift in palette **position** (u), not a hue rotation.
  - If the palette lookup has not been built for that strip, the pass returns without changing anything. The status line shows `blocked:vocab_cold`.
  - Rotation space (OKLab, luma or faithful) is ignored on this path (FACT).
  - Veil falls through to the RGB matrix (`:1134-1145`).
- The palette flags tested are the **global** ones, not what the effect actually rendered with. With smart-director autonomy (`k1_smart_director.cpp:466-472`) or an incoming crossfade (`lightshow_modes.h:261`), the effect can render in palette while the mixer uses the RGB rotation, or the other way round (FACT for the code path).
- Centre mask: amount is 0 at LED 79/80, rising to full at the ends, unless `spatialUniform` is set (`:52-65`, `:948-957`).
- Dual SPLIT halves each strip's angle (`:887-893`). Complementary with MIRROR is coerced to SPLIT (`:875-878`).

**Distinguishability on palette 40 (INFERENCE).** I modelled `k1_edge_apply_palette_run` and `k1_palette_edge_rebuild_lut` in Python on `K1_Naberius_Gold_gp` (`visual/Palettes.cpp:571-582`), at amount 1, spread 33, SPLIT:
- The hue-to-position table fills only **12 of 64** hue bins. The rest copy their neighbours.
- **Blue input (25,0,210):**
  - Lower edge (S): every chroma mode returns blue, between (15,0,210) and (30,6,184).
  - Upper edge (P): complementary, split, triadic and tetradic all give orange, between (181,74,5) and (193,107,3). Analogous gives pink (210,72,160).
- **Gold input (255,131,0):**
  - S: complementary goes blue (40,23,240), split goes pink-violet (216,81,245), and triadic and tetradic stay gold.
- Expected look: the lower edge barely changes between modes on blue-dominant content, and four modes look the same on the upper edge. At the default strength 0.65 with the centre mask, the difference is smaller again.

### 3.2 Edge spatial (`edge_uniform`), plus spread, strength, rotation and dual

- **Writers:** `edge_uniform` (`:1264`), `edge_spread` (`:1224`), `edge_strength` (`:1212`), `edge_rotation` (`:1236`), `edge_dual` (`:1248`). Hotkeys: `m`, `=` / `-`, `+` / `_`, `u`, `y` (`serial_menu.cpp:2041-2066`).
- **Variable:** `spatialUniform` in `k1_edge_config`. Saved in the show file only.
- **Readers:** `k1_edge_apply_run` (`edgemixer.cpp:952-954`) and `k1_edge_apply_palette_run` (`:985-986`), which pick per-pixel amount.
- **Inert when:** anything that makes 3.1 inert. Rotation is ignored in palette mode.
- **INFERENCE (not measured):** with masked spatial, the strongest change sits at the strip ends. Bloom classic fades the outer quarters to black (`effects/light_mode_bloom.cpp:154-170`), and the FE Bloom canvas is centre-weighted. So on Bloom the visible effect of `edge_uniform` and of every edge mode is small.

### 3.3 Palette mode on/off (and palette index)

**Writers:**
- `palette_mode` (`:161-181`) writes P **unless `secondaryMode` is on, in which case it writes S** (FACT; your finding 1 confirmed). The S branch does not persist.
- `palette_index` (`:183-195`) always writes P and forces `CONFIG.PALETTE_MODE_ENABLED = true`, even when `secondaryMode` is on (FACT; finding 2 confirmed).
- `secondary_palette_mode` (`:1647-1665`) writes S.
- `secondary_palette_index` (`:1667-1682`) writes the S index and **does not** turn S palette mode on. This is the opposite of the primary command (FACT).
- Hotkeys:
  - `/` toggles the target set by `secondaryMode` (`serial_menu.cpp:1514-1525`).
  - `,` and `.` step the palette through the effects queue as a full 15-field draft, and force palette mode on (`serial_menu.cpp:1494-1500`).
  - Queue slot load and commit (`1`–`0`, `\`) land 15 fields.

**Saved and restored:** P is in the CONFIG blob but is overwritten at boot by the lock, then by the show file if present (section 2). S is in the show file only.

**Readers, in render order:**
- `render_params_palette_owns_colour` and `render_params_palette_index` (`visual/lightshow_modes.h:260-268`):
  - S reads the `SECONDARY_*` globals directly, which is why `build_secondary_render_params` does not override them.
  - P reads `rp->`, which the smart director can override.
- `cached_gradient_palette` (`:211`) publishes the edge palette lookup when the index changes (`:224-229`, `:239-244`).
- The edge mixer branches on palette ownership (3.1).

**Inert or overridden when:**
- `secondaryMode` redirects the command.
- The boot lock or show file overwrites it.
- Smart-director autonomy forces P palette on and replaces the index each frame (`k1_smart_director.cpp:466-472`, finding 5 confirmed). The director is **off by default** (`:7-16`) and is enabled only by `smart_*` / `smart_scene=auto`.
- A queue commit or transition re-applies the armed snapshot (section 3.10).
- The mode does not use the palette helpers at all.

### 3.4 Prism count

- **Writers:** `prism_count` writes P and calls `save_config()` **synchronously** (`:571-593`). `secondary_prism_count` writes S, with no save (`:1567-1580`). Hotkeys `k` / `K` (`serial_menu.cpp:2154`).
- **Saved:** P in the CONFIG blob and the show file; S in the show file.
- **Readers:**
  - P at `.ino:1812-1818`, S at `.ino:1875-1881`, both through `apply_prism_effect` (`led_utilities.h:2427`).
  - Bloom FE canvas: `light_mode_bloom.cpp:45-47` → `effects/k1_bloom_motion.h:60-71`.
  - The crossfade incoming pass (`.ino:599`).
- **Inert, FACT:** all four sites are gated by `VP_FIX_PRISM_DEFAULT_OFF`. It is `true` at boot (`system/globals.h:669`; profile CANDIDATE `globals.h:663`, `serial_menu.cpp:972`) and is **never saved** (no persistence writer; grep shows only `k1_tunables_generated.h:49`, which is not compiled, plus the facade and `vp_prism_off`). The `.ino` prism sites are also skipped while `bloom_motion.active` (FE Bloom).
- **Also FACT:** the secondary prism uses the **primary** `CONFIG.SATURATION` (the default argument at `led_utilities.h:2428`, called without a saturation argument at `.ino:1880`). When prism is enabled it adds hues through `adjust_hue_and_saturation` (`hue_position + 5 %` per pass), outside the palette's own colours.

### 3.5 Photons

- **Writers:** `photons` (`:119`), `secondary_photons` (`:1509`). Hotkeys `i` / `I`.
- **Saved:** P in the CONFIG blob and the show file; S in the show file.
- **Readers:** P brightness `apply_brightness` uses `CONFIG.PHOTONS²` (`led_utilities.h:585-600`). S brightness uses `SECONDARY_PHOTONS²` (`:3134-3140`). Also the effects `waveform` and `quantum_collapse`, the latter disabled.
- **Inert or altered (FACT):** the smart-director and hook photon scaling changes `rp->PHOTONS` only (`k1_smart_director.cpp:464`, `k1_visual_hooks.cpp:133`). Final brightness reads `CONFIG.PHOTONS`, so that scaling never reaches brightness. Base coat is hidden when `CONFIG.PHOTONS ≤ 0.05` (`led_utilities.h:1237`).

### 3.6 Chroma

- **Writers:** `chroma` (`:133`), `secondary_chroma` (`:1525`). Hotkeys `o` / `O`.
- **Saved:** P in the CONFIG blob and the show file; S in the show file.
- **Readers:**
  - `check_knobs` on Core 0 (`persistence/knobs.h:58-64`) turns **`CONFIG.CHROMA` only** into the globals `chroma_val` and `chromatic_mode`. Those are used by both channels for the "force hue" branch (`lightshow_modes.h:632-636`, `light_mode_bloom.cpp:129-132`).
  - `rp->CHROMA` is read by the waveform-family fallbacks (`light_mode_waveform_tempo.cpp:127-143`) and `waveform_palette_fallback` (`lightshow_modes.h:279-290`).
- **Inert (FACT):**
  - In palette mode, `palette_chroma_colour_with_offset` (`lightshow_modes.h:408`) **never reads its `chroma` argument**, so Bloom classic, `effect_palette_or_chroma_colour` and particles ignore chroma.
  - `SECONDARY_CHROMA` cannot change `chromatic_mode` or `chroma_val`.
  - The FE Bloom motion path never reads chroma.

### 3.7 Mood

- **Writers:** `mood` (`:147`), `secondary_mood` (`:1539`). Hotkey `p` raises mood. **Hotkey `P` (`serial_menu.cpp:2145`) never runs:** the receiver takes `P` as the first byte of a prepared-show frame (`audio/k1_prsm.h:40`, `audio/k1_prsm.cpp:123-130`, `audio/k1_prsm_rx.cpp:135-153`) (FACT).
- **Saved:** P in the CONFIG blob and the show file; S in the show file.
- **Readers:** `rp->MOOD` in bloom (`:73`), aurora, comet, dense_forge and dense_forge_chord. `CONFIG.MOOD` sets the global smoothing (`knobs.h:66-99`), which both channels share.
- **Inert:**
  - FE Bloom motion runs at a fixed 6 ms step (`k1_bloom_motion.h:20-38`) and does not read mood (FACT).
  - Most modes do not read mood (matrix in 3.12).
  - With the smart director on, mood is scaled.

### 3.8 Saturation

- **Writers:** `saturation` (`:551`), `secondary_saturation` (`:1553`). Hotkeys `j` / `J`.
- **Saved:** P in the CONFIG blob and the show file; S in the show file.
- **Readers:** `rp->SATURATION` in the chromatic (HSV) helpers (`lightshow_modes.h:617`, `:631`), Bloom classic (`:96`, `:125-127`), and the waveform fallbacks.
- **Inert:**
  - Palette mode, except for Bloom classic's `force_saturation`, which applies while `VP_BLOOM_FORCE_SATURATION` is true (`globals.h:676`) (FACT).
  - FE Bloom motion (FACT).
  - The smart director scales it.

### 3.9 Square_iter (contrast)

- **Writers:** `square_iter` (`:198-215`), P only. Hotkeys `q` / `Q` step by 0.25 (`serial_menu.cpp:2166`). **There is no secondary variable** (FACT).
- **Saved:** CONFIG blob only. Not in the show file.
- **Readers:** `rp->SQUARE_ITER`, which `build_secondary_render_params` leaves at the **primary** value (`render_params.cpp:26`, `42-58`). It is used in the HSV paths (`lightshow_modes.h:625`; `light_mode_bloom.cpp:110-114`), river-family modes, and FE Bloom as `unsigned(params.SQUARE_ITER)` (`light_mode_bloom.cpp:21`).
- **Inert:**
  - Palette mode on the HSV paths (FACT).
  - Fractional values in integer loops: 0.25 steps change nothing until the next whole number (FACT).
  - In FE Bloom the pulse-contrast term `contrast/2` is the same for 0 and 1 (`effects/k1_bloom_donor_colour.h:72-75`) (FACT).

### 3.10 Mirror, reverse, base coat

**Mirror.** `mirror_enabled` (`:317`), `secondary_mirror_enabled` (`:1583`). Saved in the CONFIG blob (P) and the show file. Read as `rp->MIRROR_ENABLED` by almost every enabled mode.
- **Bloom classic mirrors no matter what** (`light_mode_bloom.cpp:175`, `mirror_image_downwards` with no condition) (FACT).
- On Bloom, mirror off makes FE motion decline (`light_mode_bloom.cpp:30-31`), so the toggle **switches renderer** instead of un-mirroring (FACT).

**Reverse.** `reverse_order` (`:407`), `secondary_reverse_order` (`:1603`). Applied after quantise: P at `led_utilities.h:1532-1534`, S at `:3362`. The render trace captures it.
- INFERENCE: on a centre-mirrored, symmetric frame, reverse cannot be seen.

**Base coat.** `base_coat` (`:243`), `secondary_base_coat` (`:1683`). Intensity is set only by hotkeys `l` / `L` (`serial_menu.cpp:2160`); there is no `:` command in this env. `:tune` is not compiled and the facade is unreachable. The default intensity is 0.0 (`system/globals_config.cpp:93`; `globals.h:1242`).
- P: invisible while intensity is 0 (`led_utilities.h:1236-1267`) (FACT).
- S: **always inert** while `VP_FIX_SECONDARY_CLEAN` is true (`globals.h:672`, `led_utilities.h:3344`) (FACT).

### 3.11 Command routing that can make every control look dead (FACT)

- **Effects queue.** Commits and transitions apply all 15 fields from the snapshot taken at arm time: `apply_preset_live(..., tr.target)` (`control/k1_effect_queue.cpp:294`, `206-210`), seeded at `k1_queue_arm_begin` (`:571-590`). A plain setter sent while a draft is armed (queue mode `U`), or during the dip or crossfade (120 / 400 ms defaults, up to a 2 s beat-quantised wait, `k1_effect_queue.h:44-50`), is reverted when the swap lands.
- **Serial receiver.**
  - A byte that is not text, or `P`,`R` followed by a byte that is not `S`, opens a binary session (`k1_prsm_rx.cpp:158-176`).
  - After that only frames are acted on. Commands are dropped with a `PRSM_SESSION: locked` notice (`serial_menu.cpp:4266-4269`) until `:prsm_exit` arrives after 200 ms of quiet.
  - If prepared frames are applied, `k1_vp_prepared_active()` zeroes the chromagram (`.ino:1694-1699`) and disables FE Bloom motion and live auto colour shift.
- **Port open.** The registry records that opening the port resets the S31 (`device-build-registry.md:34`). Every RAM-only setting (edge, secondary, `secondary_control`, `VP_FIX`) is lost at the next connection unless it was saved with `save_show`. This is documented, not checked in code.

### 3.12 Which enabled modes read which control (screen: word appears in the effect file, comments stripped)

Helpers add reads that this screen misses:
- `effect_palette_or_chroma_colour` and `effect_particle_colour` read SATURATION and SQUARE_ITER in HSV mode only.
- The palette helpers read palette mode, index and auto-shift.
- tempo_comet, snapwave and percussion_burst take colour through `effect_particle_colour`.

| Mode (id) | PHOTONS | CHROMA | MOOD | SAT | SQ_ITER | MIRROR | palette helpers |
|---|---|---|---|---|---|---|---|
| Bloom (3) / Bloom-response (39) | - | Y | Y | Y | Y | Y | Y (FE path when mirror+palette+autoshift) |
| Waveform fast / Waveform / Hybrid | -/Y/- | Y | - | Y | Y | Y | Y |
| Aurora, Comet, Dense Forge (+chord) | - | - | Y | - | - | Y | Y |
| Spectrum River (v1, v2), Tempo River (+walk), River Surge | - | - | - | - | Y | Y | Y |
| Ember | - | - | - | - | - | Y | Y |
| Waveform Tempo (18) | - | Y | - | Y | - | Y | Y |
| Tempo Comet (+anticipate), Snapwave, Pulse Prism, Percussion Burst | - | - | - | - | - | Y | via particle helper |
| Waveform Hybrid K1 (32) and variants 33-37 | - | Y | - | Y | - | Y | Y |

A "-" means the mode does not read that control: changing it has no effect in that mode.

## 4. Ranked defects

Each test uses `:rtrace_arm=<s>[,<n>]` and then `:rtrace_dump`. The dump holds both edges' final 8-bit bytes after brightness, gamma, look, quantise, base coat and reverse, before `FastLED.show()` (`led_utilities.h:1633-1666`). The dual capacity is 2,000 frames. Captures from the live microphone do not repeat byte for byte, so score them with invariants:
- per-edge histogram of hues in 24 buckets;
- left/right symmetry about 79/80;
- the floor of the darkest pixels;
- the hue difference between the two edges.

Run them as A/B/A, 20 s each, on one fixed track, and keep one serial session open throughout.

**D1. In palette mode the edge colour modes collapse.**
- Code path (FACT): `edgemixer.cpp:1134-1145` and `1192-1200` → `k1_edge_apply_palette_run` (`:965-1040`). Palette mode is forced on at boot (section 2).
- Collapse on palette 40 (INFERENCE, modelled numbers in 3.1).
- What you see: cycling edge modes barely changes the lower edge. On the upper edge, four of the five modes give the same gold.
- Test: Bloom or mode 18, `palette_mode=true`, `edge_uniform=uniform`, `edge_strength=1`. Set each `edge_mode` for 20 s inside one `rtrace_arm=150` and score per-edge hue histograms per segment. Repeat with `palette_mode=false` and `secondary_palette_mode=false`. Expected: the segments separate clearly only with palette off.

**D2. `edge_mode=<colour>` does not re-enable the mixer, and the smart scene zeroes strength.**
- Code (FACT): `serial_cmd_handlers.cpp:1168-1182` against `serial_menu.cpp:344`; `k1_apply_smart_scene` (`serial_menu.cpp:1069-1095`, strength 0 at `:1081` and `:1094`).
- What you see: the echo says `EDGE_MODE: analogous`, but the edges match the mixer-off baseline. `EDGE_EFFECTIVE_*` prints `off`.
- Test: `edge_mode=off`, then `edge_mode=triadic`, then `rtrace_arm=20`. Then `edge_enabled=true`, `rtrace_arm=20`. Compare the edge-to-edge hue difference; the first capture should equal the mixer-off baseline. Repeat after `smart_scene=assist`, then `edge_enabled=true` and `edge_mode=triadic` (strength stays 0.000 in the echo).

**D3. Restart: the show file overrides the boot lock, and edge and secondary settings are RAM-only.**
- Code (FACT): `bridge_fs.h:443` then `:737`; `k1_show_state.cpp:177-182`.
- What you see: after a restart, palette mode, index, edge and secondary settings return to whatever the last `save_show` held, or to the defaults. A `palette_mode=false` saved only by the delayed CONFIG save is lost.
- Test (status plus trace): set `palette_mode=false`, wait 6 s, restart. Read the `VPS` / `secondary_status` line and `rtrace_arm=20`. Expected: palette on. Then `palette_mode=false`, `save_show`, restart. Expected: palette off. This also settles which view in section 2 holds on this unit.

**D4. Prism count is blocked by `VP_FIX_PRISM_DEFAULT_OFF`, which is never saved.**
- Code (FACT): `.ino:1812`, `.ino:1875`, `.ino:599`; `light_mode_bloom.cpp:47`; `globals.h:669`.
- What you see: `prism_count` and `secondary_prism_count` change nothing.
- Test: non-Bloom mode, `prism_count=3`, `rtrace_arm=20`. Then `vp_prism_off=false`, `rtrace_arm=20`. The added overlay should show as higher mean energy near the centre on the upper edge only in the second capture. Restart and confirm it is blocked again.

**D5. The serial receiver locks, and hotkey `P` is swallowed.**
- Code (FACT): `k1_prsm.cpp:123-137`, `k1_prsm_rx.cpp:158-176`.
- What you see: mood-down never works. After one stray byte, every command is ignored until `:prsm_exit`.
- Test: send `P` alone; there should be no `mood` echo. Send `P`,`R`,`x` quickly; expect `PRSM_SESSION: locked`. Then `:edge_mode=off` and `rtrace_arm=10`; the edges should be unchanged. Recover with `:prsm_exit` after 200 ms.

**D6. Palette commands route to the wrong channel or behave unevenly.**
- Code (FACT): `serial_cmd_handlers.cpp:161-195`, `1647-1682`; `serial_menu.cpp:1514-1525`. `secondaryMode` is not saved (`globals.h:1253`).
- What you see: `palette_mode` hits the lower edge after `secondary_control=true`; `palette_index` turns the upper edge's palette back on.
- Test: `secondary_control=true`, `palette_mode=false`, `rtrace_arm=20`. Expect the lower edge's histogram to change and the upper edge's not to.

**D7. The lower edge is not fully independent.**
- Code (FACT): `render_params.cpp:42-58`; `knobs.h:58-64`; `.ino:1880`; `led_utilities.h:3344`.
- What you see: changing `square_iter`, or `chroma` above or below 0.95, moves the lower edge even though only a primary command was sent. Secondary base coat never shows.
- Test: both channels in palette-off HSV mode. `square_iter=0`, then `square_iter=3`, `rtrace_arm=20` each. The lower edge's colour contrast changes. `secondary_base_coat=true` after `l` presses with `secondary_control=true`: the lower edge's dark floor stays 0.

**D8. Chroma is inert in palette mode.**
- Code (FACT): `lightshow_modes.h:408-575`.
- Test: palette on, `chroma=0.0` then `chroma=0.9`, `rtrace_arm=20` each. Per-edge hue histograms should match within live variation. With palette off they should differ.

**D9. Bloom ignores most of its master controls.**
- Code (FACT): `light_mode_bloom.cpp:27-57`, `175`; `k1_bloom_motion.h`.
- What you see: on mode 3 or 39 with palette and auto-shift on, mood, saturation, chroma and prism do nothing, and mirror swaps the renderer.
- Test: mode 39, A/B on `mood=0.1` against `mood=0.9`. Expected: same outward travel speed (from the centre-ring propagation in the trace). Then `mirror_enabled=false`. Expected: the frame stays symmetric, because the classic renderer mirrors anyway.

**D10. A queue commit or transition reverts recent serial edits.**
- Code (FACT): `k1_effect_queue.cpp:206-210`, `294`, `571-590`. Whether it bites depends on timing (INFERENCE).
- Test: `U` (queue on), `.`, then `:palette_mode=false`, then `\`. Read back palette mode = 1, and `rtrace_arm=10` shows palette colours.

**D11. Smart director and palette ownership mismatch.**
- Code (FACT): `k1_smart_director.cpp:466-472`; `edgemixer.cpp:1196`. Only when `smart_scene=auto`.
- What you see: the upper-edge mixer uses RGB rotation, adding hues outside the palette, on a frame the director painted in palette.
- Test: `smart_scene=auto` with `palette_mode=false`. Count upper-edge hue buckets that fall outside the palette's buckets.

**D12. The primary edge pass depends on the secondary being enabled.**
- Code (FACT): `.ino:1837` encloses `.ino:1925-1931`.
- Test: `edge_dual=split`, then toggle secondary enable. Run this through `save_show` / restart, because the facade `secondary.enabled` handler is unreachable here. Expected: upper-edge histogram changes only while the secondary is on.

## 5. What I did not trace

- The contents of the unit's `/SHOW_STATE_V1.BIN` and CONFIG blob. Section 2 gives the code order, not the device outcome.
- The modes the bench is running now.
- How visible the edge modes are at real strength with the mask. The palette arithmetic in 3.1 is a model of the code, not a capture.
- The internals of `compose_bloom_colour` beyond how it uses `square_iter`.
- The x-fade overlay body (`.ino:554-640`): checked for the prism gate only.
- `k1_look_ws2812_apply_u8` and gamma tables. They are read in the quantise step, but their effect on hue was not audited.
- Per-mode reads that pass through helpers. The matrix in 3.12 is a word screen.

No subagents were used.

## 6. Machine-readable summary

```json
{
  "analysis_summary": {"files_analyzed": 31, "lines_examined": "about 4,500 lines read directly (targeted regions); full grep sweeps of the effects, visual, director, serial and control trees", "confidence_level": "high for code paths, medium for visual impact", "analysis_depth_percentage": "100% of the control write, save and read sites named in the brief; partial for effect bodies"},
  "verification_status": "PARTIAL",
  "verified_on_device": false,
  "top_defects": ["D1 edge modes collapse in palette mode", "D2 edge_mode does not re-enable; smart_scene zeroes strength", "D3 show file overrides boot lock; edge and secondary RAM-only", "D4 prism blocked by an unsaved VP_FIX flag", "D5 PRSM lock and swallowed P hotkey"]
}
```

## Changelog

| Date | Author | Change |
|---|---|---|
| 2026-11-23 | agent:claude (read-only VP audit) | Created. |
