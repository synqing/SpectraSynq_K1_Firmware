---
abstract: "Result, 24 Nov 2026: the second S31-Zero (MAC 1c:29:04:d0:b8:92) runs the IM73D122 path on commit 730fb7e9 and records cleanly. A/B against the IM69D130 bench unit, recorded together from one playback in two swapped positions: by the pre-registered rule the IM73D is 'better on the converter limit only'. It lifts the music about 10 dB further above the 16-bit floor and gives cleaner treble, but music above room in the kick and bass bands does not improve. The IM73D's level shifted between passes, and the Captain reported its 3V3 pad torn off and hanging on the trace; the numbers should be repeated once that joint is repaired."
---

# Result: IM73D122 second S31-Zero bring-up and A/B against the IM69D130

## 1. Bring-up: done
| Item | Evidence |
|---|---|
| Unit identity | USB serial / esptool MAC `1c:29:04:d0:b8:92`, `/dev/cu.usbmodem1101` (port names drift; the MAC is truth) |
| Image | env `k1_s31_zero_bench_im73d`, commit `730fb7e9` (dirty=0), `firmware.bin` sha256 `a97ef4a08ea46866984eff77cc4ef01dc85fe7d541232b3c11e8187e87093fa5`, 1,057,104 B; flashed 22:22 AWST by `tools/flash_s31z_im73d.sh` (MAC checked, four regions hash-verified; settings and file system untouched); `flash-im73d-2.txt` |
| Read back | `BUILD: version=40103 git=730fb7e9 epoch=1795530132 env=k1_s31_zero_bench_im73d@esp32s31`; `I2S PDM RX INIT: PASS mic=IM73D122 clk=2 din=1 sel=3 level=1 slot=RIGHT dsr=16S` (`sessions/boot-3`) |
| Wiring | as the Captain stated: DATA GPIO1, CLK GPIO2, LRC/SELECT GPIO3 (driven high). GPIO1-3 have no strap, USB or flash role on the ESP32-S31 (straps 36/37/60/61; USB 33/34; flash 26-32) |
| `[AP]` responds | raw RMS 5-10 counts in the room, 33-36 with the 1 kHz tone (`sessions/bringup-1`) |
| Recorder | 1 kHz tone recorded at 998 Hz, 87 % of the power within 900-1100 Hz, CRC good. Every A/B recording (14 blocks) passed CRC32 and sample count |
| Clock | 1.6384 MHz is inside the IM73D122 Normal-mode band 1.2-1.65 MHz (datasheet Table 5), 11.6 kHz below its top edge |

The first image (`flash-im73d-1.txt`, from the tree before the commit, reads `git=1bcb11ec`) made the pass 1 and pass 2 recordings; the committed image differs only by a preprocessor restructure in `constants.h` (same pins, same flags).

## 2. A/B method
Both units recorded the same playback at the same time (`tools/ab_run.py`: two `sess.py` sessions started together, each pinned by MAC; only one plays). Same decoder on both: 12.8 kHz, DSR_16S, 16-bit mono, RIGHT slot, raw samples before any gain. Pass 1 at the starting positions; the Captain then swapped the boards (pass 2). Pass 3 is a second silent room take. Bose Mini II at macOS volume 50, read back before and after every pass (all 50). Scoring: `tools/ab_analyse.py`; picture: `ab-spectra.png`; all numbers: `ab-numbers.json`.

## 3. Numbers
| | IM73D122 | IM69D130 | IM73D minus IM69D |
|---|---|---|---|
| 1 kHz tone, pos 1 / pos 2 | −48.6 / −50.3 dBFS | −55.6 / −55.5 dBFS | +7.0 / +5.2 dB |
| Night Drive RMS, pos 1 / pos 2 | −61.1 / −53.7 dBFS | −70.8 / −70.0 dBFS | +9.7 / +16.3 dB |
| Night Drive peak, pos 1 | 172 counts (9 bits) | 55 counts (7 bits) | ×3.1 |
| Silent room RMS, takes 1 / 2 / 3 | 12.7 / 11.9 / 19.3 counts | 1.47 / 1.49 / 2.6 counts | +18.7 / +18.0 / +17.4 dB |

Pre-registered rule (`PREDICTIONS.md`), per pass, then the average:

| Criterion | Pass 1 | Pass 2 | Average | Met? |
|---|---|---|---|---|
| Music above room, 20-100 Hz, IM73D minus IM69D | −6.9 dB | +1.5 dB | −2.7 dB | No (needs ≥ +3) |
| Music above room, 100-300 Hz, IM73D minus IM69D | −6.2 dB | 0.0 dB | −3.1 dB | No (needs ≥ +3) |
| IM73D room, 3-6.4 kHz, above 16-bit floor | 31.2 dB | 9.4 dB | 17.8 dB (take 3) | Yes (needs ≥ 6); IM69D: 11.8 / 1.5 / 4.4 |
| Clipping at the loud test | (no IM73D capture) | 0 samples; IM73D peak 1,063 counts = −29.8 dBFS | | Yes, but only about 2.5 s ran at volume 80 before the volume went back to 50 |

Treble music above room (3-6.4 kHz) averaged: IM73D 13.2 dB vs IM69D 11.3 dB. On per-second medians (robust to room events) it is 24.4 vs 13.9 dB.

**Verdict by the rule: "better on the converter limit only".** The IM73D lifts music about 10 dB further above the 16-bit floor (listen gains: ×170 against ×531) and resolves treble the IM69D loses in the converter floor. It does not improve the kick and bass bands the K1 drives from: music above room there was 3 dB worse on average.

## 4. Predictions scored
1. Level +10 ±2 dB: tone +6.1, music +13.0 average. **Missed**, and unstable between passes (below).
2. Room bass also about +10 dB: measured +17 to +18 dB. **Missed**: the IM73D hears the room about 8 dB more than the speaker, in both positions.
3. Bass criterion fails: **held.**
4. Treble floor ≥ 6 dB: **held.**
5. No clipping: **held** on the short loud run.
6. Verdict "better on the converter limit only": **held.**

## 5. What is not explained
- Between passes the IM69D130 stayed within 0.8 dB (tone and music), but the IM73D's music rose about 6 dB while its tone fell 1.7 dB. In pass 2, one speaker gave +5.2 dB on the tone but +14 to +19 dB on the music bands. A position swap cannot do that to one unit only, so the IM73D's own level was not stable.
- The IM73D's room excess (+18 dB) is real sound, not converter errors: its band envelopes follow the IM69D's second by second (correlation 0.86 overall in the treble, 0.73 in quiet stretches) with the same 15.6 / 17.2 Hz lines. Why the room and the speaker scale differently is open.
- The Captain reported at 22:0x AWST that the IM73D board's 3V3 pad is torn off and hanging on its trace. A marginal supply joint is a candidate cause of the unstable level. **[HYPOTHESIS, unverified]**. The unit also dropped off USB twice today (12:40, and 21:53-21:56), the first time before any firmware change.
- Method check: the scorer reproduced the 24 Nov IM69D room numbers within 0.3 dB in four bands and 0.6 dB in 20-100 Hz (pre-registered tolerance 0.3). The old "music over room" figures used a room take that is not on disk (RMS 1.55 counts, not `unit-mic-room`'s 1.79); with that take's stored band shares, the scorer reproduces them within 0.3 dB. Both mics here are scored by the same script, so the A/B differences do not depend on this.

## 6. To firm the numbers
Repair the IM73D 3V3 joint, then run `tools/ab_run.py --kind main` for one pass in each position (volume 50 only; the loud test needs the Captain's go on volume and duration).

## 7. Units left
- IM73D unit `1c:29:04:d0:b8:92`: `k1_s31_zero_bench_im73d` @ `730fb7e9`, registered in `docs/hardware/device-build-registry.md`.
- Bench unit `1c:29:04:d0:af:fa`: untouched apart from recorder commands; still `k1_s31_zero_bench_miccap` @ `c2037d09`; `restore_startup.py verify` at 22:1x: `primary_all_equal: true, secondary_all_equal: true` (`s31-truth/sessions/startup-verify`; previous folder kept as `startup-verify.before-im73d-20261124`).

## 8. Listening files
`listen/IM73D122-nightdrive-mic-listen.wav` and `listen/IM69D130-nightdrive-mic-listen.wav`: pass 1, recorded together, each peak-normalised to −1 dBFS (gain only). The IM73D needed ×170, the IM69D ×531, so the IM69D file carries about 10 dB more amplified floor hiss.

| Date | Author | Change |
|---|---|---|
| 2026-11-24 | agent:claude | Created. |
