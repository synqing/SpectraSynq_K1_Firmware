// K1 microphone capture (bench diagnostic, 24 Nov 2026).
//
// Records the IM69D130 samples exactly as the firmware receives them from the
// PDM read (im69d_samples_i16, 12.8 kHz, signed 16-bit, BEFORE any gain, AGC or
// DSP) into PSRAM, then dumps them over serial. This is the same buffer the
// emulator fixture fills (k1_emu_fixture_admit), so a capture can be replayed
// through the S31 simulator sample for sample.
//
// Captain, 24 Nov 2026: microphone recording "approved and I personally want to
// hear what the mic actually hears". Bench-only: compiled only with
// K1_MIC_CAPTURE_V1 (env k1_s31_zero_bench_miccap). Never in a shipping env.
//
//   :mic_arm=SECONDS   start recording at the next audio hop (1..300 s)
//   :mic_status        [MICCAP] state=idle|recording|done samples= capacity= ...
//   :mic_dump=1        [MICPCM-BEGIN samples= sr= fmt=s16le crc32=] M,<line>,<hex> ... [MICPCM-END]
#pragma once
#include <stdint.h>

#ifdef K1_MIC_CAPTURE_V1
// Audio owner, once per hop, after the read: n samples of the DSP channel.
void k1_mic_capture_note(const int16_t* samples, uint32_t n);
bool k1_mic_capture_dispatch(const char* command_type, char* command_data);
#endif
