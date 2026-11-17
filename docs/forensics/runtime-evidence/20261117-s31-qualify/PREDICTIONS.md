# Predictions, written before each test

Each entry was written before the run it names. Start times are taken from each run's own `session.json` (AWST, 17 Nov 2026); the first versions of these headings carried clock times typed from memory, which were wrong by up to 20 minutes and have been replaced.

## P1: as-found capture (plan `plans/b1-as-found.json`), written before the run, which started at 20:41:08

Source read: `effects/light_mode_waveform_tempo.cpp` at `ef377f2d`, the silence code in
`audio/i2s_audio.h` (lines 1380-1512, the `K1_MIC_IM69D_PDM_V1` branch; `K1_AP_DRIVE_CONTRACT_V1`
is NOT defined in this build, checked in `compile_commands.json`), `audio/k1_audio_snapshot.cpp`.

What the code says the lower edge (secondary, mode 18) does each frame:
- `dark_gate` = (silence and peak < 0.02) or not presence. When true: every pixel x 0.82 per frame,
  nothing new painted. A lit frame is gone in well under half a second.
- When `dark_gate` is false: every pixel x (1 - 0.10 x peak), one new dot painted, and the picture
  scrolls outward at 30 px/s when the silence flag is 0, or at the tempo rate when confidence is
  above 0.30. With the silence flag at 1 and confidence at or below 0.30 the scroll rate is 0.

So a lit frame can only be HELD when, in the same frames, the silence flag is 1, tempo confidence is
at or below 0.30, peak is at or above 0.02 and presence is true. Then nothing scrolls and the fade
is only 0.2 % to 1 % per frame.

HYPOTHESIS H1 (chip-independent logic): the freeze is that state. It needs a sound that lifts
`peak_scaled` to 0.02 or more without breaking the silence latch (the latch releases only when raw
level `rms_raw` passes 0.08, or on the peakiness test).
HYPOTHESIS H2 (transport): the rendered frame keeps changing but the strip is not updated.
HYPOTHESIS H3 (render loop): the secondary render or the whole LED loop stalls.

Predictions for this run:
- P1a. In the quiet parts, with `[AP]` showing `peak_scaled` below 0.02, the lower edge is dark or
  fading out. It does not hold a lit, unchanging picture for more than about 1 s.
  If it does hold one while `peak_scaled` stays below 0.02, H1 as written is wrong.
- P1b. If a held lit picture is seen, the `[AP]` lines in the same seconds show `silence=1` and
  `peak_scaled` at or above 0.02 at some point just before it.
- P1c. While the lower edge is held, the upper edge (primary, mode 3) keeps changing.
- P1d. `[AP]` alone cannot settle H1 against H2/H3: it prints about once a second and carries no
  `vu_level`, presence, `dark_gate` or scroll step. This run establishes the symptom and its timing
  on the image the Captain watched; the per-frame diagnostic comes next.

## P2: freeze reproduction with a steady quiet tone (plan `plans/b2-as-found-quiet-tone.json`), written before the run, which started at 20:47:48

What the as-found run (b1) showed, read from its `[AP]` lines and camera frames:
- The silence flag latches about 5 to 7 s after the last sharp sound and stays latched through
  small sounds. It cleared only at the start of sounds whose raw peak passed about 400
  (`max_raw` 411 to 560), never on level alone: the loudest tone reached `rms_raw` 0.0091, far
  below the 0.08 needed to leave silence by level.
- The lower edge lit up several times while the flag read 1 (30 s, 37 s, 39-40 s, 69 s, 96-98 s,
  145 s), and was dark the rest of the quiet time. No lit picture was held for long in b1.

HYPOTHESIS H1, sharpened: with the silence flag latched and a live sound present (peak at or
above 0.02), mode 18 keeps painting its dot but the scroll rate is 0, so the picture stops
moving. It moves again only when a sharp, loud enough start of a sound clears the flag, and
stops again 5 s later if no further sharp sound arrives.

Predictions for b2 (times in seconds from port open):
- P2a. 36 to 52 s (quiet tone, faded in, flag still 1): `[AP]` shows `silence=1` and
  `peak_scaled` at or above 0.02. The lower edge shows a lit picture that does not travel: two
  compact blobs either side of centre, in the same place from frame to frame.
- P2b. 52 s burst: `silence` goes to 0. For about 5 s the lower edge picture travels outward
  from the centre (wide bands, changing). About 5 to 7 s after the burst `silence` returns to 1
  and the picture stops travelling again, while the quiet tone is still playing.
- P2c. 72 s, quiet tone ends: the lower edge goes dark within about a second.
- P2d. 82 s burst with no tone behind it: a brief flash, then dark.
- P2e. 97 to 122 s, second quiet tone, no burst: lit and not travelling for its whole length.
- If the lower edge travels normally during 36 to 52 s with `silence=1`, H1 is wrong.
  If the quiet tone lifts `peak_scaled` to 0.02 but the edge stays dark, the presence test is
  blocking it and the freeze needs a different sound; that also counts against H1 as written.

## P3: frame-level capture of mode 18 (plan `plans/b3-mode18-on-primary-rtrace.json`), written before the run, which started at 21:04:33 (an earlier attempt at 20:57:20 recorded nothing: the app was not running after the flash)

b2 result against P2: the flag behaved as predicted (latched through the faded-in tone, cleared by
the burst at 52 s, latched again about 5.5 s later; dark within a second of the tone ending). But
the camera could not show whether the picture travels: the tone drove `peak_scaled` to 0.3-0.9,
which puts mode 18's dot near the ends of the strip where a travelling trail and a standing one
look the same. P2a and P2e are therefore UNDECIDED, not confirmed.

This run reads mode 18's frames from the unit itself (render trace, primary edge, about 51
frames a second for 58 s) with quieter sounds, so the dot sits nearer the centre.

- P3a. `:build` reports `git=ef377f2d`.
- P3b. In frames where `[AP]` shows `silence=1` and the edge is lit: lit pixels stay where they
  were painted. Measured travel of the lit pattern between frames 0.2 s apart is under 1 pixel.
- P3c. In frames where `silence=0` and the edge is lit: the pattern travels outward from the
  centre at about 30 px/s (about 6 pixels per 0.2 s), or faster if tempo confidence is above 0.30.
- P3d. After each sound stops, the edge is dark within about half a second (drain at x0.82 a frame).
- If lit pixels travel at 30 px/s while `silence=1`, H1 is wrong.
- This is mode 18 on the PRIMARY edge with the primary's own settings. It tests the mode's logic
  on real microphone input, not the secondary channel's path; that needs the two-edge trace.

## P4: is the once-a-second status print what stalls the lights when nothing reads the port? Written before the control run, which started at 21:30:32

Found by camera with the serial port closed (b8) against the same sound with the port open and read (b9):
port closed, both edges stop changing for about 1.7 s in every 2.6 s (lower edge: longest unchanged stretch 1.60 s,
8 stretches of 0.3 s or more in 20 s); port open, none (longest 0.08 s). Lane C's source audit had flagged that the
S31's USB serial write can block the caller for 0.4 s or more per print when the host is not reading.

HYPOTHESIS H4: the audio task blocks inside the `[AP]` status print (about 480 bytes, once a second) whenever no
program is reading the port. The render loop keeps running on stale audio, so the picture stands still.

Paired control (plan b10): switch the `[AP]` stream off (`:ap_stream=off`; the setting survives the port closing
because the open does not reset this unit), close the port, repeat b8 exactly, then switch the stream back on.
- P4a. With the stream off and the port closed, the lights run continuously through the pulsing tone: no unchanged
  stretch of 0.3 s or more on either edge, and the strongest rhythm in the lower edge is the tone's 5 a second.
- If the stalls are still there with the stream off, H4 is wrong or incomplete (another print, or another cause).

## P5: does a unit that has never had its serial port opened since boot stall? Written before the run, which started at 21:33:07

b10 result against P4: confirmed. Port closed with the `[AP]` stream on: lower edge still for 59.6 % of the time
(longest 1.60 s). Port closed with the stream off: 0 % (longest 0.04 s). Port open and read: 0 %.
Source (arduino-esp32 4.0.0-rc1 `HWCDC::write`): while the host is plugged in but not reading, each write call waits
up to 20 timeouts of the K1's 20 ms setting (0.4 s) and the "connected" state is deliberately left set, so every
later print waits again. The 3.2.0 core on the S3 marks the port not connected after one short wait and stops waiting.

Open question: is "connected" set on a unit whose port nobody has opened since it booted?
Test (plan b11): restart the unit with esptool's watchdog reset (esptool closes the port as the chip restarts), wait
for boot, then repeat the port-closed camera capture b8 without opening the port. Then open the port once, close it,
and capture again.
- P5a (my expectation, low confidence): after a fresh boot with the port never opened, no stalls, because nothing
  has yet marked the port connected. After one open and close, the stalls are back.
- If the fresh-boot capture stalls as well, every unit plugged into a computer is affected from power-on.

## P6, P7, P8: the fixed images on the board. Written at 21:41, before either image was built

b11 result against P5: confirmed. Never opened since boot: no stall (lower edge still 2.2 % of the time, one
0.44 s stretch; upper edge 0 %). After one open and close: stalls back (lower 34.8 %, longest 1.29 s).

P6 (serial stall fix, DEF-004; images `k1_s31_zero_bench_trace2` and `k1_s31_zero_bench_m18live`, plan
`b8-port-closed-tremolo.json` run after the port has been opened and closed, `[AP]` stream at its default, on):
- neither edge stands still for 0.3 s or more during the pulsing tone, and the lower edge's strongest rhythm is the
  tone's 5 a second. If stalls remain, the fix is incomplete.
- the long render-trace download still arrives complete with the 1 ms timeout (its CRC verifies).

P7 (two-edge trace, image `trace2`, mode 18 fix flag NOT set, plan `b5-two-edge-trace.json`):
- secondary edge frames: while `silence=1` with the quiet tone playing, lit in nearly every frame and travelling
  under 1 LED per 0.2 s; in the seconds after the burst (`silence=0`) about 6 LEDs per 0.2 s.
- the camera's lower edge agrees with the secondary trace in lit width over time (correlation 0.8 or more). If the
  trace changes while the camera's lower edge does not, the fault is in the LED output path of that strip.

P8 (image `m18live`, mode 18 fix flag set, same plan):
- secondary edge frames travel at about 6 LEDs per 0.2 s whenever the tone is playing, with `silence` 1 or 0.
- after the tone ends the edge is dark within about half a second, as before.
