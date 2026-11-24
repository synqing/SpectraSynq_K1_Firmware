---
abstract: "Scoping research, 24 Nov 2026: software PDM-to-PCM decoder for K1 (ESP32-S31 + Infineon IM69D130). Datasheet numbers, local ESP-IDF 6.1 driver facts, decimation methods and costs, production precedent. Read-only; no device, port or repo touched."
---
<!-- british-english-guard: ignore (one verbatim Infineon quote in US spelling: "realized") -->

# Software PDM decoding for K1: IM69D130 on ESP32-S31

Labels: **[FACT]** means read in the cited document. **[INFERENCE]** means arithmetic on cited facts, with the working shown. **UNVERIFIED** means the number came only from a search snippet or could not be sourced.

## 0. Short answer

1. **The microphone sets the ceiling, not the decoder.** At our 1.6384 MHz clock the IM69D130 sits in its 1.05–1.9 MHz band. In that band the datasheet gives an SNR of 66 dB(A) and a noise floor of −102 dBFS(A) (Table 1, p.5). The mic is therefore worth about 16.6 bits (102 − 1.76 = 100.24 dB; ÷ 6.02 = 16.65) **[INFERENCE]**.
2. **An ideal 16-bit word already costs about 5 dB at the quiet end.** Its quantisation floor is −98.1 dBFS (6.02 × 16 + 1.76). Power-summed with the mic's −102 dBFS it gives −96.6 dBFS, 5.4 dB worse than the mic alone. A 20-bit word gives −101.96 dBFS, which is 0.04 dB from the mic. A 24-bit word or float adds nothing measurable beyond 20 bits **[INFERENCE]**. One caveat: the mic figure is A-weighted over 20 Hz–20 kHz, while the 16-bit noise is flat over 0–6.4 kHz. The two are not exactly like for like, and the in-band correction was not computed.
3. **The real hardware path may lose much more than 5 dB.** Unknowns:
   - whether the hardware PDM2PCM maps mic full scale (130 dB SPL = 0 dBFS) onto 16-bit full scale;
   - its internal truncation;
   - its filter droop.

   This is unknown either way. The bench test in §5.1 settles it.
4. **Raising the PDM clock is a second, separate gain.** In the 2.9–3.3 MHz band the datasheet gives 69 dB(A) and −105 dBFS(A), which is +3 dB. 3.2768 MHz (25.6 kHz × 128) is inside that band. A 16-bit path then costs up to 7.7 dB, so the >16-bit decode is worth more there **[INFERENCE]**.
5. **CPU cost is not the constraint, provided the decoder is multi-stage.** **[INFERENCE, §3.4]**
   - Design: a 256-tap byte-lookup FIR dividing by 32 (the same first stage XMOS ships), then two small FIRs, each dividing by 2.
   - Cost: about 1.5–4 % of one 320 MHz core, with about 32 KB of tables out of 512 KB SRAM.
   - A single-stage FIR is not practical at a 90–100 dB stop band. It needs about 5,200–5,800 taps, which means 325–730 KB of tables and does not fit.
   - The input stream is 204.8 kB/s.
6. **Raw PDM capture is supported on ESP32-S31 in IDF 6.1.1, with one clock catch.**
   - The default I2S clock source on S31 is the 40 MHz crystal, which caps the I2S bit clock at about 2.51 MHz.
   - In raw mode the driver sets bclk to twice `sample_rate_hz`. So `sample_rate_hz` = 1.6384 MHz fails on the crystal (it needs `I2S_CLK_SRC_APLL`), while 819.2 kHz passes.
   - Which of the two puts 1.6384 MHz on the mic's CLK pin is **UNVERIFIED**; the test in §5.3 decides it.
   - Any PDM clock of 2.9 MHz or more needs APLL in PCM mode too (§2.3).

## 1. Infineon IM69D130 datasheet

Source: Infineon *IM69D130 High performance digital XENSIV MEMS microphone*, Datasheet Rev 1.0, 2017-12-19, from infineon.cn (URL in Sources). Default test conditions: VDD 1.8 V, fCLK 3.072 MHz, 25 °C, audio band 20 Hz–20 kHz (p.5).

| Item | Value | Where |
|---|---|---|
| Sensitivity | −36 dBFS typ (−37 min, −35 max) at 1 kHz, 94 dB SPL, "all operating modes" | Table 1, p.5 |
| AOP | 130 dB SPL (THD = 10 %), all modes | Table 1, p.5 |
| THD | 0.5 % @94, 1.0 % @128, 2.0 % @129, 10 % @130 dB SPL | Table 1, p.5 |
| SNR, A-weighted | 69 dB(A) @3.072 MHz; 68 @2.4 MHz; **66 @1.536 MHz**; 64 @768 kHz (20 Hz–8 kHz band) | Table 1, p.5 |
| Noise floor | −105 dBFS(A) @3.072; −104 @2.4; **−102 @1.536**; −101 @768 kHz (20 Hz–8 kHz) | Table 1, p.5 |
| Equivalent noise | "low equivalent noise floor of 25dBSPL (SNR 69dB(A))" | p.1 description |
| Equivalent input noise per band **[INFERENCE: 94 − SNR]** | 25 dB(A) SPL @3.072; 26 @2.4; **28 @1.536**; 30 @768 kHz | from Table 1 |
| Dynamic range | 105 dB | p.1 features |
| Low-frequency −3 dB point | 28 Hz | Table 1, p.5 |
| Group delay | 70 µs @250 Hz, 15 @600 Hz, 6 @1 kHz, 1 @4 kHz | Table 1, p.5 |
| Polarity | Positive pressure increases the density of 1s | Table 1, p.5 |
| Clock bands ("Operating Modes") | 2.9–**3.072**–3.3 MHz; 2.1–**2.4**–2.65 MHz; 1.05–**1.536**–1.9 MHz; 400–**768**–950 kHz (min–typ–max). Standby: ≤250 kHz, DATA = high-Z | Table 4, p.7 |
| Overall PDM clock range | 0.4–3.3 MHz | Table 4, p.7 |
| Clock duty cycle | 40–60 % when fclock < 2.65 MHz; **48–52 % when fclock ≥ 2.9 MHz** | Table 4, p.7 |
| Supply current | 980 µA @3.072; 800 @2.4; **620 @1.536**; 300 @768 kHz; standby 25 µA | Table 5, p.8 |
| Start-up / mode switch | 20 ms to ±0.5 dB; 50 ms to ±0.2 dB | Table 5, p.8 |
| PSR | −80 dBFS (100 mVpp sine), −86 dBFS(A) (217 Hz square) | Table 5, p.8 |

- **Our clock.** 12.8 kHz × 128 = 1.6384 MHz. It falls in the **1.05–1.9 MHz band (typ 1.536 MHz)**: SNR 66 dB(A), floor −102 dBFS(A), 620 µA. **[FACT, band limits from Table 4; numbers are the 1.536 MHz typicals from Tables 1 and 5.]**
- **Mode names.** The datasheet does not name the bands "low-power" or "normal". It gives four unnamed clock bands plus standby, and says power modes are "determined by PDM clock frequency" (p.1).
- **Not stated in Rev 1.0:**
  - the modulator order (a full-text search for "order" finds only "in order to");
  - a recommended decimation ratio or filter;
  - the output bit depth for a downstream chain.
- **Infineon note on bit depth: UNVERIFIED.** A search snippet of Infineon's IM69D120 product page says: "if IM69D130 is used in a 16 bit audio signal chain, the full SNR performance would not be realized as the noise floor will be limited by the system dynamic range". Fetching that page on 24 Nov 2026 redirected to the Infineon home page, so the quote could not be read in place.

## 2. ESP32-S31 and ESP-IDF 6.1.1 (local tree `~/esp/esp-idf-v6.1`; version from `components/esp_common/include/esp_idf_version.h:14-18`)

### 2.1 CPU

| Item | Value | File |
|---|---|---|
| Cores | 2 | `components/soc/esp32s31/include/soc/soc_caps.h:185` |
| CPU clock | default 320 MHz; options 40 / 240 / 320 MHz; CPLL is 320 MHz | `components/esp_system/port/soc/esp32s31/Kconfig.cpu:4-21`; `soc/clk_tree_defs.h:44,90` |
| FPU | yes; precision not stated in caps. The bug flag notes "EXT_ILL CSR doesn't support FLW/FSW" | `soc_caps.h:193-194` |
| Hardware loops | yes | `soc_caps.h:195` |
| PIE coprocessor (SIMD) | yes; "PIE coprocessor assembly is only supported with GCC compiler" | `soc_caps.h:196-197` |
| SIMD | supported; preferred alignment 16 bytes | `soc_caps.h:112,211` |
| Zc extensions | yes | `soc_caps.h:213` |
| Separate DSP accumulator CSRs (`SOC_CPU_HAS_DSP`) | not defined for S31 | `soc_caps.h` (absent); `components/riscv/include/riscv/csr_dsp.h` |
| Internal SRAM | 512 KB (0x2F000000–0x2F080000) | `soc/esp32s31/include/soc/soc.h:152-155` |

- **Same SIMD capability set as ESP32-P4.** S31 defines the same PIE, SIMD and 16-byte-alignment capabilities (P4 `soc_caps.h:121,204,224`). That is why the P4 benchmarks below are used as a proxy **[INFERENCE: the S31 Technical Reference Manual was not read]**.
- **ESP-DSP supports S31.** ESP-DSP 1.8.0 (2026-04-07) changelog: "Support for esp32s31". In `modules/fir/include/dsps_fir_platform.h`, `CONFIG_IDF_TARGET_ESP32P4 || CONFIG_IDF_TARGET_ESP32S31` turns on the P4 assembly kernels `dsps_fird_f32_arp4` and `dsps_fird_s16_arp4` when `CONFIG_DSP_OPTIMIZED` is set **[FACT, esp-dsp master, read 24 Nov 2026]**.
- **ESP-DSP cycle counts on P4, `-O2`** (`docs/en/esp-dsp-benchmarks.rst`). The table has no S31 column.

| Function | P4 cycles | Per operation **[INFERENCE]** |
|---|---|---|
| `dsps_fird_f32`, 1024 samples, 256 taps, decimation 4 | 339,796 | 5.18 cycles/MAC |
| `dsps_fir_f32`, 1024 × 256 | 1,606,563 | 6.13 cycles/MAC |
| `dsps_dotprod_s16`, N = 256 | 208 | 0.81 cycles/MAC (SIMD) |
| `dsps_dotprod_f32`, N = 256 | 1,319 | 5.15 cycles/MAC |
| `dsps_biquad_f32`, 1024 samples | 15,391 | 15.0 cycles/sample |
| `dsps_fft4r_fc32`, 256 points | 18,052 | — |

### 2.2 I2S PDM receive

- **Raw PDM receive exists.**
  - `SOC_I2S_SUPPORTS_PDM_RX` "Support to input raw PDM format data" (`soc_caps.h:685`).
  - The hardware PDM2PCM filter is "only on I2S0" (`soc_caps.h:686`; `components/esp_hal_i2s/esp32s31/include/hal/i2s_ll.h:31,1093-1105`).
  - The docs say all I2S ports can receive raw PDM (`docs/en/api-reference/peripherals/i2s.rst:100`).
  - Up to 4 PDM RX data lines on I2S0 (`soc_caps.h:694`).
- **Raw-mode configuration.** Raw mode comes from `I2S_PDM_RX_SLOT_RAW_FMT_DEFAULT_CONFIG` → `.data_fmt = I2S_PDM_DATA_FMT_RAW` (`components/esp_driver_i2s/include/driver/i2s_pdm.h:44-58`). The header says "you may need to convert the raw PDM data into PCM format manually by a software filter" (`i2s_pdm.h:122-123`).
- **PCM mode is 16-bit only.** "only support 16 bits for PDM mode" (`i2s_pdm.h:29,45`). In raw mode the 16-bit unit is a container of 16 PDM bits.
- **High-pass filter.** Range 23.3–185 Hz, default 35.5 Hz (`i2s_pdm.h:40-41,127`). `amplify_num` is 1–15: "only a multiplier of the digital PCM data, not the gain of the analog signal" (`i2s_pdm.h:128-131`).
- **Raw mode bypasses all hardware filtering.**
  - The high-pass filter and `amplify_num` are not programmed when `data_fmt == RAW` (`components/esp_hal_i2s/i2s_hal.c:303-314`).
  - The down-sampling ratio (DSR) is not programmed in raw mode (`components/esp_driver_i2s/i2s_pdm.c:424-428`).
  - `i2s_ll_rx_enable_pdm(hw, false)` keeps PDM receive on with PDM2PCM off (`i2s_pdm.c:605`; `i2s_ll.h:1095-1105`).
- **Data layout.** "regardless of whether you are using raw PDM or PCM format, the data unit width is always 16 bits … CH0 0x1234, CH1 0x5678, …" (`i2s.rst:150`).
- **Bit order inside each 16-bit word: UNVERIFIED.** The PDM receive slot path (`i2s_hal.c:276-315`) never calls `i2s_ll_rx_set_bit_order` (only the standard and TDM paths do, at lines 198 and 392). The bench check is §5.2.
- **DMA load.** 1.6384 Mbit/s mono = 204.8 kB/s **[INFERENCE]**.
  - The maximum size of one DMA buffer is "4095" bytes less alignment (`components/esp_driver_i2s/i2s_common.c:70-77`). That holds about 20 ms of raw mono PDM **[INFERENCE]**.
  - The default 240 frames × 2 bytes = 480 B holds about 2.3 ms (`include/driver/i2s_common.h:25-26`).
  - S31 also has "RX recomb for DMA data format reorganization" (`soc_caps.h:690`); not needed for mono.

### 2.3 Raw-mode clock

Driver facts, from `components/esp_driver_i2s/i2s_pdm.c`:
- Raw mode sets `bclk = sample_rate_hz * 2` (line 412). PCM mode sets `bclk = rate * 64 * (DSR_16S ? 2 : 1)` (lines 402-404).
- It warns if a raw rate is below 512 kHz (lines 409-410).
- `bclk_div >= 8` (lines 393, 416). `sclk` must be greater than 1.99 × `mclk`, otherwise it returns "sample rate is too large" (lines 421-422).
- On S31, `I2S_CLK_SRC_DEFAULT = SOC_MOD_CLK_XTAL`, which is 40 MHz (`soc/esp32s31/include/soc/clk_tree_defs.h:604`). APLL is available (`SOC_I2S_SUPPORTS_APLL`, `soc_caps.h:678`).

What that means for each configuration **[INFERENCE from those lines]**:

| Configuration | bclk | mclk (× 8) | Needs sclk above | 40 MHz XTAL |
|---|---|---|---|---|
| Today: PCM 12.8 kHz, DSR_16S | 1.6384 MHz | 13.11 MHz | 26.1 MHz | OK |
| Raw, `sample_rate_hz` = 1.6384 MHz | 3.2768 MHz | 26.2 MHz | 52.2 MHz | **fails** → use APLL |
| Raw, `sample_rate_hz` = 819.2 kHz | 1.6384 MHz | 13.11 MHz | — | OK |
| PCM 25.6 kHz or 24 kHz, DSR_16S (3.2768 / 3.072 MHz PDM clock) | — | — | — | **fails** → use APLL |
| Any configuration | max ≈ 2.51 MHz | — | — | ceiling on XTAL |

**UNVERIFIED: which frequency actually appears on the CLK pin in raw mode.** It could be `sample_rate_hz` or 2 × `sample_rate_hz`. The driver comment says raw rates are "typically 1.024–6.144 MHz", while the code doubles bclk. Measure it as in §5.3.

## 3. Software decimation: methods, cost, precision

### 3.1 Theory

- **Modulator noise ceiling [FACT].** For a 1-bit modulator of order Θ at OSR = 2^d, the ideal SNR is ≈ 3.01·(2Θ+1)·d − 9.36·Θ − 2.76 dB (Wikipedia, *Delta-sigma modulation*, "Theoretical effective number of bits", citing its ref. 28, eqs. 12–21). At OSR 128 (1.6384 MHz into a 6.4 kHz band, d = 7) **[INFERENCE]**:

  | Order Θ | 1 | 2 | 3 | 4 |
  |---|---|---|---|---|
  | Ideal SNR | 51.1 dB | 83.9 dB | 116.7 dB | 149.4 dB |

  - **What these mean for the mic.** The figures are referenced to full scale, so compare them with the mic's 102 dB floor-to-full-scale distance (−102 dBFS(A)), not with its 66 dB(A) SNR.
  - **Order 3** would leave about 15 dB of ideal margin and **order 4** about 47 dB. **Order 2** (83.9 dB) would itself be the limit.
  - **These are ideal figures.** Real 1-bit high-order loops are stability-limited and run below them.
  - **The IM69D130's order is not published.** The datasheet's −102 dBFS(A) floor is a total measurement, so it already includes the modulator's in-band noise.
  - **What a decoder must achieve:** not to add noise of its own, through stop-band aliasing or arithmetic, above that floor.
- **CIC register width [FACT].** Width = input bits + ⌈M·log₂(N·R)⌉ (R. Lyons, *A Beginner's Guide to CIC Filters*, dsprelated.com, eq. 10). With a 2-bit (±1) input **[INFERENCE]**:

  | Order M | R = 16 | R = 32 | R = 64 | R = 128 |
  |---|---|---|---|---|
  | 3 | 14 bits | 17 | 20 | 23 |
  | 4 | 18 | 22 | 26 | 30 |
  | 5 | 22 | 27 | 32 | **37 (needs 64-bit)** |

  Everything else fits in int32.
- **CIC order rule (snippet-only, UNVERIFIED).** The CIC (sinc) order should be at least the modulator order + 1 to stop shaped noise aliasing into the band. This comes only from search snippets of patents (e.g. US 10033403, US 6233594) that cite J. C. Candy, "Decimation for Sigma-Delta Modulation", IEEE Trans. Commun., 1986. Neither the patents nor the paper were read.
- **A worked multi-stage example [FACT].** Tom Verbeure, *Design of a Multi-Stage PDM to PCM Decimation Pipeline*, 2020-12-20:
  - Brief: 2.304 MHz → 48 kHz (÷48), passband 6 kHz, stop band 10 kHz, ripple 0.1 dB, attenuation 89 dB.
  - Best design: CIC (÷12, 4 stages) + 2 half-band filters + 1 FIR, at **3.5 M multiplies/s**.
  - A naive single-stage FIR needed 106 M multiplies/s.

### 3.2 Published implementations

| Implementation | Structure | Cost (as published) | Output | Memory | Source |
|---|---|---|---|---|---|
| **XMOS lib_mic_array** (xcore.ai XS3) | Stage 1: 256-tap FIR, ÷32, 16-bit coefficients, using the vector unit's 256×1-bit dot product (one cycle). Stage 2: 32-bit FIR (÷6 for 16 kHz) | 1 mic, 16 kHz: **13.81 MIPS** (PDM in interrupt) / 12.51 (separate thread); 48 kHz: 20.87 / 19.29. Docs: "in the order of 11 MIPS per channel using a 16 kHz output decimator" | **32-bit PCM** | 1-mic custom build: 13,308 B used (4,026 B data, 8,694 B code) | github xmos/lib_mic_array, `develop` branch: `doc/rst/src/decimator_stages.rst`, `tests/signal/profile/mic_array_mips_table_xs3.rst`, `mic_array_memory_table.rst` (read 24 Nov 2026) |
| **Teensy Audio `AudioInputPDM`** (PJRC, Cortex-M4 Teensy 3.x) | 512-tap FIR evaluated with byte lookups (64 lookups per output) | "consumes 39% of the CPU time when running at 96 MHz" at ≈44.1 kHz output | 16-bit (`signed_saturate_rshift(sum,16,…)`) | 2,104 B RAM, 32,768 B flash table (`int16 [16384]`) | `PaulStoffregen/Audio/input_pdm.cpp` header comment |
| **OpenPDMFilter** (ST, Apache-2.0; used by Arm's microphone-library-for-pico) | sinc³ (SINCN 3) through a byte lookup table, ÷64 or ÷128, then first-order high-pass and low-pass IIR with ÷256 (8-bit) coefficients | Not published (UNVERIFIED). From the source: 48 table lookups per output at ÷128 mono | **16-bit**, saturated to ±32700 | lookup table `int32 [256][16][3]` = 49,152 B | `ArmDeveloperEcosystem/microphone-library-for-pico/src/OpenPDM2PCM/OpenPDMFilter.{c,h}` |
| **TI SPRAC51** (C5515 DSP) | 4th-order CIC ÷16 (1.024 MHz → 64 kHz) → 15-tap FIR ÷2 → 58-tap FIR ÷2 → 16 kHz | Not stated | S16Q15 output; "16 fractional bits are maintained in the data path to ensure staying below the noise floor of mic" (S18Q16 internally) | — | TI SPRAC51, Sept 2016, pp.2-5 |
| **ST PDM_Filter (AN3998)** | Decimation filter + low-pass and high-pass IIR | Not stated | 16-bit, "[-32768, 32767] as the output range for a unitary gain" | 34-byte internal state | AN3998 Doc ID 022391 Rev 1, Oct 2011, §4.1, §5 |
| **ST PDM2PCM (UM2372)** | ST library for STM32 F4/F7/H7 | **UNVERIFIED** search snippet: 2.048 MHz ÷128 → "4.9" MHz, 1.024 MHz ÷64 → 2.7, ÷48 → 2.3, ÷32 → 1.8; footprint 7,020 B text, 789 B rodata, 1,028 B RAM. Column meaning and target MCU not confirmed | — | — | st.com timed out from this machine; not read |

### 3.3 Precision levers

These are what a software decoder controls that the 16-bit hardware path does not:

1. Output word width: int32 or float, so no 16-bit truncation.
2. Filter shape: flat passband to 6.4 kHz with a known stop band, instead of the unknown hardware response.
3. High-pass corner: free to choose, instead of the hardware's 23.3–185 Hz.
4. Coefficient precision: int32 lookup entries instead of int16. Teensy's int16 table bounds its stop band.

### 3.4 Cost estimate for S31 at 1.6384 MHz → 12.8 kHz (OSR 128) [INFERENCE; no published S31 figure exists]

**Method.** Tap counts come from Kaiser's length estimate, N ≈ (A − 8) / (2.285 · 2π · Δf / f_s). That is the standard textbook formula, not re-read in this session. Two design targets were used:
- **Passband:** 0–5.5 kHz.
- **Stop band:** from 7.3 kHz, so that nothing aliases into 0–5.5 kHz after decimating to 12.8 kHz, with attenuation A of 90–100 dB (Verbeure's design used 89 dB).

**A. Single-stage byte-lookup FIR (Teensy style): not practical.**
- It needs about **5,200–5,800 taps**: 650–730 lookups per output, about 8–9 M lookups/s.
- Its table would be **650–730 KB as int32** or 325–365 KB as int16. That does not fit next to the firmware in 512 KB SRAM.
- Relaxing the band to 4.0 kHz pass and 8.8 kHz stop still needs about 1,950–2,190 taps and a 244–274 KB int32 table.
- Teensy's 512 taps serve a ÷64 design with "±1 dB … to 10 kHz", a much looser specification.

**B. Multi-stage (recommended shape).**
- **Stage 1:** a byte-lookup FIR dividing by 32, 1.6384 MHz → 51.2 kHz.
  - Kaiser gives 244–274 taps (pass 6.4 kHz, stop 44.8 kHz). That matches XMOS's shipping 256-tap ÷32 first stage.
  - That is 31–35 lookups per output, 1.6–1.8 M lookups/s, with a 31–35 KB int32 table.
- **Stage 2:** a half-band FIR dividing by 2 (51.2 → 25.6 kHz). About 21–23 taps, roughly 12 non-zero, so about 0.3 M multiply-accumulates (MAC) per second.
- **Stage 3:** a FIR dividing by 2 (25.6 → 12.8 kHz). About 82–92 taps, so about 1.1–1.2 M MAC/s.
- **Total:**
  - At the P4 float rate of 5.2 cycles/MAC and 2–3 cycles per lookup: **10–13 M cycles/s, about 3.2–4.1 % of one 320 MHz core**.
  - With an int32 fixed-point MAC at about 1 cycle: 4.5–7 M cycles/s, about 1.4–2.1 %.
  - These are estimates. Cycles per lookup on S31 were not measured.

**C. Bit-serial CIC (order 4–5) in C, then FIRs.**
- About 5 additions per input bit, roughly 8.2 M additions/s, plus bit extraction: an estimated 15–25 M cycles/s (5–8 %).
- Its gain over B is that it needs no tables. A CIC of order 5 at R = 128 needs 37-bit registers (§3.1).

**Cross-check against Teensy.** Teensy measured 849 cycles per output (0.39 × 96 MHz / 44,117 Hz), which is about 13 cycles per lookup including its interrupt and flash wait states. At 13 cycles per lookup, B's stage 1 would cost about 21–23 M cycles/s, roughly 7 % of one core. That is the pessimistic end.

## 4. Production precedent (question 4)

- **Software PDM decimation with >16-bit output ships on XMOS [INFERENCE].** lib_mic_array outputs 32-bit PCM in software on xcore (§3.2, FACT), and XMOS sells it for production designs.
  - The miniDSP UMA-8 USB mic array (XMOS, seven MEMS mics) is one product built that way, from search snippets only (audioXpress, Circuit Cellar). Its output bit depth is **UNVERIFIED**.
- **No music visualiser was found that decodes PDM in software for more than 16 bits.**
  - **WLED Audio Reactive** (kno.wled.ge/advanced/audio-reactive, read 24 Nov 2026) **[FACT]**:
    - "PDM is supported on Classic ESP32 and ESP32-S3 only".
    - "ESP32-S2 — I2S digital microphones only (no PDM)"; "ESP32-C3 — I2S digital microphones only".
    - Those are the chips without a hardware PDM-to-PCM filter. WLED did not write a software decimator for them **[INFERENCE]**.
    - A WLED forum reply says this is because S2 and C3 "don't support the PDM 'decoding' in hardware". That reply is snippet-only, UNVERIFIED.
  - **Emotiscope 2.0** (Lixie Labs, ESP32-S3 visualiser), local copy `~/Workspace_Management/Software/ESv2.0/Emotiscope-2.0/main/microphone.h`, read only:
    - it uses a standard 3-wire I2S mic (LRCLK/BCLK/DIN, pins 35/36/37) at `SAMPLE_RATE 12800`, the same rate as K1;
    - `>> 14` with clamp ±131072 and `recip_scale = 1.0/131072.0 // max 18 bit signed value`, so 18-bit input converted to float;
    - it keeps a 6.4 kHz half-rate history.
    - In this local copy the I2S read is stubbed ("I2S stubbed for API compatibility"), and the exact mic part is not named in the file.
- **What >16 bits gained:** no published A/B result was found for a visualiser. For voice arrays, XMOS's 32-bit output supports beamforming and AEC. A benefit figure for visualisation is UNVERIFIED.

## 5. Bench checks that decide it (cheap, no oscilloscope)

1. **Where does the current 16-bit hardware path sit?**
   - Record 10 s in a quiet room and compute the RMS in LSB.
   - Record a known level, ideally a 94 dB SPL calibrator, or a phone tone measured against a reference.
   - If 94 dB SPL reads about −36 dBFS and the quiet-room RMS is about 1–2 LSB, the loss is the ≈5 dB in §0.
   - If 94 dB SPL reads well below −36 dBFS, the hardware is throwing away headroom, and the software decode gains that many dB on top.
2. **Raw bit order.** Capture raw data with a 1 kHz tone playing. Decimate it in software once reading each 16-bit word MSB-first and once LSB-first. The wrong order gives broadband noise; the right order gives a clean 1 kHz line.
3. **Raw clock mapping.** Count bytes per second from `i2s_channel_read` in raw mono mode. PDM bit rate = bytes/s × 8. Compare that with `sample_rate_hz` to see whether the pin runs at 1× or 2×. This assumes only one slot (left) is stored. If the hardware stores both slots in mono raw mode, halve the figure; check that the data has no interleaved idle words.
4. **The 3 dB clock option.** Run the hardware PCM path at 25.6 kHz with DSR_16S and APLL (PDM clock 3.2768 MHz, inside the 2.9–3.3 MHz band), then decimate ÷2 in software. This gets the mic's +3 dB SNR band and a quantisation floor of −101.1 dBFS after ÷2, without writing a full decoder **[INFERENCE]**. The clock duty cycle must be 48–52 % at this frequency (Table 4).

## 6. Not found or unverified

- IM69D130 modulator order, and Infineon's recommended decimation: not in Rev 1.0, and no Infineon app note found.
- Cortex-M cycle figures for ST PDM2PCM (UM2372) and AN5027: st.com blocked or timed out from this machine. The numbers in §3.2 are search snippets only.
- A Raspberry Pi RP2040 "~44 cycles per input sample" figure appeared only in a search summary and was dropped.
- ESP-DSP figures for S31 itself: none. P4 numbers are used as a proxy.
- ST PDM2PCM header on GitHub (`pdm2pcm_glo.h`): both tried paths returned 404, so its output-width option is not checked.

## Sources

- Infineon IM69D130 datasheet Rev 1.0, 2017-12-19: https://www.infineon.cn/content/dam/infineon/row/public/documents/24/49/infineon-im69d130-datasheet-en.pdf (pp.1, 5, 7, 8)
- Infineon IM69D120 page (16-bit quote; snippet only): https://infineon.com/cms/en/product/sensor/mems-microphones/mems-microphones-for-consumer/im69d120
- Local ESP-IDF: `~/esp/esp-idf-v6.1/components/{soc/esp32s31,esp_driver_i2s,esp_hal_i2s,esp_system/port/soc/esp32s31}` and `docs/en/api-reference/peripherals/i2s.rst` (lines cited inline)
- ESP-DSP: https://raw.githubusercontent.com/espressif/esp-dsp/master/docs/en/esp-dsp-benchmarks.rst ; `/CHANGELOG.md` ; `/modules/fir/include/dsps_fir_platform.h`
- XMOS lib_mic_array (develop): https://github.com/xmos/lib_mic_array (`doc/rst/src/decimator_stages.rst`, `doc/rst/src/resource_usage.rst`, `tests/signal/profile/*.rst`)
- Teensy Audio: https://raw.githubusercontent.com/PaulStoffregen/Audio/master/input_pdm.cpp
- OpenPDMFilter: https://github.com/ArmDeveloperEcosystem/microphone-library-for-pico/tree/main/src/OpenPDM2PCM
- TI SPRAC51: https://www.ti.com/lit/pdf/sprac51
- ST AN3998 (mirror): https://robu.in/wp-content/uploads/2018/07/STMicroelectronics.Application_Note_4.pdf
- T. Verbeure: https://tomverbeure.github.io/2020/12/20/Design-of-a-Multi-Stage-PDM-to-PCM-Decimation-Pipeline.html
- R. Lyons, CIC guide: https://www.dsprelated.com/showarticle/1337.php
- Wikipedia, Delta-sigma modulation: https://en.wikipedia.org/wiki/Delta-sigma_modulation
- WLED PDM support (read): https://kno.wled.ge/advanced/audio-reactive/
- miniDSP UMA-8 (snippet only): https://www.audioxpress.com/article/minidsp-introduces-uma-8-usb-microphone-array-for-voice-activated-applications
- Kaiser FIR length estimate: standard textbook formula (e.g. Oppenheim & Schafer, *Discrete-Time Signal Processing*); not re-read in this session

## Changelog

- 2026-11-24, agent:claude: first version (scoping research; read-only).
