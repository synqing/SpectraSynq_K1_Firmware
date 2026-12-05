#pragma once

// Canonical hop commit. Include from i2s_audio.h AFTER audio_response_gain_apply_sample
// and after globals.h so waveform[] / sample_window / waveform_fixed_point are visible.
// Microphone acquisition keeps its in-place tail; USB calls this after filling int16[96]
// with no IM69 gain, no DC subtract, and no SENSITIVITY / loud-guard.

#include <math.h>
#include <stdint.h>
#include <stdlib.h>

#ifndef K1_USB_AUDIO_HOP_SAMPLES
#define K1_USB_AUDIO_HOP_SAMPLES 96u
#endif

#if K1_PCM1808_LINE_SWITCH
// Line hop peak for the level envelope only (full-band, or high-passed with :line_hpf=1).
// Written by k1_audio_commit_canonical_frame, read by k1_usb_update_waveform_peak_envelope.
static float k1_line_env_peak = 0.0f;
#endif

// Waveform-family effects key off waveform_peak_scaled, which the microphone
// tail computes via follower + attack/release. USB returns before that tail,
// so the hop commit must run the same envelope with USB floor = 0.
static inline void k1_usb_update_waveform_peak_envelope(void) {
  static bool s_usb_env_started = false;
#ifdef K1_USB_FORCE_PRESENT_DIAGNOSTIC
  // K1_USB_FORCE_PRESENT_DIAGNOSTIC: forces silence=false so peak-path effects
  // (e.g. waveform/VU) can activate during bench smoke tests without USB digital
  // silence semantics being implemented. This is a peak-path bypass, NOT complete
  // USB silence detection. Full USB silence requires: valid_stream + host_mute_off
  // + hop RMS/peak below threshold + hysteresis + minimum quiet-frame count.
  // PROBE ENV ONLY — must never appear in k1_hardware or any production build.
  silence = false;
  silent_scale = 1.0f;
#else
  // Without K1_USB_FORCE_PRESENT_DIAGNOSTIC, silence state is not overridden here.
  // USB digital silence (full FSM) is not implemented in this probe; this path
  // leaves silence/silent_scale as-is. Extend this block when implementing
  // complete USB silence detection (K1_USB_SILENCE_SEMANTICS_V1 or equivalent).
#endif

#if K1_AGC_DT_CLOCK_V1
  static int64_t follow_dt_last_us = 0;
  const float follow_dt_s = k1_agc_measure_dt_s(&follow_dt_last_us);
  const float follow_attack_a = k1_alpha_from_tau_s(follow_dt_s, K1_FOLLOW_TAU_ATTACK_S);
  const float follow_release_a = k1_alpha_from_tau_s(follow_dt_s, K1_FOLLOW_TAU_RELEASE_S);
#ifdef K1_PEAK_ASYM_ENV
  const float peak_attack_a = k1_alpha_from_tau_s(follow_dt_s, K1_PEAK_TAU_ATTACK_SNAP_S);
  const float peak_release_a = k1_alpha_from_tau_s(follow_dt_s, K1_PEAK_TAU_RELEASE_SNAP_S);
#else
  const float peak_attack_a = k1_alpha_from_tau_s(follow_dt_s, K1_PEAK_TAU_ATTACK_SYM_S);
  const float peak_release_a = k1_alpha_from_tau_s(follow_dt_s, K1_PEAK_TAU_RELEASE_SYM_S);
#endif
#else
  const float follow_attack_a = 0.25f;
  const float follow_release_a = 0.005f;
#ifdef K1_PEAK_ASYM_ENV
  const float peak_attack_a = 0.65f;
  const float peak_release_a = 0.15f;
#else
  const float peak_attack_a = 0.25f;
  const float peak_release_a = 0.25f;
#endif
#endif

  float drive = max_waveform_val_raw;
#if K1_PCM1808_LINE_SWITCH
  if (k1_fe_audio_line_active()) drive = k1_line_env_peak;  // high-passed when :line_hpf=1
#endif
  if (drive < 0.0f) {
    drive = 0.0f;
  }
#if K1_PCM1808_LINE_SWITCH
  // FE line-in floor (4 Dec 2026). The microphone tail normalises (raw - SSL), so the level falls
  // between hits and Waveform Tempo's picture can reach toward the middle. Line-in had no floor:
  // its level stayed at 0.74-1.0 and the picture stayed at the strip ends (G02 render traces,
  // 4 Dec 2026). Line-in has no room noise to measure, so its floor follows the programme:
  // k1_fe_line_env_floor x the 2 s follower of the line hop peak (measured above the lowest GDFT
  // bin, see k1_audio_commit_canonical_frame). Same follower time constants as the level; no long
  // memory, so a quieter passage is never held dark.
  // k1_fe_line_abs_floor additionally keeps the floor at the line noise bound K1_LINE_PRESENCE_FLOOR
  // (idle hiss is not drawn), off by default: at a low source volume music sits at that bound and
  // the picture goes dark (14 % Mac headphone volume, render trace Q70).
  // AFE2-S7 (5 Dec 2026), :line_cfg=nf,<counts> > 0: the absolute floor is the line's own noise bound
  // ABOVE 110 Hz, measured on the board (the microphone's SSL idea with line-in's number), and the hop
  // peak is taken from the unity-trim hop scaled to canonical counts, so it keeps its fractional part.
  // K1_LINE_PRESENCE_FLOOR (13) is a full-band bound set by the line's idle offset below 110 Hz (G02 idle,
  // 5 Dec: 46 counts rms at unity full-band, 0.5 above 110 Hz), so it is not the bound of this peak.
  const float line_nf = k1_fe_line_nf;
  const float line_abs_floor_val = (line_nf > 0.0f) ? line_nf : float(K1_LINE_PRESENCE_FLOOR);
  static float s_line_raw_follower = 0.0f;
  const bool line_floor_on = k1_fe_audio_line_active() && k1_fe_line_env_floor > 0.0f;
  const bool line_abs_floor_on = line_floor_on && (k1_fe_line_abs_floor || line_nf > 0.0f);
  if (k1_fe_audio_line_active()) {
    if (s_line_raw_follower < 1.0f) s_line_raw_follower = (drive > 1.0f) ? drive : 1.0f;
    s_line_raw_follower += (drive - s_line_raw_follower) *
        ((drive > s_line_raw_follower) ? follow_attack_a : follow_release_a);
  }
  if (line_floor_on) {
    float line_floor = k1_fe_line_env_floor * s_line_raw_follower;
    if (line_abs_floor_on && line_floor < line_abs_floor_val) {
      line_floor = line_abs_floor_val;
    }
    drive = (drive > line_floor) ? (drive - line_floor) : 0.0f;
  }
#endif
  drive *= k1_audio_response_gain_effective();
  max_waveform_val = drive;

  if (!s_usb_env_started) {
#if !K1_PCM1808_LINE_SWITCH
    CONFIG.SWEET_SPOT_MIN_LEVEL = 0;
#endif  // FE: the mic returns on unplug and CONFIG may be saved; keep its calibrated floor.
    max_waveform_val_follower = (drive > 1.0f) ? drive : 1.0f;
    waveform_peak_scaled = 0.0f;
    s_usb_env_started = true;
  }

  if (max_waveform_val > max_waveform_val_follower) {
    max_waveform_val_follower += (max_waveform_val - max_waveform_val_follower) * follow_attack_a;
  } else if (max_waveform_val < max_waveform_val_follower) {
    max_waveform_val_follower -= (max_waveform_val_follower - max_waveform_val) * follow_release_a;
  }
#if K1_PCM1808_LINE_SWITCH
  // As the microphone tail floors its follower at SSL: a 1-3 count wobble above the noise bound
  // must not normalise to full scale.
  if (line_abs_floor_on && max_waveform_val_follower < line_abs_floor_val) {
    max_waveform_val_follower = line_abs_floor_val;
  }
#endif
  if (!isfinite(max_waveform_val_follower) || max_waveform_val_follower < 1.0f) {
    max_waveform_val_follower = 1.0f;
  }

  float waveform_peak_scaled_raw = max_waveform_val / max_waveform_val_follower;
  if (!isfinite(waveform_peak_scaled_raw) || waveform_peak_scaled_raw < 0.0f) {
    waveform_peak_scaled_raw = 0.0f;
  }
#if K1_PCM1808_LINE_SWITCH
  // With the floor on, line-in follows the microphone tail, which does not clamp here (consumers
  // clamp); USB and line-in with the floor off keep the clamp.
  if (!line_floor_on && waveform_peak_scaled_raw > 1.0f) {
#else
  if (waveform_peak_scaled_raw > 1.0f) {
#endif
    waveform_peak_scaled_raw = 1.0f;
  }

#if K1_PCM1808_LINE_SWITCH && K1_AFE2_V1
  // AFE2-S7 (5 Dec 2026), line-in only. The envelope alone renormalises every 2 s, so in the waveform modes
  // (dot at middle + level x half-strip, trail scrolling outward) the waves reached the MIDDLE when the music
  // got quieter and were pulled to the EDGES when it got loud (Loreen: breakdown 0.26 from the middle, return
  // 0.70-0.82; G02 render traces, 5 Dec 2026; picture docs/forensics/runtime-evidence/20261205-line-in-afe2-s7/pictures/waveform_tempo_drop_inverted.png).
  //   :line_cfg=level,1  published level = envelope x how_much (tried 5 Dec: worse, kept for comparison)
  //   :line_cfg=level,2  "tension" (Captain's pick, 5 Dec 2026: flip it, all waveform modes): published level =
  //                      1 - 0.9 x how_much x envelope. Loud sections and drops (how_much ~1) push each beat toward
  //                      the middle; quiet sections (how_much small) hold the waves near the edges; the line meter's
  //                      quiet flag gives 0 (dark). Never below 0.1 in music, above every mode's presence floor.
  // The envelope keeps its own unscaled state.
  static float s_line_env_state = 0.0f;
  const bool line_level = k1_fe_audio_line_active() && k1_fe_line_level != 0 && k1_fe_line_afe && k1_afe2_line_ready;
  if (line_level) waveform_peak_scaled = s_line_env_state;
#endif
  if (waveform_peak_scaled_raw > waveform_peak_scaled) {
    waveform_peak_scaled += (waveform_peak_scaled_raw - waveform_peak_scaled) * peak_attack_a;
  } else if (waveform_peak_scaled_raw < waveform_peak_scaled) {
    waveform_peak_scaled -= (waveform_peak_scaled - waveform_peak_scaled_raw) * peak_release_a;
  }
#if K1_PCM1808_LINE_SWITCH && K1_AFE2_V1
  s_line_env_state = waveform_peak_scaled;
  if (line_level) {
    if (k1_fe_line_level == 2) {
      float e = s_line_env_state;
      if (!(e >= 0.0f)) e = 0.0f;
      if (e > 1.0f) e = 1.0f;
      waveform_peak_scaled = k1_afe2_line.quiet ? 0.0f : (1.0f - 0.9f * k1_afe2_line.how_much * e);
    } else {
      waveform_peak_scaled = s_line_env_state * k1_afe2_line.how_much;
    }
  }
#endif
}

static inline void k1_audio_commit_canonical_frame(const int16_t samples[K1_USB_AUDIO_HOP_SAMPLES],
                                                   uint32_t frame_time_ms) {
  (void)frame_time_ms;
  const uint16_t n = CONFIG.SAMPLES_PER_CHUNK;
  waveform_history_index++;
  if (waveform_history_index >= 4) {
    waveform_history_index = 0;
  }

  uint32_t peak = 0;
#ifdef K1_FE_BLOOM_PITCH_PULSE
  float sum_squares = 0.0f;
#endif
  for (uint16_t i = 0; i < n; i++) {
    waveform[i] = samples[i];
#ifdef K1_FE_BLOOM_PITCH_PULSE
    sum_squares += float(samples[i]) * float(samples[i]);
#endif
    if (waveform_history != nullptr) {
      waveform_history[waveform_history_index][i] = waveform[i];
    }
    const uint32_t a = (uint32_t)abs((int)waveform[i]);
    if (a > peak) {
      peak = a;
    }
  }
#ifdef K1_FE_BLOOM_PITCH_PULSE
  k1_fe_bloom_input_rms_counts = n ? sqrtf(sum_squares / n) : 0.0f;
#endif
#if K1_PCM1808_LINE_SWITCH
  // FE line-in (4 Dec 2026): the level envelope's hop peak is measured above the lowest GDFT bin,
  // as K1_AP_SUBSONIC_HPF_V1 does for the microphone ("measure the peak on the band we actually
  // use"). On line-in, sub-bass fills the gaps between kicks in an EDM drop and pins the level
  // high, so the picture moved outward at the drop (G02 render traces, Waveform Tempo inner edge
  // build-up / drop: line 0.80 / 0.86; line with one filter stage and a 0.40 floor 0.62 / 0.60).
  // PROVISIONAL: tuned against a microphone take through MacBook speakers, which lose sub-bass; the
  // Captain's 24 Nov room take (Bose) did not, and no reference for the correct picture exists yet. Only
  // k1_line_env_peak is filtered: max_waveform_val_raw stays full-band (Waveform Fast and Hybrid
  // gate on it), waveform[] is untouched (GDFT, colour, tempo, VU unchanged), and the filter has
  // its own state (the microphone's K1_AP_SUBSONIC_HPF_V1 state is not shared). One-pole,
  // a = fs / (fs + 2 pi fc), fc = 55 Hz x 2^(NOTE_OFFSET / 12), recomputed when NOTE_OFFSET moves.
  // RAM switch :line_hpf=0|1.
  k1_line_env_peak = (float)peak;
  if (k1_fe_audio_line_active() && k1_fe_line_hpf) {
    static float s_line_hpf_a = 0.0f;
    static float s_line_hpf_x1 = 0.0f;
    static float s_line_hpf_y = 0.0f;
    static int16_t s_line_hpf_note_offset = -32768;
    if (s_line_hpf_note_offset != (int16_t)CONFIG.NOTE_OFFSET || s_line_hpf_a <= 0.0f) {
      s_line_hpf_note_offset = (int16_t)CONFIG.NOTE_OFFSET;
      const float fs = (float)CONFIG.SAMPLE_RATE;
      const float fc = 55.0f * powf(2.0f, (float)s_line_hpf_note_offset / 12.0f);
      s_line_hpf_a = fs / (fs + 6.2831853f * fc);
      if (!(s_line_hpf_a > 0.0f) || s_line_hpf_a >= 1.0f) {
        s_line_hpf_a = 0.9488f;  // NaN/degenerate guard: the 110 Hz @ 12.8 kHz value
      }
    }
    // Two identical one-pole stages (12 dB/octave): one stage left the drop's release at
    // 0.61 -> 0.59; two gave 0.71 -> 0.57 against the microphone's 0.78 -> 0.51 (render traces).
    static float s_line_hpf2_x1 = 0.0f;
    static float s_line_hpf2_y = 0.0f;
    float hp_peak = 0.0f;
#if K1_PCM1808_CANONICAL
    const bool from_unity = k1_fe_line_nf > 0.0f;   // AFE2-S7: see the floor comment above
    const int16_t *unity = k1_pcm1808_last_unity_hop();
    const float unity_to_canon = (float)K1_PCM1808_CANON_TRIM_Q15 / 32768.0f;
#endif
    for (uint16_t i = 0; i < n; i++) {
#if K1_PCM1808_CANONICAL
      const float x = from_unity ? (float)unity[i] * unity_to_canon : (float)waveform[i];
#else
      const float x = (float)waveform[i];
#endif
      s_line_hpf_y = s_line_hpf_a * (s_line_hpf_y + x - s_line_hpf_x1);
      s_line_hpf_x1 = x;
      const float x2 = s_line_hpf_y;
      s_line_hpf2_y = s_line_hpf_a * (s_line_hpf2_y + x2 - s_line_hpf2_x1);
      s_line_hpf2_x1 = x2;
      const float m = (s_line_hpf2_y < 0.0f) ? -s_line_hpf2_y : s_line_hpf2_y;
      if (m > hp_peak) hp_peak = m;
    }
    k1_line_env_peak = hp_peak;
  }
#endif
  max_waveform_val_raw = (float)peak;
#ifdef K1_AP_SUBSONIC_HPF_V1
  k1_subsonic_hp_wave_fresh = false;  // canonical hops keep the full-band VU
#endif
  // USB has no SSL floor. Drive peak equals raw peak so VU/GDFT still see energy.
  max_waveform_val = (float)peak;

  for (int i = 0; i < SAMPLE_HISTORY_LENGTH - CONFIG.SAMPLES_PER_CHUNK; i++) {
    sample_window[i] = sample_window[i + CONFIG.SAMPLES_PER_CHUNK];
  }
  // AFE2-S7 (5 Dec 2026), :line_cfg=fullres,1: the spectrum analyser reads the line hop at unity trim.
  // The Goertzel drops 6 bits (sample >> 6); at the 1/16 canonical trim a -10 / -20 dB source reaches it
  // as 0 / -1 (desk model, docs/forensics/runtime-evidence/20261205-line-in-afe2-s7/PREDICTIONS.md). Only sample_window
  // (the analyser's input) changes: waveform[], the level envelope, VU and the drawing paths keep the
  // canonical counts they were tuned on.
  const int16_t *analyser_hop = samples;
#if K1_PCM1808_LINE_SWITCH && K1_PCM1808_CANONICAL
  const bool line_fullres = k1_fe_audio_line_active() && k1_fe_line_fullres;
  if (line_fullres) analyser_hop = k1_pcm1808_last_unity_hop();
  k1_gdft_input_shl = line_fullres ? 4u : 0u;   // k1_afe2.h: keeps a quiet line source's low bits
#endif
  for (int i = SAMPLE_HISTORY_LENGTH - CONFIG.SAMPLES_PER_CHUNK; i < SAMPLE_HISTORY_LENGTH; i++) {
    sample_window[i] = audio_response_gain_apply_sample(
        analyser_hop[i - (SAMPLE_HISTORY_LENGTH - CONFIG.SAMPLES_PER_CHUNK)]);
  }

  const SQ15x16 RECIP_32768 = SQ15x16(1.0 / 32768.0);
  for (uint16_t i = 0; i < CONFIG.SAMPLES_PER_CHUNK; i++) {
    waveform_fixed_point[i] = SQ15x16(audio_response_gain_apply_sample(waveform[i])) * RECIP_32768;
  }

  k1_usb_update_waveform_peak_envelope();
  // agc_loudness_norm (K1_STM) is written by the caller (i2s_audio.h USB branch)
  // after this commit, guarded by #ifdef K1_STM, so the value is always in
  // the correct scope and never referenced here without the guard.
}
