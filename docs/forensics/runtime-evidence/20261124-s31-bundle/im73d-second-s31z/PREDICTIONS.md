---
abstract: "Pre-registered predictions and decision rule for the IM73D122 (second S31-Zero, MAC 1c:29:04:d0:b8:92) vs IM69D130 (bench unit, MAC 1c:29:04:d0:af:fa) microphone A/B, written 24 Nov 2026 before the first IM73D recording. Not to be edited after the first recording; corrections go in RESULT.md."
---

# Predictions: IM73D122 vs IM69D130 for the K1 (written before any IM73D recording)

## Set-up held equal
Both units: ESP32-S31-Zero, PDM RX at 12.8 kHz, DSR_16S (PDM clock 1.6384 MHz), 16-bit mono, ESP-IDF RIGHT slot
(SELECT high), recorder `:mic_arm` taking raw samples before any gain. IM73D unit: env `k1_s31_zero_bench_im73d`
(DATA GPIO1, CLK GPIO2, SELECT GPIO3 driven high). IM69D unit: env `k1_s31_zero_bench_miccap`, untouched.

## Datasheet facts the predictions rest on
| | IM73D122V01 (v1.00, 2022-08-12) | IM69D130 (v1.0, 2017-12-19) |
|---|---|---|
| Sensitivity at 94 dB SPL | −26 dBFS (Table 3, p. 7) | −36 dBFS (Table 4, p. 7) |
| SNR near 1.6 MHz clock | 71 dB(A) at 1.536 MHz | 66 dB(A) at 1.536 MHz |
| Overload (AOP) | 122 dB SPL | 130 dB SPL |
| Clock band holding 1.6384 MHz | Normal mode 1.2–1.65 MHz (Table 5, p. 8): inside, 11.6 kHz from the top edge | 1.05–1.9 MHz |

Sources: infineon-im73d122-datasheet-en.pdf, infineon-im69d130-datasheet-en.pdf (infineon.com).

## Predictions (numbers are the IM73D minus the IM69D, same placement, averaged over the swap)
1. **Tone and music level: +10 dB** (±2 dB, part tolerance ±1 dB each, plus placement). Night Drive moves from about
   −70.5 dBFS to about −60 dBFS; peak from 56 counts to about 180 counts (about 9 of 16 bits).
2. **Room noise in the bass (20–300 Hz): also about +10 dB**, because at the bench the room's own sound, not the mic,
   sets that floor (the IM69D room sits 24–31 dB above the 16-bit floor there). Both music and room scale together.
3. **So music over room in 20–100 Hz and 100–300 Hz changes by less than 3 dB.** The bass criterion is predicted to FAIL.
4. **Treble (3–6.4 kHz): the room recording rises from +1.7 dB above the 16-bit floor to about +8 to +11 dB**
   (the converter floor stops dominating), so the ≥ 6 dB treble criterion is predicted to PASS. Music over room in
   1–6.4 kHz improves by about 3–8 dB.
5. **No clipping at the loud test**: the Bose Mini II at macOS volume 50–100 at bench distance stays far below the
   IM73D's 122 dB SPL overload; peak stays under 1/4 of full scale.
6. **Predicted verdict: "better on the converter limit only"** (treble and quiet detail, not the kicks and bass).

## Decision rule (copied verbatim in meaning from the brief, section 6; not to be changed)
The IM73 class is "better for the K1" if, at the same placement and volume, averaged over both position swaps:
- music over room improves by **≥ 3 dB in 20–100 Hz and 100–300 Hz**;
- the 3–6.4 kHz room floor sits **≥ 6 dB above** the 16-bit floor during Night Drive;
- no clipping at the loud test.
If neither bass band moves, but the treble improves, it is "better on the converter limit only".

**How each term is measured (fixed now):**
- *Band level*: Welch power spectrum of the raw samples (DC removed), summed over the band.
- *16-bit floor in a band*: rounding noise, 1/12 count² spread evenly over 0–6.4 kHz, times band width / 6400 Hz
  (−101.1 dBFS total), as used for the IM69D baseline (`nightdrive-validation/unit-mic-room/noise-floor.json`).
- *Room floor above the 16-bit floor*: band level of the silent-room recording over that rounding noise. "During
  Night Drive" is read as: the same room, same session, recorded just before the music plays.
- *Music over room*: band level of the Night Drive 1:10–1:51 recording over the band level of the room recording,
  same unit, same session.
- *Clipping*: share of samples at |x| ≥ 32 000 counts in the loud recording; "no clipping" = 0.
- The analysis script must first reproduce the IM69D baseline numbers (room 31.0 / 24.2 / 17.1 / 6.6 / 1.7 dB above
  the floor; music over room 10.4 / 18.6 / 22.6 / 23.5 / 16.3 dB) from the saved WAVs within 0.3 dB, or it is not used.

| Date | Author | Change |
|---|---|---|
| 2026-11-24 | agent:claude | Written before the first IM73D recording. |
