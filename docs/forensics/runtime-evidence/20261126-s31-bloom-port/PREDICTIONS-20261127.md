---
abstract: "Predictions and pass/fail lines for the 27 Nov 2026 run that closes the open S31 Bloom measurements at reference 22.5 counts. Written 02:57 AWST (Perth time), before any cell of this run ran. Results go in RESULT.md, never back into this file."
---

# Predictions, written before the cells ran (27 Nov 2026, 02:57 AWST)

Unit: bench S31-Zero, MAC `1c:29:04:d0:af:fa`, build `k1_s31_zero_bench_bloomlab` @ `09a921c9` (read back 02:54).
Runner: `tools/bl2_cell.py` through the continuous logger `tools/bl_logd.py`. Reference 22.5 counts in every cell,
sent and read back per cell. A cell is VOID (re-run, up to 3 times, then diagnosed) if the traced mode is wrong, the
reference read back is not 22.5, the volume is not 38 (music cells), a dump is incomplete, or the unit restarted.

## A1. Code reading (done before A2; file and line)

The reference is used in exactly two lines, `audio/k1_audio_snapshot.cpp:51-52`:
`bloom_response_level = silence ? 0 : rms / reference` and `bloom_pulse = silence ? 0 : min(1, rms / reference)`.
Readers: `effects/light_mode_bloom.cpp:9` (Bloom mode 3, Bloom Hybrid mode 40 use `bloom_pulse`; Bloom Response
mode 39 uses `bloom_response_level`), and `effects/light_mode_snapwave.cpp:119`
(`input_silent = snap.bloom_response_level == 0.0f`).

Both earlier statements are true and do not conflict:
- the reference does feed Snapwave's silence test, but the test is "equals zero", and `rms / reference` is zero only
  when the silence gate is closed or the hop RMS is exactly zero, whatever the (positive) reference is. So the
  reference cannot change Snapwave's result.
- with the silence gate CLOSED the Bloom pulse is zero whatever the reference is.
What the earlier report got wrong by omission: "silent room" and "silence gate closed" are not the same thing. With
the gate OPEN in a quiet room (hops about 1 count) the pulse is 1 / 22.5 = 0.044 and the deposit is
127.5 x 0.044^2 = 0.25 of 255, which rounds to 0 or 1. So at 22.5 a quiet room with an open gate could show a
1-level glimmer in Bloom, Hybrid and Bloom Response; at 128 it could not. That is the case A2 can catch.

## A2. Silence at 22.5 (30 s, no playback), modes 3 (Bloom), 40 (Hybrid), 39 (Bloom Response), 22 (Snapwave)

- Prediction: the silence gate is closed for every hop, and both edges are black in every traced frame, in all four.
- PASS (per mode): every traced frame black on both edges AND the room was quiet.
- Quiet room: at most 0.5 % of hops at or above 4.0 counts. Otherwise the cell is VOID (loud room), not a fail.
- FAIL: any non-zero pixel on either edge in a quiet room. Report the gate state of the hops around it.

## C1. Bloom (3) and Bloom Hybrid (40) at 22.5 on dense, mid, sparse; volume 38; camera + LED data

Only the mode differs inside a pair: same file from its start, same volume, same reference, same palettes (lower
edge saved value 9), same Prism 0, same camera position. The recorder cannot lock exposure (stated limit).
- Predicted from the hop logs recorded at volume 38 on 26 Nov (share of hops with pulse = 1, i.e. RMS >= 22.5):
  dense 4.9 %, mid 4.9 %, sparse 0.9 %. Predicted loud-moment (95th percentile) deposit 125 / 125 / 75 of 255.
- "Brightest LED value": the largest primary-edge value sent in the cell, and its 95th percentile over frames.
- "How often the light sits at maximum": share of traced frames whose brightest primary-edge value is at least
  98 % of CEILING, where CEILING is the largest primary-edge value seen in any of the six cells. Reported beside the
  share of hops with RMS >= 22.5 in that cell's own hop log. The 26 Nov check showed the hop share over-predicts
  frames at the ceiling several times over (4.3 % against 0.5 %); the same direction is expected here.
- Expected CEILING: about 56 (a full deposit is 127 of 255 at Contrast 2, times the output scaling seen on 26 Nov).
- PASS for C1: all six cells valid. There is no pass/fail on the look: that is the Captain's pick on the pick page.
- Light-show law check to report, not to judge: law 4 ("never a gap") against Hybrid's dark share. On 26 Nov the
  agent scored "darker between hits" as a point FOR Hybrid; under the law a plate that goes dark between hits can
  read as broken. The pick page asks the Captain; the numbers are given both ways.

## C2. Current on the dense track at 22.5, Bloom and Hybrid

Only from a real instrument in the LED supply line. If none can be read from this Mac: BLOCKED ON HARDWARE. No estimate.

## D. Self-restart of 26 Nov about 21:43

Hypotheses to test against logs (none is a finding yet): (H1) a tool opened the serial port and the USB bridge reset
the chip; (H2) USB power event; (H3) firmware panic or watchdog; (H4) brown-out under LED load.
The unit reports `POWERON` to `:reset_reason` now (uptime 3 h 27 min at 02:54, i.e. booted 23:26 at the last flash),
so the 21:43 reason is no longer readable from the unit.
