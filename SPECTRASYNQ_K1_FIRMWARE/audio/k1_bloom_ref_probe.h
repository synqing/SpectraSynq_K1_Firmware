// K1 Bloom brightness-reference probe (bench instrument, 26 Nov 2026).
//
// The Bloom deposit brightness is `pulse = min(1, rms / reference)` where `rms` is the
// per-hop RMS of the raw microphone samples (signed 16-bit PCM counts, BEFORE any gain,
// AGC or DSP: audio/i2s_audio.h, k1_fe_bloom_input_rms_counts) and `reference` is a fixed
// 128 counts (audio/k1_audio_snapshot.cpp). This instrument measures what the reference
// should be on this microphone, in its own counts:
//
//   :hoplog_arm=SECONDS   record EVERY hop from the next one (1..300 s): the RMS the pulse
//                         used, the silence gate, and the pulse itself
//   :hoplog_status        [HOPLOG] state=idle|recording|done hops= capacity= ref= ...
//   :hoplog_dump=1        [HOPLOG-BEGIN hops= ...] H,<line>,<hex> ... [HOPLOG-END]
//                         each hop is 4 hex digits, big-endian u16:
//                         bit 15 = silence gate closed, bits 0-14 = round(rms * 4)
//   :bloom_ref=COUNTS     RAM-only reference for the pulse (8..1024; a restart returns to 128)
//
// Bench-only: compiled only with K1_BLOOM_REF_PROBE_V1 (env k1_s31_zero_bench_bloomlab).
// Never in a shipping env. Without the flag the reference is the constant 128 as before.
#pragma once
#include <stdint.h>

#ifdef K1_BLOOM_REF_PROBE_V1
// Reference the Bloom pulse divides by, in raw PCM counts. 128 until :bloom_ref= changes it.
float k1_bloom_ref_counts();
// Audio owner, once per published hop, with the values the pulse was computed from.
void k1_bloom_ref_note_hop(float rms_counts, bool silence_gate);
bool k1_bloom_ref_dispatch(const char* command_type, char* command_data);
// 27 Nov 2026: the 12 note strengths Bloom's colour is chosen from (chromagram_pregate), one record per audio frame
// seen by the render task while a hop log records. Dumped after the hops: [CHROMA-BEGIN frames=N] C,<line>,<hex>
// (16 frames a line, 12 bytes a frame, byte = round(255 * strength)) [CHROMA-END]. Render task only.
void k1_bloom_ref_note_chroma(const float strengths[12]);
#endif
