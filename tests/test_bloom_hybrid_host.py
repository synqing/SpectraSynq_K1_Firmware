"""Pin the S31 Bloom Hybrid bench motion (effects/k1_bloom_hybrid.h + its .cpp) and prove original Bloom is untouched.

The Hybrid source file was renamed during the lane from effects/k1_bloom_hybrid.cpp to
effects/light_mode_bloom_hybrid.cpp (build source filter); the test compiles whichever exists, preferring the new name.

Host only: no device, no serial, no build-system change. The production sources are compiled UNCHANGED with clang++
(-DK1_BLOOM_HYBRID_V1 -DK1_BLOOM_HYBRID_HOST_TEST, ASan + UBSan): the driver TU #includes the Hybrid .cpp, which
includes the unchanged header-only k1_bloom_motion.h, so the static Hybrid warp table (hybrid_warp / s_warp) is
readable without macro tricks. The driver replays a scripted list of (time, deposit) calls and dumps bytes; every
expectation is checked against an INDEPENDENT numpy oracle written here from the stated behaviour, not from the C++
lines (history is modelled as SAMPLING a piecewise-linear input signal at t_restart + k * period, not as the C++
shift loop).

Host FastLED shim (only what the two files use), matched to the FastLED the S31 build compiles,
targets/esp32s31/managed_components/fastled/src (FastLED git 20667c3a, dependencies.lock):
  lerp8by8  = lib8tion.h:293 (single implementation, no variants);
  scale8    = lib8tion/scale8.h:46, nscale8x3 = lib8tion/scale8.h:367, the "+1" form: fastled_config.h:39 sets
              FASTLED_SCALE8_FIXED 1, lib8tion/config.h:142 takes the generic SCALE8_C 1 branch on this (non-ARM,
              non-AVR) target, and no -D override exists in platformio.ini, targets/esp32s31/CMakeLists.txt,
              targets/esp32s31/main or targets/esp32s31/compat;
  CRGB::nscale8 = crgb.cpp:90 (nscale8x3); CRGB::operator+= = crgb.cpp:95 (qadd8, saturating).

PRE-REGISTERED EXPECTATIONS (written before the first run; never edited to match a result).
Engine facts as read in source: history[128], newest at 0; a step shifts one pixel; steps are clocked by elapsed time
(Bloom 6000 us; Hybrid 3000 us with bit 2, else 6000 us); intermediate step deposits are
lerp(previous_input, input, floor(due*256/elapsed)), the step landing on `now` gets `input`; first call or elapsed >
24000 us restarts (history zeroed, [0] = input, phase 0; Hybrid uses the same 24000 us regardless of bit 2). Canvas:
warp (8.8 table, lerp low byte), fade image[i] *= (63-i)/64 for i < 64, Hybrid bit 1 zeroes image[64..127], then
Prism passes (opacity uint8(64*min(remaining,1)), overlay = image[2i], saturating add to image[63-i], image[64+i]).
Hybrid clamps Prism to [0, 10] and maps NaN/negative to 0; Bloom does not clamp, so Hybrid-vs-Bloom equality is only
claimed for Prism 0..10. Prism 2.5 gives passes at opacity 64, 64, 32.
 A. C2. Hybrid fix 1 and fix 3, Prism 3 and 2.5, 400 calls of random non-zero deposits at irregular intervals
    5000-8000 us (seeded):
    A0 history and phase equal the oracle every call, and history[90..127] is non-zero on some call (precondition);
    A1 the visible half image[0..63] (and the whole image) equals the oracle image whose [64..127] is zeroed before Prism;
    A2 non-vacuity, per (fix, Prism) pair: the oracle WITHOUT zeroing differs in the visible half on >= 1 call;
    A3 Prism 0: fix 1 and fix 0 give identical visible halves on every call (and fix 0 equals the un-zeroed oracle).
 B. C1. One deposit X = (200,100,50) then black, fixed call intervals 3000, 5000, 7000 us, T = time since the deposit:
    B1 Hybrid fix 2: the head X sits at index floor(T/3000) and everything above the head is 0, for every call with
       floor(T/3000) <= 127 (dimmer lerp copies may trail at lower indices when the interval is not a multiple of the
       period); history equals the oracle every call;
    B2 Bloom (bloom_advance): the same with floor(T/6000);
    B3 Hybrid fix 0 history+phase equals Bloom byte for byte, irregular intervals and random deposits, with calls of
       elapsed 0, a gap of exactly 24000 (no restart), 24001 and 30000 (restart), zero-step calls and >= 3-step calls
       all present; both equal the oracle.
 C. Warp. hybrid_warp(4): within 1 LSB of floor(127*256*(i/127)**0.75) (float64), non-decreasing, entry 0 == 0 and
    entry 127 == the sqrt table's, >= 1 interior entry differs from sqrt; hybrid_warp(0) equals the float32 sqrt table
    (uint16(sqrtf(i/127)*127*256)); a fix 4 canvas (Prism 0 and 3) equals the oracle canvas built with the dumped pow
    table and differs from the sqrt canvas on >= 1 call. Extra: a fresh process reports fix 3; set_fix(255) reads 7.
 D. Originals untouched. Bloom (bloom_advance + bloom_canvas, Prism 0, 1, 2.5, 3, 10) over 300 irregular random calls:
    D1 a perturbed process (Hybrid canvases with fix 4 and 7 rendered BEFORE the first bloom_canvas and between calls,
       k1_bloom_hybrid_set_fix 0..7 set before every call) produces bytes identical to a clean process, and both equal
       the oracle;
    D2 Hybrid fix 0 full image[0..127] equals Bloom's image for Prism 0, 1, 2.5, 3, 10 on the same calls.
 E. Switching. Hybrid with fix toggled between 0 and 2 mid-run (and E2: engine switched per call between Bloom,
    Hybrid fix 0 and Hybrid fix 2 on ONE state, the light_mode_bloom.cpp handover path), intervals 1000-9000 us:
    every call with elapsed > 0 takes exactly floor((phase % P + elapsed) / P) steps (P = the period in force), the
    shifted history and the new step deposits follow the stated rule, the new phase is (phase % P + elapsed) % P < P;
    non-vacuity: >= 1 call carries a phase >= the new period (a 0 -> 2 switch with phase >= 3000).
Every driver run's output length is checked exactly, and each test asserts a minimum comparison count.
AMENDMENT 1 (after run 1; no expectation changed): run 1 was nine setup errors because the lead renamed
    k1_bloom_hybrid.cpp to light_mode_bloom_hybrid.cpp mid-lane; nothing was evaluated. The test now resolves either
    name. Log: _scratch/20261126-s31-bloom-reference-and-hybrid-port/host-test/run-1-subject-renamed-setup-error.log.
AMENDMENT 2 (after run 2 passed, written before run 3; adds coverage, changes no expectation): D2 also holds after
    returning to fix 0 from fix 4 (the bench flow "try 4, back to 0"): the D2 process first renders one Hybrid canvas
    with fix 4 (pow table built), then sets fix 0, and every D2 comparison runs after that.

NOT COVERED: uint32 `now` wraparound; device float behaviour (host build has no -ffast-math and uses macOS libm, so
the device sqrt/pow tables may differ by an LSB: this pins source logic, not device table bytes); elapsed == 0 inside
E (phase is left unfolded there by design, harmless because the next call folds it); light_mode_bloom.cpp's routing
between the two engines (s_fe_bloom_hybrid_call) and the render_fe_bloom_hybrid() wrapper; Bloom Fast and Bloom
Response; Hybrid canvases with fix 5, 6, 7 (rendered in D1 as perturbation, never compared); Prism > 10, negative or NaN
(Hybrid clamps, Bloom does not); the deposit colour itself, the 160-pixel FE resample and everything after the canvas
in light_mode_bloom.cpp; the serial `:bloom_fix` dispatch (compiled out by K1_BLOOM_HYBRID_HOST_TEST).
"""
import bisect
import hashlib
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from _fwpath import FwDir

ROOT = Path(__file__).resolve().parents[1]
FW = FwDir(ROOT / "SPECTRASYNQ_K1_FIRMWARE")
HYBRID_CPP_NAMES = ("light_mode_bloom_hybrid.cpp", "k1_bloom_hybrid.cpp")


def hybrid_cpp():
    for name in HYBRID_CPP_NAMES:
        p = FW / name
        if p.is_file():
            return p
    raise AssertionError(f"Bloom Hybrid source not found under {FW.base} as any of {HYBRID_CPP_NAMES}")
GAP_US = 24000

SHIM = r"""
#pragma once
#include <stdint.h>
#include <string.h>
#include <math.h>
typedef uint8_t fract8;
// lib8tion/scale8.h:46, SCALE8_C == 1 and FASTLED_SCALE8_FIXED == 1 (fastled_config.h:39)
static inline uint8_t scale8(uint8_t i, fract8 scale) { return (((uint16_t)i) * (1 + (uint16_t)(scale))) >> 8; }
static inline uint8_t qadd8(uint8_t i, uint8_t j) { unsigned t = (unsigned)i + j; return t > 255 ? 255 : (uint8_t)t; }
// lib8tion.h:293
static inline uint8_t lerp8by8(uint8_t a, uint8_t b, fract8 frac) {
  uint8_t result;
  if (b > a) { uint8_t delta = b - a; uint8_t scaled = scale8(delta, frac); result = a + scaled; }
  else { uint8_t delta = a - b; uint8_t scaled = scale8(delta, frac); result = a - scaled; }
  return result;
}
struct CRGB {
  uint8_t r, g, b;
  CRGB() = default;
  CRGB(uint8_t ir, uint8_t ig, uint8_t ib) : r(ir), g(ig), b(ib) {}
  // crgb.cpp:90 -> lib8tion/scale8.h:367 (FASTLED_SCALE8_FIXED == 1)
  CRGB& nscale8(uint8_t s) { uint16_t f = s + 1; r = (r * f) >> 8; g = (g * f) >> 8; b = (b * f) >> 8; return *this; }
  // crgb.cpp:95
  CRGB& operator+=(const CRGB& o) { r = qadd8(r, o.r); g = qadd8(g, o.g); b = qadd8(b, o.b); return *this; }
};
static_assert(sizeof(CRGB) == 3, "CRGB must be 3 bytes");
"""

DRIVER = r"""
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cstdint>
#include HYBRID_CPP
static K1BloomMotion slots[4];
int main(int argc, char** argv) {
  if (argc != 3) return 2;
  FILE* in = fopen(argv[1], "r"); FILE* out = fopen(argv[2], "wb");
  if (!in || !out) return 3;
  char op[16];
  while (fscanf(in, "%15s", op) == 1) {
    if (!strcmp(op, "fix")) {
      unsigned v; if (fscanf(in, "%u", &v) != 1) return 4;
      k1_bloom_hybrid_set_fix((uint8_t)v);
    } else if (!strcmp(op, "getfix")) {
      const uint8_t f = k1_bloom_hybrid_fix(); fwrite(&f, 1, 1, out);
    } else if (!strcmp(op, "reset")) {
      unsigned s; if (fscanf(in, "%u", &s) != 1 || s > 3) return 4;
      memset(&slots[s], 0, sizeof(K1BloomMotion));
    } else if (!strcmp(op, "adv")) {
      unsigned s, e, t, r, g, b;
      if (fscanf(in, "%u %u %u %u %u %u", &s, &e, &t, &r, &g, &b) != 6 || s > 3) return 4;
      const CRGB x((uint8_t)r, (uint8_t)g, (uint8_t)b);
      if (e) k1_bloom_hybrid_advance(slots[s], (uint32_t)t, x); else bloom_advance(slots[s], (uint32_t)t, x);
      fwrite(slots[s].history, 1, 384, out);
      const uint8_t ph[2] = {(uint8_t)(slots[s].phase_us & 255), (uint8_t)(slots[s].phase_us >> 8)};
      fwrite(ph, 1, 2, out);
    } else if (!strcmp(op, "can")) {
      unsigned s, e; float p;
      if (fscanf(in, "%u %u %f", &s, &e, &p) != 3 || s > 3) return 4;
      CRGB img[128]; memset(img, 0xA5, sizeof(img));
      if (e) k1_bloom_hybrid_canvas(slots[s], p, img); else bloom_canvas(slots[s], p, img);
      fwrite(img, 1, 384, out);
    } else if (!strcmp(op, "table")) {
      unsigned f; if (fscanf(in, "%u", &f) != 1) return 4;
      const uint16_t* w = hybrid_warp((uint8_t)f);
      for (int i = 0; i < 128; ++i) { const uint8_t le[2] = {(uint8_t)(w[i] & 255), (uint8_t)(w[i] >> 8)}; fwrite(le, 1, 2, out); }
    } else {
      return 5;
    }
  }
  fclose(out);
  return 0;
}
"""

OUT_SIZE = {"adv": 386, "can": 384, "table": 256, "getfix": 1, "fix": 0, "reset": 0}


# ---------------------------------------------------------------- build + run
@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    cxx = shutil.which("clang++")
    assert cxx, "clang++ is required for this host test (not skipped: a missing compiler must fail)"
    src = hybrid_cpp()
    for p in (src, src.parent / "k1_bloom_hybrid.h", src.parent / "k1_bloom_motion.h"):
        print(f"SUBJECT {p.relative_to(ROOT)} sha256={hashlib.sha256(p.read_bytes()).hexdigest()}")
    work = tmp_path_factory.mktemp("bloom_hybrid")
    (work / "FastLED.h").write_text(SHIM)
    (work / "driver.cpp").write_text(DRIVER)
    binary = work / "driver"
    subprocess.run([cxx, "-std=c++17", "-O1", "-g", "-Wall", "-fsanitize=address,undefined",
                    "-fno-sanitize-recover=all", "-DK1_BLOOM_HYBRID_V1", "-DK1_BLOOM_HYBRID_HOST_TEST",
                    f'-DHYBRID_CPP="{src.name}"',
                    f"-I{work}", f"-I{src.parent}", str(work / "driver.cpp"), "-o", str(binary)], check=True)
    return binary


class Script:
    def __init__(self):
        self.lines, self.kinds = [], []

    def add(self, *words):
        self.lines.append(" ".join(str(w) for w in words))
        self.kinds.append(words[0])

    def run(self, binary, tag):
        d = binary.parent
        sin, sout = d / f"{tag}.txt", d / f"{tag}.bin"
        sin.write_text("\n".join(self.lines) + "\n")
        subprocess.run([str(binary), str(sin), str(sout)], check=True)
        data = sout.read_bytes()
        assert len(data) == sum(OUT_SIZE[k] for k in self.kinds), f"{tag}: driver output length mismatch"
        outs, pos = [], 0
        for k in self.kinds:
            n = OUT_SIZE[k]
            if not n:
                continue
            chunk = data[pos:pos + n]
            pos += n
            if k == "adv":
                outs.append((np.frombuffer(chunk[:384], np.uint8).reshape(128, 3).astype(np.int64),
                             chunk[384] | (chunk[385] << 8)))
            elif k == "can":
                outs.append(np.frombuffer(chunk, np.uint8).reshape(128, 3).astype(np.int64))
            elif k == "table":
                outs.append(np.frombuffer(chunk, "<u2").astype(np.int64))
            else:
                outs.append(chunk[0])
        return outs


class Checker:
    def __init__(self, name):
        self.name, self.n, self.fail = name, 0, []

    def __call__(self, ok, what):
        self.n += 1
        if not bool(ok):
            self.fail.append(what)

    def done(self, minimum):
        print(f"{self.name}: {self.n} comparisons, {len(self.fail)} failed")
        assert not self.fail, f"{self.name}: {len(self.fail)} of {self.n} failed; first: {self.fail[:5]}"
        assert self.n >= minimum, f"{self.name}: only {self.n} comparisons (< {minimum})"


# ---------------------------------------------------------------- independent oracle
def scale8(v, s):
    return (np.asarray(v, np.int64) * (int(s) + 1)) >> 8


def lerp8(a, b, f):
    """Move from a toward b by (f+1)/256 of the distance, rounding the step down (FastLED fixed scale8)."""
    a, b = np.asarray(a, np.int64), np.asarray(b, np.int64)
    step = (np.abs(b - a) * (np.asarray(f, np.int64) + 1)) >> 8
    return np.where(b > a, a + step, a - step)


def sqrt_table():
    i = np.arange(128, dtype=np.float32)
    return (np.sqrt(i / np.float32(127)) * np.float32(127) * np.float32(256)).astype(np.int64)


class Signal:
    """The deposit input as a signal over time: exact on a call time, linear between neighbouring calls."""

    def __init__(self):
        self.t, self.first, self.last = [], [], []

    def add(self, t, x):
        if self.t and self.t[-1] == t:
            self.last[-1] = x
        else:
            self.t.append(t)
            self.first.append(x)
            self.last.append(x)

    def at(self, s):
        m = bisect.bisect_left(self.t, s)
        if self.t[m] == s:
            return self.first[m]
        a, b = m - 1, m
        f = (s - self.t[a]) * 256 // (self.t[b] - self.t[a])
        return lerp8(self.last[a], self.first[b], f)


def oracle_history(calls, period):
    """calls: [(t, rgb)]. History pixel k = the signal sampled k periods before the latest step since restart."""
    out, sig, t0, last = [], None, None, None
    for t, x in calls:
        x = np.asarray(x, np.int64)
        if last is None or t - last > GAP_US:
            sig, t0 = Signal(), t
        sig.add(t, x)
        last = t
        j = (t - t0) // period
        hist = np.zeros((128, 3), np.int64)
        for k in range(min(j, 127) + 1):
            hist[k] = sig.at(t0 + (j - k) * period)
        out.append((hist, (t - t0) % period, j))
    return out


def oracle_canvas(hist, table, prism, zero_far, clamp=False):
    img = np.zeros((128, 3), np.int64)
    for i, c in enumerate(table):
        left, frac = int(c) >> 8, int(c) & 255
        px = hist[127] if left == 127 else lerp8(hist[left], hist[left + 1], frac)
        img[i] = px * (63 - i) // 64 if i < 64 else px
    if zero_far:
        img[64:] = 0
    remaining = np.float32(prism)
    if clamp:
        remaining = np.float32(min(max(float(remaining), 0.0), 10.0))
    idx = np.arange(64)
    while remaining > 0:
        opacity = int(np.float32(64) * min(remaining, np.float32(1)))
        overlay = scale8(img[0:128:2], opacity)
        img[63 - idx] = np.minimum(255, img[63 - idx] + overlay)
        img[64 + idx] = np.minimum(255, img[64 + idx] + overlay)
        remaining = np.float32(remaining - np.float32(1))
    return img


def random_calls(seed, n, lo, hi, t_start=1000):
    rng = np.random.RandomState(seed)
    t, calls = t_start, []
    for _ in range(n):
        calls.append((t, tuple(int(v) for v in rng.randint(1, 256, 3))))
        t += int(rng.randint(lo, hi + 1))
    return calls


def same(a, b):
    return np.array_equal(np.asarray(a), np.asarray(b))


# ---------------------------------------------------------------- A: C2
def test_a_c2_zeroes_the_discarded_half_before_prism(exe):
    ck = Checker("A")
    calls = random_calls(20261126, 400, 5000, 8000)
    prisms = (3.0, 2.5)
    visible = {}
    for fix in (1, 3, 0):
        period = 3000 if fix & 2 else 6000
        s = Script()
        s.add("fix", fix)
        s.add("reset", 0)
        for t, x in calls:
            s.add("adv", 0, 1, t, *x)
            for p in prisms + (0.0,):
                s.add("can", 0, 1, p)
        outs = s.run(exe, f"A_fix{fix}")
        orc = oracle_history(calls, period)
        per = len(prisms) + 2
        far_seen, differs = False, {p: 0 for p in prisms}
        visible[fix] = []
        for c in range(len(calls)):
            (hist, phase), cans = outs[c * per], outs[c * per + 1:(c + 1) * per]
            ck(same(hist, orc[c][0]), f"A0 fix{fix} call{c} history")
            ck(phase == orc[c][1], f"A0 fix{fix} call{c} phase {phase} != {orc[c][1]}")
            far_seen |= bool(orc[c][0][90:].any())
            for p, img in zip(prisms + (0.0,), cans):
                want = oracle_canvas(orc[c][0], sqrt_table(), p, zero_far=bool(fix & 1), clamp=True)
                ck(same(img[:64], want[:64]), f"A1 fix{fix} call{c} prism{p} visible half")
                ck(same(img, want), f"A1 fix{fix} call{c} prism{p} whole image")
                if fix & 1 and p > 0:
                    unz = oracle_canvas(orc[c][0], sqrt_table(), p, zero_far=False, clamp=True)
                    differs[p] += not same(unz[:64], img[:64])
            visible[fix].append(cans[-1][:64])
        ck(far_seen, f"A0 fix{fix}: history[90..127] never non-zero (vacuous)")
        if fix & 1:
            for p in prisms:
                print(f"A2 fix{fix} prism{p}: un-zeroed oracle differs in the visible half on {differs[p]}/{len(calls)} calls")
                ck(differs[p] >= 1, f"A2 fix{fix} prism{p}: non-vacuity failed")
    for c in range(len(calls)):
        ck(same(visible[1][c], visible[0][c]), f"A3 call{c} Prism 0 fix1 vs fix0 visible half")
    ck.done(minimum=8000)


# ---------------------------------------------------------------- B: C1
@pytest.mark.parametrize("engine,fix,period", [("hybrid", 2, 3000), ("bloom", 0, 6000)])
def test_b_single_deposit_head_moves_one_pixel_per_period(exe, engine, fix, period):
    ck = Checker(f"B {engine}")
    X = (200, 100, 50)
    for interval in (3000, 5000, 7000):
        t_dep = 1000
        n = (130 * period) // interval + 2
        calls = [(t_dep, X)] + [(t_dep + k * interval, (0, 0, 0)) for k in range(1, n)]
        s = Script()
        s.add("fix", fix)
        s.add("reset", 0)
        for t, x in calls:
            s.add("adv", 0, 1 if engine == "hybrid" else 0, t, *x)
        outs = s.run(exe, f"B_{engine}_{interval}")
        orc = oracle_history(calls, period)
        heads = 0
        for c, ((hist, phase), (t, _)) in enumerate(zip(outs, calls)):
            head = (t - t_dep) // period
            ck(same(hist, orc[c][0]), f"B {engine} I{interval} call{c} history vs oracle")
            ck(phase == orc[c][1], f"B {engine} I{interval} call{c} phase")
            if head <= 127:
                heads += 1
                ck(same(hist[head], X), f"B {engine} I{interval} T{t - t_dep}: head X not at index {head}")
                ck(not hist[head + 1:].any(), f"B {engine} I{interval} T{t - t_dep}: non-zero above head {head}")
        ck(heads >= 128 * period // interval, f"B {engine} I{interval}: too few head checks ({heads})")
    ck.done(minimum=200)


def test_b3_hybrid_fix0_history_equals_bloom(exe):
    ck = Checker("B3")
    rng = np.random.RandomState(77)
    t, calls, specials = 5000, [], [0, 24000, 24001, 30000, 100, 20000, 18000, 0, 24000]
    for i in range(500):
        calls.append((t, tuple(int(v) for v in rng.randint(1, 256, 3))))
        t += specials[i // 50] if i % 50 == 49 and i // 50 < len(specials) else int(rng.randint(0, 9001))
    s = Script()
    s.add("fix", 0)
    for slot in (0, 1):
        s.add("reset", slot)
    for t, x in calls:
        s.add("adv", 0, 0, t, *x)
        s.add("adv", 1, 1, t, *x)
    outs = s.run(exe, "B3")
    orc = oracle_history(calls, 6000)
    gaps = [b[0] - a[0] for a, b in zip(calls, calls[1:])]
    steps = [orc[c][2] - orc[c - 1][2] for c in range(1, len(calls)) if gaps[c - 1] <= GAP_US]
    ck(0 in gaps and 24000 in gaps and 24001 in gaps and 30000 in gaps, "B3 cadence: special gaps missing")
    ck(0 in steps and max(steps) >= 3, f"B3 cadence: zero-step or >=3-step calls missing ({set(steps)})")
    for c in range(len(calls)):
        (hb, pb), (hh, ph) = outs[2 * c], outs[2 * c + 1]
        ck(same(hb, hh) and pb == ph, f"B3 call{c}: Hybrid fix 0 != Bloom")
        ck(same(hb, orc[c][0]) and pb == orc[c][1], f"B3 call{c}: Bloom != oracle")
    ck.done(minimum=1000)


# ---------------------------------------------------------------- C: warp
def test_c_warp_table_and_fix_register(exe):
    ck = Checker("C")
    fresh = Script()
    fresh.add("getfix")
    fresh.add("fix", 255)
    fresh.add("getfix")
    f0, f255 = fresh.run(exe, "C_fix")
    ck(f0 == 3, f"C fresh process fix {f0} != 3")
    ck(f255 == 7, f"C set_fix(255) reads {f255} != 7")

    s = Script()
    s.add("table", 0)
    s.add("table", 4)
    t_sqrt, t_pow = s.run(exe, "C_table")
    ref = np.floor(127 * 256 * (np.arange(128) / 127.0) ** 0.75).astype(np.int64)
    ck(same(t_sqrt, sqrt_table()), "C fix 0 table != float32 sqrt table")
    ck(np.abs(t_pow - ref).max() <= 1, f"C pow table off by {np.abs(t_pow - ref).max()} LSB")
    ck((np.diff(t_pow) >= 0).all(), "C pow table decreases")
    ck(t_pow[0] == 0 and t_pow[127] == sqrt_table()[127], "C pow table end points")
    ck((t_pow[1:127] != sqrt_table()[1:127]).any(), "C pow table equals sqrt (vacuous)")
    print(f"C pow table max |err| vs float64 = {np.abs(t_pow - ref).max()} LSB")

    calls = random_calls(4, 200, 5000, 8000)
    c4 = Script()
    c4.add("fix", 4)
    c4.add("reset", 0)
    for t, x in calls:
        c4.add("adv", 0, 1, t, *x)
        c4.add("can", 0, 1, 0.0)
        c4.add("can", 0, 1, 3.0)
    outs = c4.run(exe, "C_canvas")
    orc = oracle_history(calls, 6000)
    differs = 0
    for c in range(len(calls)):
        (hist, _), i0, i3 = outs[3 * c:3 * c + 3]
        ck(same(hist, orc[c][0]), f"C call{c} history")
        ck(same(i0, oracle_canvas(orc[c][0], t_pow, 0.0, False)), f"C call{c} fix4 Prism 0 canvas")
        ck(same(i3, oracle_canvas(orc[c][0], t_pow, 3.0, False)), f"C call{c} fix4 Prism 3 canvas")
        differs += not same(i0, oracle_canvas(orc[c][0], sqrt_table(), 0.0, False))
    ck(differs >= 1, "C fix 4 canvas never differs from sqrt canvas (vacuous)")
    ck.done(minimum=600)


# ---------------------------------------------------------------- D: originals untouched
D_PRISMS = (0.0, 1.0, 2.5, 3.0, 10.0)


def test_d1_bloom_ignores_the_hybrid_switch_and_table(exe):
    ck = Checker("D1")
    calls = random_calls(99, 300, 2000, 9000)
    rng = np.random.RandomState(5)

    clean = Script()
    clean.add("reset", 0)
    for t, x in calls:
        clean.add("adv", 0, 0, t, *x)
        for p in D_PRISMS:
            clean.add("can", 0, 0, p)
    ref = clean.run(exe, "D1_clean")

    pert = Script()
    pert.add("reset", 0)
    pert.add("reset", 1)
    pert.add("fix", 4)
    pert.add("adv", 1, 1, 0, 255, 255, 255)
    pert.add("can", 1, 1, 3.0)                      # Hybrid pow table built before Bloom's first canvas
    pert.add("fix", 7)
    pert.add("can", 1, 1, 3.0)
    extra = []                                       # indices of perturbing outputs to drop
    for c, (t, x) in enumerate(calls):
        pert.add("fix", int(rng.randint(0, 8)))
        pert.add("adv", 0, 0, t, *x)
        for p in D_PRISMS:
            pert.add("can", 0, 0, p)
        if c % 3 == 0:
            pert.add("fix", 4 if c % 2 else 7)
            pert.add("adv", 1, 1, t, *x)
            pert.add("can", 1, 1, 3.0)
            pert.add("fix", int(rng.randint(0, 8)))
            extra.append(c)
    raw = pert.run(exe, "D1_perturbed")
    raw = raw[3:]                                    # the three pre-Bloom Hybrid outputs
    got, pos = [], 0
    for c in range(len(calls)):
        got.extend(raw[pos:pos + 1 + len(D_PRISMS)])
        pos += 1 + len(D_PRISMS) + (2 if c in extra else 0)
    ck(pos == len(raw), "D1 perturbed output bookkeeping")

    orc = oracle_history(calls, 6000)
    per = 1 + len(D_PRISMS)
    for c in range(len(calls)):
        for j in range(per):
            a, b = ref[c * per + j], got[c * per + j]
            if j == 0:
                ck(same(a[0], b[0]) and a[1] == b[1], f"D1 call{c} history clean != perturbed")
                ck(same(a[0], orc[c][0]) and a[1] == orc[c][1], f"D1 call{c} Bloom history != oracle")
            else:
                p = D_PRISMS[j - 1]
                ck(same(a, b), f"D1 call{c} prism{p} image clean != perturbed")
                ck(same(a, oracle_canvas(orc[c][0], sqrt_table(), p, False)), f"D1 call{c} prism{p} Bloom != oracle")
    ck.done(minimum=3000)


def test_d2_hybrid_fix0_image_equals_bloom(exe):
    ck = Checker("D2")
    calls = random_calls(31, 300, 2000, 9000)
    s = Script()
    s.add("reset", 2)
    s.add("fix", 4)                                  # amendment 2: pow table built first, then back to 0
    s.add("adv", 2, 1, 0, 255, 255, 255)
    s.add("can", 2, 1, 3.0)
    s.add("fix", 0)
    s.add("reset", 0)
    s.add("reset", 1)
    for t, x in calls:
        s.add("adv", 0, 0, t, *x)
        s.add("adv", 1, 1, t, *x)
        for p in D_PRISMS:
            s.add("can", 0, 0, p)
            s.add("can", 1, 1, p)
    outs = s.run(exe, "D2")[2:]                    # drop the two fix 4 outputs
    per = 2 + 2 * len(D_PRISMS)
    for c in range(len(calls)):
        o = outs[c * per:(c + 1) * per]
        ck(same(o[0][0], o[1][0]), f"D2 call{c} histories")
        for j, p in enumerate(D_PRISMS):
            ck(same(o[2 + 2 * j], o[3 + 2 * j]), f"D2 call{c} prism{p}: Hybrid fix 0 != Bloom (full image)")
    ck.done(minimum=1500)


# ---------------------------------------------------------------- E: switching
def expected_step(before, phase, prev, x, elapsed, period):
    ph = phase % period
    k = (ph + elapsed) // period
    hist = before.copy()
    for j in range(k):
        due = period - ph + j * period
        val = np.asarray(x, np.int64) if due == elapsed else lerp8(prev, x, due * 256 // elapsed)
        hist = np.vstack([val[None, :], hist[:-1]])
    return hist, (ph + elapsed) % period, k


@pytest.mark.parametrize("variant", ["fix_toggle", "engine_handover"])
def test_e_switching_never_bursts(exe, variant):
    ck = Checker(f"E {variant}")
    rng = np.random.RandomState(1234 if variant == "fix_toggle" else 4321)
    calls = random_calls(8 if variant == "fix_toggle" else 9, 600, 1000, 9000)
    s = Script()
    s.add("reset", 0)
    modes, fix = [], 0
    for t, x in calls:
        if variant == "fix_toggle":
            if rng.rand() < 0.3:
                fix = 2 - fix
            mode = ("hybrid", fix)
        else:
            mode = [("bloom", 0), ("hybrid", 0), ("hybrid", 2)][rng.randint(0, 3)]
        modes.append(mode)
        s.add("fix", mode[1])
        s.add("adv", 0, 1 if mode[0] == "hybrid" else 0, t, *x)
    outs = s.run(exe, f"E_{variant}")
    carried, multi = 0, 0
    for c in range(len(calls)):
        hist, phase = outs[c]
        x = np.asarray(calls[c][1], np.int64)
        if c == 0:
            ck(same(hist[0], x) and not hist[1:].any() and phase == 0, "E first call restart")
            continue
        period = 3000 if modes[c] == ("hybrid", 2) else 6000
        bh, bp = outs[c - 1]
        elapsed = calls[c][0] - calls[c - 1][0]
        carried += bp >= period
        want_h, want_p, k = expected_step(bh, bp, np.asarray(calls[c - 1][1], np.int64), x, elapsed, period)
        multi += k >= 2
        ck(same(hist, want_h), f"E {variant} call{c}: history after {k} steps (phase {bp}, P {period}, dt {elapsed})")
        ck(phase == want_p, f"E {variant} call{c}: phase {phase} != {want_p}")
        ck(phase < period, f"E {variant} call{c}: phase {phase} out of range for P {period}")
    print(f"E {variant}: {carried} calls carried a phase >= the new period; {multi} calls took >= 2 steps")
    ck(carried >= 1, f"E {variant}: no call carried a phase >= the new period (vacuous)")
    ck.done(minimum=1500)
