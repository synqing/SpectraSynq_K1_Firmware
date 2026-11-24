---
abstract: "Scope, 24 Nov 2026: a software decoder for the IM69D130's raw 1-bit stream would beat the chip's 16-bit hardware converter by at most 3-5 dB, and only in the treble of a quiet room. It costs about 2-4 % of one CPU core plus a 16-to-32-bit rework of the whole audio chain. Recommendation: do not build it now; spend the effort where the measured loss is (room noise in the bass)."
---

# High-precision microphone decoder: scope and cost/benefit

Captain, 24 Nov 2026: *"scope a high performance raw signal decoder that can achieve a higher degree of precision (that is within a practical usable range for music visualisation) and weigh up its processor cost vs gain"*.

## 1. The answer in plain English
- The K1's microphone is better than the chip's converter, but only slightly: the converter throws away about 3–5 dB at the very quiet end.
- In a real room that loss is hidden under room noise everywhere except the treble (3–6.4 kHz). Measured today on the bench unit, a perfect decoder would gain about **5 dB in the treble, 1 dB at 1–3 kHz and nothing below 1 kHz**.
- The processor cost itself is affordable: an estimated **1.5–4 % of one core**, up to about 7 % in a worse case, plus about 32 KB of tables.
- The real cost is everything downstream. The firmware's audio chain is 16-bit from end to end, so a better decoder gains nothing unless the gain stage, spectrum, loudness and onset code, calibration, emulator, simulator and their tests all move to 32-bit or float. That is weeks of work on the audio core, during launch.
- **Recommendation: don't build it now.** The measured weakness is room rumble in the bass, where music is only about 10 dB above the room. That is where effort pays.

## 2. What was measured (bench S31-Zero, 24 Nov 2026, new microphone recorder)
| Measurement | Value | Evidence |
|---|---|---|
| Night Drive at the mic (Bose, volume 50, bench placement) | 9.7 counts RMS = −70.5 dBFS; peak 56 counts (7 of 16 bits used) | `../nightdrive-validation/unit-mic2/mic.json` |
| Room, nothing playing (12 s) | 1.79 counts RMS = −85.3 dBFS; 19 distinct values | `../nightdrive-validation/unit-mic-room/noise-floor.json` |
| Ideal 16-bit rounding noise | 0.29 counts RMS = −101.1 dBFS | — |
| Room above the 16-bit noise, by band | 20–100 Hz +31.0 dB · 100–300 Hz +24.2 · 300 Hz–1 kHz +17.1 · 1–3 kHz +6.6 · 3–6.4 kHz +1.7 | same file |
| Music above room, by band | 20–100 Hz 10.4 dB · 100–300 Hz 18.6 · 300 Hz–1 kHz 22.6 · 1–3 kHz 23.5 · 3–6.4 kHz 16.3 | `../nightdrive-validation/unit-mic2/noise-floor.json` |
| Converter boost ×8 (`amplify_num`) | level ×7.86, every sample an exact multiple of 8: volume only, no added detail | `../nightdrive-validation/mic-amp8-vs-x1.json`, commit `6ec6c8ff` |

How much a perfect decoder would lower the floor in this room (removing only the 16-bit rounding):
- 3–6.4 kHz: **≈ 4.9 dB**;
- 1–3 kHz: ≈ 1.1 dB;
- 300 Hz–1 kHz: ≈ 0.1 dB;
- below 300 Hz: 0.

In a perfectly silent room the ceiling is set by the microphone itself, not by bits. At our 1.6384 MHz clock its self-noise is **−102 dBFS(A)** (datasheet Table 1/4, band 1.05–1.9 MHz), only about 1 dB below the 16-bit rounding floor. So the most any decoder can gain is about 3–5 dB. A 20-bit output recovers all of it; 24-bit or float adds nothing.

## 3. Options
| | What | Gain | Cost | Verdict |
|---|---|---|---|---|
| A | Keep the hardware 16-bit converter (today) | — | — | Baseline |
| B | Software decoder: raw PDM over I2S (`I2S_PDM_DATA_FMT_RAW`) → 256-tap lookup FIR ÷32 → half-band ÷2 → ~90-tap FIR ÷2 → 20–32-bit samples | ≤ 5 dB treble, ≤ 1 dB mids, 0 bass (this room); ≤ 3–5 dB everywhere in a silent room | CPU ≈ 1.5–4 % of one 320 MHz core (INFERENCE; XMOS 12.5–13.8 MIPS/mic, Teensy 39 % of a 96 MHz M4 for a 512-tap LUT); ~32 KB tables; ~200 KB/s DMA. Bring-up: APLL clock (the 40 MHz crystal cannot clock raw at 1.6384 MHz), bit order, CLK multiple. **Plus a 16→32-bit rework of the whole audio chain** (section 4). | Not now |
| C | Move the mic to its top clock band (3.2768 MHz: SNR 69 vs 66 dB) | ≤ 3 dB, again only where the mic floor shows (treble, quiet rooms) | APLL clock; 25.6 kHz hardware rate + ÷2 in software, or a sample-rate change through the chain; +360 µA mic current | Only if B is ever done |
| D | Bass-noise handling with real room recordings (per-band noise floor, rumble-aware gating), using the new recorder | Unmeasured; aims at the 10 dB bass margin, the worst band | Firmware DSP work inside the existing 16-bit chain; testable in the simulator with recorded rooms | **Do this first** |
| E | Placement and acoustic porting of the mic in the FE enclosure (closer to the light-guide face, away from fans/mains rumble) | Can be 6+ dB of music over room (INFERENCE) | Mechanical; FE board already shipped, enclosure not final | Check during FE bring-up |

## 4. Second-order costs of option B (why it is bigger than it looks)
- **The chain is 16-bit.**
  - The gain stage returns `int16_t` (`audio/i2s_audio.h:292`).
  - The GDFT, VU, novelty, chroma and calibration (SSL in counts) all assume 16-bit samples.
  - A precise decoder feeding this chain would be rounded straight back to 16 bits, so every stage must carry the wider samples, or nothing is gained.
- **The simulator and tests change.**
  - The emulator fixture injects 16-bit PCM at exactly this buffer (`k1_emu_fixture_admit`).
  - The simulator, its replay inputs, provenance hashes, golden masters and about 2,100 host tests would all need a wider input path. The simulator-accuracy investigation underway would lose its baseline.
- **Chip parity.** The S3 build uses the same 16-bit hardware path. A software decoder on one chip splits the two lines unless it is ported to Xtensa too.
- **Calibration and look.** Every level threshold (sweet spot, silence latch at `rms_raw` 0.04/0.08, AFE2, AGC) is in today's counts and would need re-deriving and re-approving by eye.
- **Opportunity cost.** It competes with the FE launch blockers:
  - BLE-MIDI on the S31;
  - the pin map and CC-sense wires for the shipped Gx2 boards;
  - board bring-up and the `fe-1.0.0` tag;
  - the simulator-accuracy fix.

## 5. When to revisit (decision triggers)
Build option B (with C) only if one of these is shown:
1. Recordings from several real listening rooms (the recorder now makes this cheap) show the treble band within about 3 dB of the 16-bit floor during normal music, i.e. quiet rooms or soft music are common for customers.
2. A specific visual feature that depends on 3–6.4 kHz detail (hi-hat or cymbal-driven motion) is shown, in the simulator with recorded room audio, to fail because of the floor rather than the room.

## 6. Unknowns (bench checks, cheap, only needed if B is ever pursued)
1. Absolute level: a 94 dB SPL calibrator tone should read −36 dBFS on today's path. This needs a calibrator, a physical item.
2. Raw bit order: decode a 1 kHz tone MSB-first and LSB-first; only one gives a clean tone.
3. The raw CLK multiple: count bytes per second to see whether the pin runs at 1× or 2× `sample_rate_hz`.

## Sources
- `RESEARCH-pdm-decimation.md` (this folder): datasheet tables and pages, ESP-IDF 6.1.1 header line numbers, published decoder costs (XMOS lib_mic_array, Teensy input_pdm, OpenPDMFilter, TI SPRAC51, Verbeure). Each claim is labelled FACT, INFERENCE or UNVERIFIED.
- Bench recordings: `../nightdrive-validation/unit-mic2`, `unit-mic-room`, `unit-mic-amp8`.

| Date | Author | Change |
|---|---|---|
| 2026-11-24 | agent:claude | Created on the Captain's order. |
