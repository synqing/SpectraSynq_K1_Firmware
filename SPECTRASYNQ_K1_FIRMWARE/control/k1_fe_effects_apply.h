// SPDX-License-Identifier: Apache-2.0
// Copyright 2025-2026 SpectraSynq
//
// k1_fe_effects_apply.h - Bottom-edge (secondary) field writes for the Tab5 Effects v1 receiver
// (network/k1_fe_dashboard_fe.cpp, fx_set). They are control-path writes, like the serial and
// encoder setters for the same globals, so they live under control/: the tunable registry
// generator (scripts/tools/gen_tunables.py) treats assignments under network/ as per-frame
// state and would drop these six parameters from the runtime registry.
//
// Callers pass final values: grid-to-unit conversion (k1fx::unit_value / prism_value, the
// fast-math-safe double divide), range validation, the Prism master override and any
// save_config_delayed() stay in the binding. Bottom values are RAM-only, as before.
#pragma once

#include "globals.h"

namespace k1fe_fx {

inline void set_secondary_mood(float v) { SECONDARY_MOOD = v; }
inline void set_secondary_chroma(float v) { SECONDARY_CHROMA = v; }
inline void set_secondary_saturation(float v) { SECONDARY_SATURATION = v; }
inline void set_secondary_prism_count(float v) { SECONDARY_PRISM_COUNT = v; }
inline void set_secondary_contrast(float v) { SECONDARY_SQUARE_ITER = v; }
inline void set_secondary_reverse(bool on) { SECONDARY_REVERSE_ORDER = on; }
// Performance v1 Waveform Trail Speed (0-240), same control-path rule (c10, 6 Dec 2026).
inline void set_waveform_shift_rate(float v) { VP_WAVEFORM_SHIFT_RATE = v; }

}  // namespace k1fe_fx
