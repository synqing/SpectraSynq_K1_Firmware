// K1 Bloom Hybrid motion (bench A/B mode, 26 Nov 2026). NOT a product mode: the look needs
// the Captain's sign-off (SB-MainRPL/_scratch/20261126-phase3/S31-MIGRATION.md, row 2).
//
// Ported from the Main RPL (S3) learning, onto the Bloom motion the S31 really runs
// (effects/k1_bloom_motion.h: 128-pixel donor history, one pixel every 6000 us, sqrt warp,
// linear fade, additive Prism, visible half = image[0..63]). Two changes, each on its own
// switch bit, acting in mode LIGHT_MODE_BLOOM_HYBRID only:
//
//   bit 1 (C2)  after the fade, the half the mirror discards (image[64..127]) is zeroed, so
//               Prism cannot copy 0.5-0.77 s old, unfaded history back into the centre as a
//               returning "V".
//   bit 2 (C1)  one pixel every 3000 us instead of 6000 us. On the S3 this was "step on
//               every render instead of every second render" at 333 renders a second, i.e.
//               6 ms -> 3 ms per pixel. The S31 motion is clocked by time, not by renders
//               (its render rate is about 127-198 a second and varies), so the port halves
//               the period; "every render" copied literally would be SLOWER than Bloom here.
//   bit 4       warp pow 0.75 instead of sqrt, in the Hybrid's OWN table (the S3 shared one
//               table at first, which let this bit change original Bloom: fixed in p17).
//
//   :bloom_fix=N   0..7, RAM only; a restart returns to 3 (C1 + C2). 0 = Bloom's motion.
//   :bloom_fix     prints the current value.
//
// Bloom, Bloom Fast and Bloom Response never read the switch or the Hybrid table.
// Bench-only: compiled only with K1_BLOOM_HYBRID_V1 (env k1_s31_zero_bench_bloomlab).
#pragma once
#include <stdint.h>

#ifdef K1_BLOOM_HYBRID_V1
#include <FastLED.h>
struct K1BloomMotion;

uint8_t k1_bloom_hybrid_fix();
void k1_bloom_hybrid_set_fix(uint8_t fix);
// Same contracts as bloom_advance / bloom_canvas in k1_bloom_motion.h.
void k1_bloom_hybrid_advance(K1BloomMotion& state, uint32_t now, CRGB input);
void k1_bloom_hybrid_canvas(const K1BloomMotion& state, float prism_count, CRGB image[128]);
bool k1_bloom_hybrid_dispatch(const char* command_type, char* command_data);
// :bloom_colour=N  0 or 2, RAM only; a restart returns to 0 (off: not proven on this firmware, see the .cpp). 2 = note novelty (k1_bloom_donor_colour.h BloomNovelty)
// in Bloom, Bloom Response and Bloom Hybrid. 0 = the colour before 27 Nov 2026. (Value 1, the palette travel of the
// Main RPL's switch, is this firmware's own auto colour shift and needs no switch here.)
uint8_t k1_bloom_colour();
#endif
