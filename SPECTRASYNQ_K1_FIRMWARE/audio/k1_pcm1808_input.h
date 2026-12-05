#pragma once

#include <stdint.h>

#include "k1_audio_source.h"
#ifdef K1_FE_BOARD_GX
#include "k1_fe_board.h"  // shared physical pin map before generic bench defaults
#endif

#ifndef K1_PCM1808_DIN_PIN
#define K1_PCM1808_DIN_PIN 10
#endif
#ifndef K1_PCM1808_BCLK_PIN
#define K1_PCM1808_BCLK_PIN 13
#endif
#ifndef K1_PCM1808_LRCK_PIN
#define K1_PCM1808_LRCK_PIN 14
#endif
#ifndef K1_PCM1808_NFC_CS_HOLD_PIN
#define K1_PCM1808_NFC_CS_HOLD_PIN 4
#endif

#define K1_PCM1808_MONO_RIGHT 0
#define K1_PCM1808_MONO_LEFT 1
#define K1_PCM1808_MONO_MID 2
#ifndef K1_PCM1808_MONO_POLICY
#define K1_PCM1808_MONO_POLICY K1_PCM1808_MONO_RIGHT
#endif
#ifndef K1_PCM1808_CANON_TRIM_Q15
#define K1_PCM1808_CANON_TRIM_Q15 32768
#endif
#if K1_PCM1808_CANON_TRIM_Q15 < 1 || K1_PCM1808_CANON_TRIM_Q15 > 32768
#error "K1_PCM1808_CANON_TRIM_Q15 must be in [1,32768]"
#endif

#if K1_PCM1808_PRESENT
void k1_pcm1808_begin();
void k1_pcm1808_poll_telemetry(uint32_t t_now);
#if K1_PCM1808_LINE_SWITCH
void k1_pcm1808_print_telemetry();  // FE: on-demand (:fe_status), never streamed
#endif
int k1_pcm1808_clock_gate_pass();
#if K1_PCM1808_CANONICAL
struct K1PcmCanonicalReadTiming {
  uint64_t wait_start_us;
  uint64_t ready_us;
  uint64_t newest_sample_estimate_us;
  uint64_t oldest_sample_estimate_us;
  uint32_t wait_us;
  uint32_t frames_requested;
  uint32_t frames_read;
  int32_t status;
};
void k1_pcm1808_take_canonical_samples(int16_t *out96, uint32_t t_now);
K1PcmCanonicalReadTiming k1_pcm1808_last_canonical_read_timing();
// The last hop at unity trim (96 samples, 16-bit equivalent of the 24-bit ADC). AFE2-S7.
const int16_t *k1_pcm1808_last_unity_hop();
#endif
#if K1_PCM1808_SHADOW || K1_PCM1808_LINE_SWITCH
void k1_pcm1808_shadow_drain();
#endif
#if K1_PCM1808_SHADOW
void k1_pcm1808_pair_hop_begin();
void k1_pcm1808_pair_hop_end();
void k1_pcm1808_pair_note_mic(const int16_t *samples96, int i2s_ok);
#endif
#ifdef K1_PCM1808_PROBE_V1
bool k1_pcm1808_dispatch(const char *command_type, char *command_data);
#endif
#endif
