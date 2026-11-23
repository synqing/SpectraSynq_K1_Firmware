// Host stub for director/k1_edgemixer.cpp under -DK1_EDGE_PALETTE_HONOUR_V1.
// Device builds use the genuine system/globals.h. This file is never on the
// firmware include path.
#pragma once

struct K1ConfigShim {
  bool PALETTE_MODE_ENABLED;
};

inline K1ConfigShim CONFIG = {true};
inline bool SECONDARY_PALETTE_MODE_ENABLED = true;
// Auto colour-shift phase (device: system/globals.h). The palette-run edge pass
// drifts by it since 2026-11-24; 0 here keeps the host probes deterministic.
inline SQ15x16 hue_position = SQ15x16(0.0f);
