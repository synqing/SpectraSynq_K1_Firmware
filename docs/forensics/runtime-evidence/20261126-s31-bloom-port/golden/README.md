---
abstract: "S31 Bloom Hybrid golden replay, 26 Nov 2026: byte-exact LED frames of Bloom (mode 3) and Bloom Hybrid (mode 40, bloom_fix 3 / 0 / 2) at Prism 0 and Prism 3, from the ESP32-S31 emulator replay of the S31-Zero bench profile on the same recorded music, captured in two full runs that are byte-identical. What it pins, what it cannot see, and how to re-run it. Simulated, not hardware."
---

# S31 Bloom Hybrid golden replay

The byte reference later S31 images are compared against. Simulated on esp-emu 0.49.0 (`--chip esp32s31`),
not hardware. No board was flashed, reset or opened.

## What is here

| File / folder | What it is |
|---|---|
| `run1/captures/` | **The golden.** 8 cases x 1,334 frames. `<case>.frames.bin` = per frame, edge A's 160 pixels then edge B's, 6 bytes a pixel (G16BE R16BE B16BE, each 8-bit `leds_out` level stored as 257 x level). `<case>.meta.csv` = per frame: capture index, mode, generation, admitted, processed, app_us, limit_scale, power_mw. |
| `run2/captures/` | The second full run of every case, same image, same scenario. |
| `golden.sha256` | sha256 of every capture file in run1 and run2 (`shasum -a 256 -c golden.sha256`). |
| `compare-run1-vs-run2.json` | Byte comparison of every capture file, run1 vs run2. |
| `compare-pairs-run1.json` | Hybrid vs Bloom and C2 counts with their expectations (run1; run2 is byte-identical). |
| `golden_run.py` | Runs the scenario's cases on the built image through the maintained runner's own `run.run_case` and `emu_capture.accept`, and writes the capture files. |
| `golden_compare.py` | The byte comparisons. Exit status 1 on any run1/run2 difference or any failed pair expectation. |
| `run{1,2}/golden_run.json`, `run{1,2}/<case>/uart.txt` | Per-run records (image hash, tool hash, commands, acceptance) and the raw firmware output. |
| `build-bloomlab-emu.log` | The image build. |
| `probe/`, `preflight-a/`, `preflight-b/` | Single-case trial runs made before the golden (hyb3-p3, bloom-p3, hyb0-p3). Not part of the golden; they agree with it. |

Scenario: `tools/esp_emulator/s31_bloom_hybrid_golden.json`. Image: env `k1_s31_zero_bench_bloomlab_emu`
(= `k1_s31_zero_bench_emu` + `K1_BLOOM_REF_PROBE_V1` + `K1_BLOOM_HYBRID_V1`, `platformio.ini`), built by
`bash targets/esp32s31/build.sh k1_s31_zero_bench_bloomlab_emu` from branch `wip/s31-bloom-ref-hybrid-20261126`
at 058fbdbd plus the new env block (firmware sources unchanged since; HEAD f6bcb4e3 is a docs-only commit).
`firmware.bin` sha256 `031410401c1fd3c7391f6ab945248331d93134ac28899bded871fa32e9782696`; S31 image check PASS
(no PlatformIO temporary sketch in the build).

## The cases

Same input for all eight: the maintained real-music passage `music_chorus` (Loreen, *My Heart Is Refusing Me*,
original 56.0-78.0 s, mono 12,800 Hz, one uniform gain to peak 4,096; executed PCM sha256 of the source excerpt
`562c9299…07cf`). Declared epoch 1.0 s, normal product startup; hops 0-1599 (12.0 s) uncaptured preroll, hops
1600-2933 (10.0 s) captured, every hop.

Every case applies, through the production parser at hop 0 (the scenario's composition mechanism, no override):
the bench unit's stored primary look as read from the unit on 26 Nov 2026 (`../room0/serial.log`): Photons 0.60,
Chroma 0.25, Contrast (`square_iter`) 2, Sensitivity 2.4, Mood 0.05, mirror on, auto colour shift on, palette
mode on; then `prism_count`, `set_mode` and, for mode 40, `bloom_fix`.

| Case | Primary mode | bloom_fix | Prism |
|---|---|---|---|
| `bloom-p0` / `bloom-p3` | 3 Bloom | (not sent) | 0 / 3 |
| `hyb3-p0` / `hyb3-p3` | 40 Bloom Hybrid | 3 (C1 + C2, boot default) | 0 / 3 |
| `hyb0-p0` / `hyb0-p3` | 40 Bloom Hybrid | 0 (Bloom's motion) | 0 / 3 |
| `hyb2-p0` / `hyb2-p3` | 40 Bloom Hybrid | 2 (C1 only, no C2) | 0 / 3 |

RESULTS_PLACEHOLDER

## Addendum, 27 Nov 2026 (lead agent)

- `golden.sha256` was written by the lead after the worker stopped (32 files, `shasum -a 256 -c` passes).
- The runner needs the pinned emulator named: `export K1_ESP_EMU=/Users/spectrasynq/Workspace_Management/Software/SpectraSynq-ESP-Emulator/tools/esp-emu-pin/bin/esp-emu` before `golden_run.py`; without it: "pinned esp-emu not found".
- The golden image above is from `058fbdbd`. After three later source fixes (firmware `09a921c9`: mode 40 enumerator renamed, director flag, probe list) the emulator image is sha256 `eea151dbf1c2b4b6e194acece562c722ed1d75a7eb0ce79055ff087b7cbae272`; all 8 cases were re-run once on it (folders `run3a-`, `run3b-`, `run3c-09a921c9`) and every capture file equals run1 byte for byte. `bloom-p0` timed out once under machine load (no output) and matched on the re-try.
- Under load a case can take 4 to 8 minutes instead of 100 s; run cases in groups with `--case`.

