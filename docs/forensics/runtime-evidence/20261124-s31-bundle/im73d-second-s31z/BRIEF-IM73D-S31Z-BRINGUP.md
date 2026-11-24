---
abstract: "Execution brief, 24 Nov 2026 (~12:40 AWST): bring up a second Waveshare ESP32-S31-Zero wired to an Infineon IM73D122 PDM microphone, prove its audio pipeline with the new microphone recorder, and measure, side by side with the IM69D130 bench unit, whether the IM73 class is actually better for the K1. Every path, rule and trap needed is below."
---

# Brief: second S31-Zero + IM73D122 — bring-up and microphone comparison

## 0. The order (Captain, 24 Nov 2026, verbatim)
> "Okay, I've currently got a secondary waveshare S31-Zero plugged into /dev/tty.usbmodem12201 with an IM73D122. DATA/CLK/LRC is currently wired to io 1, 2 and 3 of the IM73D122. We have previously utilised this microphone in the previous K1 builds which you should be able to excavate … Figure out how to bring up the new board and test the audio pipeline through the secondary s31z and determine if the IM73 class of mics are actually any better."

This order supersedes, for this test only, the 10 Aug 2026 ruling that marked the IM73D as deprecated (`docs/hardware/CAPTAIN_CORRECTION_2026-08-10_unit2_im69d_im73d_deprecated.md`). Read that file; do not apply its "deprecated" rule against this order.

## 1. Done means
1. **The second unit runs the S31 firmware on its own pinned port.** That includes:
   - the MAC is read and recorded;
   - the `BUILD:` line is read back;
   - `I2S PDM RX INIT: PASS`;
   - `[AP]` lines respond to sound;
   - the microphone recorder (`:mic_arm` / `:mic_dump`) returns a CRC-checked recording from the IM73D122.
2. **An A/B comparison: the IM73D122 (second unit) against the IM69D130 (bench unit).** Same room, same speaker, same volume, same placement, swapped once to cancel position. Record:
   - (a) 30 s of the silent room;
   - (b) a 1 kHz tone at fixed volume (relative sensitivity);
   - (c) Night Drive 1:10–1:51 (`s31-truth/inputs/playback/NightDrive_070-111s.wav`);
   - (d) the loudest passage at a high volume, to check clipping and overload.
3. **A verdict against the pre-registered rule in section 6**, with numbers, one picture (spectra per band for both mics, opened on the Captain's screen) and both `mic-listen.wav` files for him to hear.
4. **Both units left on known images.** The bench unit's settings are restored and verified with `restore_startup.py verify`. The new unit is registered in `docs/hardware/device-build-registry.md`.

## 2. What is already known (24 Nov) — read, re-check, don't trust blindly
- **Microphone recorder.** It exists only for the IM69D path today.
  - Env `k1_s31_zero_bench_miccap`; commits `c2037d09`, `e935c649`.
  - Code: `SPECTRASYNQ_K1_FIRMWARE/audio/k1_mic_capture.{h,cpp}`; hook in `audio/i2s_audio.h`, guarded `defined(K1_MIC_CAPTURE_V1) && defined(K1_MIC_IM69D_PDM_V1)`, on `im69d_samples_i16`.
  - Decoder: `docs/forensics/runtime-evidence/20261124-s31-bundle/nightdrive-validation/tools/mic_decode.py`. It writes `mic-raw.wav` (exact samples) and `mic-listen.wav` (gain only).
  - **You must add the IM73D branch.** The IM73D path reads into `im73d_samples_i16` under `K1_MIC_IM73D_PDM_V1`.
- **IM69D130 baseline on the bench unit** (MAC `1c:29:04:d0:af:fa`, PDM clock 1.6384 MHz, 12.8 kHz, DSR_16S, 16-bit):

  | What | Value |
  |---|---|
  | Night Drive | 9.7 counts RMS = −70.5 dBFS; peak 56 counts (7 of 16 bits) |
  | Room, nothing playing | 1.79 counts RMS = −85.3 dBFS |
  | 16-bit rounding floor | −101.1 dBFS |
  | Room above that floor, by band | 20–100 Hz +31.0 dB · 100–300 Hz +24.2 · 300 Hz–1 kHz +17.1 · 1–3 kHz +6.6 · 3–6.4 kHz +1.7 |
  | Music above room, by band | 20–100 Hz 10.4 dB · 100–300 Hz 18.6 · 300 Hz–1 kHz 22.6 · 1–3 kHz 23.5 · 3–6.4 kHz 16.3 |
  | Converter boost `amplify_num` ×8 | volume only, no added detail (commit `6ec6c8ff`) |

  Files: `nightdrive-validation/unit-mic2/`, `unit-mic-room/`, `mic-amp8-vs-x1.json`. Scope of a software decoder: `../mic-decoder-scope/SCOPE.md` and `RESEARCH-pdm-decimation.md`.
- **Why the IM73D122 might help.** If its datasheet confirms higher sensitivity / lower overload point (AOP) than the IM69D130 (−36 dBFS, AOP 130 dB SPL), the same music lands higher in the 16-bit range, and a lower self-noise helps the treble. This is a prediction, not a fact. Read the IM73D122V01 datasheet (SNR, sensitivity, AOP, clock bands, SEL behaviour) and cite the page.
- **IM73D history in this firmware.** Read these before writing code:
  - Bench evaluation env `k1_bench_im73d` (`platformio.ini:637`, "IM73D122 PDM MIC EVALUATION (2026-07-02) — NON-SHIPPABLE").
  - Flag `K1_MIC_IM73D_PDM_V1`. It redirects calibration to `/cal_profile_pdm.bin`; never mix it with the IM69D flag (`platformio.ini:688-689`).
  - DSR_16S evaluation note at `platformio.ini:1099`.
  - The IM73D read branch in `audio/i2s_audio.h` (search `K1_MIC_IM73D_PDM_V1`).
  - `docs/research/k1_loud_guard_release_retune_ab_2026-07-10.md`, `docs/research/k1_handover_2026-07-11_gems_port.md`, `docs/hardware/k1-custom-224-led-single-channel-2026-07-06.md`, `docs/hardware/im69d130-dual-mic-learnings-2026-08-13.md`.
  - The source comment "TOMBSTONE 2026-08-11 … IM73D-gated short-circuit … voided mic identity" in `audio/k1_tempo.cpp`.
  - Search claude-mem with single terms (`IM73D`, `IM73D122`), then use timeline and get_observations. deja covers history to 10 Nov.

## 3. Unknowns to close first (do not guess; ask the Captain only for physical facts)
1. **The second board was not on USB at 12:40 AWST.**
   - Only `/dev/cu.usbmodem12401` (MAC 1c:29:04:d0:af:fa, the bench unit) enumerated.
   - `ioreg` showed no second `USB JTAG_serial debug unit`.
   - If it is still missing, ask the Captain to replug it (a physical action). Then identify it by its USB serial number (= MAC) via `ioreg -p IOUSB -l -w0 | grep "USB Serial Number"`.
   - Never assume the port name: `usbmodem12201` is what he saw, but the MAC is the truth.
2. **Wiring.** "DATA/CLK/LRC wired to io 1, 2 and 3" is read as DATA → GPIO1, CLK → GPIO2, LRC (the mic's SEL / L-R pin) → GPIO3.
   - Confirm the order against his words before building. If unsure, ask one yes/no question with a picture of the mapping.
   - Check the Waveshare ESP32-S31-Zero schematic for any boot-strap, USB or JTAG role on GPIO1–3.
   - SEL on a GPIO must be driven to a defined level, or the mic picks a random slot.
   - The slot (LEFT/RIGHT) must match: in the IM69D builds, SEL low = LEFT, SEL high = RIGHT (`K1_MIC_IM69D_SLOT_*`).
3. **Supply voltage and power mode of the IM73D122:** read the datasheet and match the S31's 3.3 V I/O.
4. **What else is wired** (LED strips or not). If none, prove the audio pipeline through `[AP]`, the recorder and the render trace only.

## 4. Build and flash
- **Repo:** `/Users/spectrasynq/SpectraSynq_K1_Firmware-s31-bench`, branch `integrate/fe-s31-bundle-20261124`.
  - Commit with the gate: a python3 wrapper first on PATH pointing to `/opt/homebrew/opt/python@3.14/bin/python3.14`.
  - Use `/usr/bin/git`. Do not push; the GitHub repo is public. Do not create a worktree.
  - A new env must also be added to `scripts/platformio/k1_device_identities.json` (upload-blocked entry) and to the bench-env list in `tests/test_im69d_env_static.py`, or the gate fails. A new serial command must be added to `scripts/regression-harness/k1_serial_safety.py` (command list and `TYPED_DEF_BLOB_SHA`) **and** named in `serial/serial_menu.cpp`'s `parse_command` ladder, or the unit answers "Bad command". Both happened today.
- **New env, suggested `k1_s31_zero_bench_im73d`.** Extend the bench S31 image with the recorder, select the IM73D path (`K1_MIC_IM73D_PDM_V1` instead of `K1_MIC_IM69D_PDM_V1`) and set this board's pins.
  - Find how the S31 bench pins are chosen in `system/constants.h` (the `K1_PDM_CLK_PIN` / `K1_PDM_DIN_PIN` blocks, and `system/k1_fe_board_s31_zero.h`). Add a board-specific block rather than editing the bench unit's.
  - Make the IM73D path drive SEL (GPIO3) to the chosen level at init.
  - Keep sample rate 12.8 kHz and DSR_16S, identical to the IM69D unit, so only the microphone differs. Note the IM73D122 clock bands from its datasheet. If 1.6384 MHz is outside its normal band, record it and test the nearest valid setting as a second run.
- **Build:** `touch targets/esp32s31/CMakeLists.txt && bash targets/esp32s31/build.sh <env>`.
- **Flash:**
  - `docs/forensics/runtime-evidence/20261117-s31-qualify/tools/flash_s31z.sh` hard-codes the bench unit's MAC. Make a dated sibling (e.g. `flash_s31z_im73d.sh`) with the second unit's MAC, rather than loosening the original's guard.
  - Read back `BUILD:` and register the unit.
- **Sessions:** `docs/forensics/runtime-evidence/20261117-s31-qualify/tools/sess.py` also resolves the port from the bench unit's MAC. Add a `--mac` option or a dated sibling, so two sessions can run at once on two ports.

## 5. Measurements (one session per unit per condition, then swap positions and repeat once)
- **Sounds:**
  - `tone1k_*`, `noise_2s` from `docs/forensics/runtime-evidence/20261117-s31-qualify/tools/mktones.py <dir>`;
  - Night Drive from `s31-truth/inputs/playback/`;
  - output Bose Mini II at macOS volume 50, read back before and after (it drifted to 44 twice today).
- **Recorder:** `:mic_arm=SECONDS` → `:mic_status` → `:ap_stream=off` → `:mic_dump=1` → wait `[MICPCM-END]` → `:ap_stream=on`. The same ordering applies to `:rtrace_dump=1`.
- **Per recording, report:**
  - RMS and peak in dBFS;
  - bits used;
  - room noise vs the 16-bit floor per band;
  - music over room per band (the same five bands as above);
  - tone level in dBFS (relative sensitivity between the two mics);
  - clipping share at loud playback.
- Reuse the analysis in `nightdrive-validation/tools/` (`mic_decode.py`, and the noise-floor code in this session's `unit-mic-room/noise-floor.json` method). Put new scripts in `im73d-second-s31z/tools/`.
- **Optional, high value:** feed both recordings through the S31 simulator (`s31-truth/tools/sim_s31_long.py`; register the PCM in `s31-truth/tools/audio_sources.json`) to see whether the light differs visibly.

## 6. Pre-registered decision rule (write it into a PREDICTIONS.md before the first recording; do not change it after)
The IM73 class is "better for the K1" if, at the same placement and volume, averaged over both position swaps:
- music over room improves by **≥ 3 dB in 20–100 Hz and 100–300 Hz** (the bands that drive kicks and bass);
- the 3–6.4 kHz room floor sits **≥ 6 dB above** the 16-bit floor during Night Drive;
- no clipping at the loud test.

If neither bass band moves, but the treble improves, it is "better on the converter limit only".

## 7. Hard limits
- No Wi-Fi for anything that controls a K1.
- Pin every port by MAC.
- Never write to the bench unit (`1c:29:04:d0:af:fa`) except recordings. Restore its settings afterwards (`s31-truth/tools/restore_startup.py set; restart; verify`, after moving any old `sessions/startup-*` folders aside). The bench unit currently runs `k1_s31_zero_bench_miccap` with the Captain's look: palette pair A (upper 32, lower 9), microphone calibrated at SSL 65.
- Do not close another app's serial session; Cursor sometimes holds a port (check `lsof`).
- One real test per change; no planted faults; no repeated full-suite runs to prove a check.
- Storage: working files go in a dated `_scratch` folder. Evidence goes in `docs/forensics/runtime-evidence/20261124-s31-bundle/im73d-second-s31z/`. State the fate of each file you made.
- Report to the Captain in a few plain-English bullets; ask only what he must answer.

## 8. Related work running in parallel
- Simulator-accuracy investigation: `../nightdrive-validation/BRIEF-SIM-VS-UNIT-INVESTIGATION.md`. Don't use the simulator to judge the mic unless that is resolved.
- The DJI Pocket 3 stopped delivering frames at about 10:20 (`camrec TIMEOUT frames=0`). It needs waking or replugging before any filmed comparison.
- Boards: the 22 Nov memory note records JLCPCB order W2026111423106853 as ADC6140 (×2) + MagSens boards. Which boards actually shipped is unverified.

| Date | Author | Change |
|---|---|---|
| 2026-11-24 | agent:claude | Created on the Captain's order. |
