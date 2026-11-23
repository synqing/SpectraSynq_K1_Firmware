#pragma once
// BENCH-ONLY A/B switches for the Captain's open decisions 1 and 2
// (docs/forensics/runtime-evidence/20261123-vp-audit/RESULT.md, 2026-11-24).
// Compiled only with K1_VP_AB_V1 (env k1_s31_zero_bench_ab and its simulator twin).
// Never saved; every boot starts on A (false) = today's behaviour.
//
//   VP_AB_EDGE_PALETTE (:vp_ab_edge=true): edge colour modes on a palette find each
//     pixel's palette place as the nearest of 128 palette colours, and drift with the
//     auto colour-shift phase (hue_position).
//   VP_AB_LOWER_OWN (:vp_ab_lower=true): the lower edge uses its own contrast
//     (:secondary_square_iter=N), its own chroma for force-hue, and its own saturation
//     for its prism.
//
// Kept out of globals.h on purpose: scripts/tools/gen_tunables.py scans globals.h and
// ignores #ifdef, so a declaration there would enter the tunables table in builds that
// do not define K1_VP_AB_V1.
#ifdef K1_VP_AB_V1
inline bool VP_AB_EDGE_PALETTE = false;
inline bool VP_AB_LOWER_OWN = false;
inline float SECONDARY_SQUARE_ITER = 1.0f;
#endif
