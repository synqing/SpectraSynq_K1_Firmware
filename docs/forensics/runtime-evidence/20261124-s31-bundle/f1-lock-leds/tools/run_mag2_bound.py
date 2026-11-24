#!/usr/bin/env python3
"""Host worst-case mag2 / sqrt probe for K1 lane4 GDFT. Reuses oracle_gdft.py build machinery.
Run: /opt/homebrew/bin/python3.13 run_mag2_bound.py   (from anywhere)"""
import importlib.util, tempfile, subprocess, sys, collections
from pathlib import Path
ROOT = Path(__file__).resolve().parents[6]
spec = importlib.util.spec_from_file_location("o", ROOT/"scripts/regression-harness/golden/oracle_gdft.py")
o = importlib.util.module_from_spec(spec); spec.loader.exec_module(o)
prefix = o.DRIVER[: o.DRIVER.index("int main()")]
MAIN = r'''
#include "k1_gdft_lane4_exact.h"
static long long g_q0max = 0; static int g_q0wrap = 0;
static void fill(int pat, int bin, int ph) {
  const double f = frequencies[bin].target_freq;
  const double kc = floor(0.5 + frequencies[bin].block_size * f / 12800.0) * 12800.0 / frequencies[bin].block_size;
  for (int s = 0; s < SAMPLE_HISTORY_LENGTH; s++) {
    const double t = (double)(SAMPLE_HISTORY_LENGTH - 1 - s);
    const double p = ph * (M_PI / 8.0);
    short v = 0;
    switch (pat) {
      case 0: v = (short)lround(32767.0 * sin(2*M_PI*f/12800.0*t + p)); break;
      case 1: v = (sin(2*M_PI*f/12800.0*t + p) >= 0) ? 32767 : -32767; break;
      case 2: v = (short)lround(32767.0 * sin(2*M_PI*kc/12800.0*t + p)); break;
      case 3: v = (sin(2*M_PI*kc/12800.0*t + p) >= 0) ? 32767 : -32767; break;
      case 4: v = 32767; break;
      case 5: v = (s & 1) ? 32767 : -32767; break;
      case 6: v = -32768; break;
      case 7: v = (s & 1) ? 32767 : -32768; break;
    }
    sample_window[s] = v;
  }
}
int main() {
  CONFIG.SAMPLE_RATE = 12800; CONFIG.NOTE_OFFSET = 12; CONFIG.MOOD = 0.5f; CONFIG.LIGHTSHOW_MODE = 0;
  host_precompute_goertzel_constants(); host_init_spectral_tilt_lut(); noise_complete = true;
  const int SAFE = (int)k1_gdft_nyquist_safe_bin_hi(CONFIG.SAMPLE_RATE, CONFIG.NOTE_OFFSET);
  std::printf("SAFE %d\n", SAFE);
  for (int pat = 0; pat < 8; pat++) {
    const int nph = (pat < 4) ? 16 : 1;
    for (int ph = 0; ph < nph; ph++) {
      // per-pattern windows depend on bin (frequency), so run process_GDFT per bin-specific window is wrong;
      // evaluate each bin on its own window, and compare to real core only on the bin under test.
      for (int bin = 0; bin < SAFE; bin++) {
        fill(pat, bin, ph);
        K1GdftLane4ExactState st; st.coeff_q14 = frequencies[bin].coeff_q14; st.block_size = frequencies[bin].block_size; st.q1 = 0; st.q2 = 0;
        long long pq1 = 0, pq2 = 0; int wrap = 0;
        for (uint16_t n = 0; n < st.block_size; n++) {
          int32_t sample = (int32_t)sample_window[SAMPLE_HISTORY_LENGTH - 1u - n];
          int64_t mult = (int64_t)st.coeff_q14 * (int64_t)st.q1;
          int64_t q0_64 = ((int64_t)sample >> 6) + (mult >> 14) - (int64_t)st.q2;
          if (q0_64 > INT32_MAX || q0_64 < INT32_MIN) wrap++;
          k1_gdft_lane4_exact_step(st, sample);
          long long a1 = llabs((long long)st.q1), a2 = llabs((long long)st.q2);
          if (a1 > pq1) pq1 = a1; if (a2 > pq2) pq2 = a2;
        }
        int64_t ct = ((int64_t)st.coeff_q14 * (int64_t)st.q1) >> 14;
        int64_t mag2 = (int64_t)st.q2*st.q2 + (int64_t)st.q1*st.q1 - ct*(int64_t)st.q2;
        if (mag2 < 0) mag2 = 0;
        float fs = sqrtf((float)mag2);
        // real-core cross-check: run actual process_GDFT on this window, compare bin's stored magnitude
        process_GDFT();
        int match = (magnitudes[bin] == (int32_t)fs);
        std::printf("R %d %d %d %d %u %lld %lld %lld %.9g %d %d %lld\n", pat, ph, bin, (int)st.coeff_q14, (unsigned)st.block_size,
                    pq1, pq2, (long long)mag2, (double)fs, wrap, match, (long long)magnitudes[bin]);
      }
    }
  }
  return 0;
}
'''
o.DRIVER = prefix + MAIN
o.DEFINES = o.DEFINES + ["K1_GDFT_INT64_MAGNITUDE_V1=1","K1_GDFT_INT64_RECURRENCE_V1=1","K1_GDFT_LANE4_V1=1","K1_GDFT_X2_CROSSOVER_BIN=40u","ENABLE_GDFT_HARNESS"]
with tempfile.TemporaryDirectory(prefix="f2_") as td:
    b = o._compile(Path(td)); out = o._run(b)
rows = [l.split() for l in out.splitlines() if l.startswith("R ")]
safe = [l for l in out.splitlines() if l.startswith("SAFE")]
names = ["sine@target","square@target","sine@kcentre","square@kcentre","DC+","alt+-32767","DC-32768","alt 32767/-32768"]
best = collections.OrderedDict()
tot=0; mism=0; wraps=0
for r in rows:
    pat,ph,bin_,c,bs,q1,q2,m2,sq,wr,mt,mag=r[1:]
    pat,bin_=int(pat),int(bin_); m2=int(m2); tot+=1; mism+= (mt=="0"); wraps+=int(wr)
    k=(bin_)
    if k not in best or m2>best[k][0]: best[k]=(m2,names[pat],int(ph),int(bs),int(q1),int(q2),float(sq),int(c))
print(safe, "samples",tot,"core-mismatch",mism,"total q0 wraps",wraps)
print("bin block  maxmag2  worst-input(phase)  peak|q1| peak|q2| sqrt  bound(bs*32768)^2  ratio")
top = sorted(best.items(), key=lambda kv:-kv[1][0])
for b,(m2,nm,ph,bs,q1,q2,sq,c) in top[:8]:
    bound=(bs*32768)**2
    print(f"{b:3d} {bs:5d} {m2:.4e} {nm}(ph{ph}) {q1} {q2} {sq:.6e} {bound:.3e} {m2/bound:.4f}")
mx=max(v[0] for v in best.values()); print("MAX mag2",mx,"ratio to 4.611686e18:",mx/4.611686018e18,"ratio to INT64_MAX:",mx/9.223372036854775807e18)
print("max sqrt", max(v[6] for v in best.values()), "vs 2^31", 2**31, "overall analytic max bound", max((v[3]*32768)**2 for v in best.values()))
print("analytic bound (bs*32768)^2 max / 2^62:", max((v[3]*32768)**2 for v in best.values())/2**62)
