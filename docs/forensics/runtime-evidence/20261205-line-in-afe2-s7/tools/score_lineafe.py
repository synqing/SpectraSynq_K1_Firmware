#!/opt/homebrew/opt/python@3.13/bin/python3.13
"""Score the 1 Hz [LINEAFE] telemetry of run folders (AFE2-S7, 5 Dec 2026).

    score_lineafe.py <run_dir> [<run_dir> ...] [--json out.json]

Windows (logger seconds; playback starts at ~4 s, the passage is 84 s): music 10-86 s, after-stop 92-170 s.
Per run: unity/canonical RMS, S and Sq (counts rms at unity trim) percentiles, how_much percentiles, silent hops
during music (M5: must be 0), seconds from the stop to the first fully silent line, and the stage-4 scale
K = 0.25 x median(M / mag) over music lines with fullres on (M = sqrt of the 2 s section mean, mag = mean GDFT
magnitude before gain, both in unity units)."""
import argparse, json, re, sys
import numpy as np

PAT = re.compile(r"(\w+)=([-\d.]+)(?:/(\d+))?")


def lines(path):
    out = []
    for ln in open(path, encoding="utf-8", errors="replace"):
        if "[LINEAFE]" not in ln:
            continue
        ts, body = ln.split("\t", 1)
        d = {"ts": float(ts)}
        for k, v, den in PAT.findall(body):
            if den:
                d[k] = float(v) / max(float(den), 1.0)
                d[k + "_hops"] = float(den)
            else:
                d[k] = float(v)
        out.append(d)
    return out


def pct(v, q):
    return float(np.percentile(v, q)) if len(v) else float("nan")


def score(run):
    L = lines(f"{run}/serial.log")
    mus = [d for d in L if 10 <= d["ts"] <= 86]
    aft = [d for d in L if d["ts"] >= 92]
    r = {"lines": len(L), "music_lines": len(mus)}
    if mus:
        for k in ("uni", "can", "S", "Sq", "how"):
            v = [d[k] for d in mus]
            r[k] = [round(pct(v, 5), 3), round(pct(v, 50), 3), round(pct(v, 95), 3)]
        r["A_end"] = round(mus[-1]["A"], 1)
        r["silent_hop_frac_music"] = round(float(np.mean([d["sil"] for d in mus])), 4)
        r["fixed_sil_lines_music"] = int(sum(d["fixed_sil"] for d in mus))
        fr = [d for d in mus if d.get("fullres") == 1 and d["mag"] > 0 and d["M"] > 0]
        if fr:
            r["K_est"] = round(0.25 * float(np.median([d["M"] / d["mag"] for d in fr])), 4)
            r["sgain_med"] = round(float(np.median([d["sgain"] for d in fr])), 5)
    if aft:
        r["after_S_med"] = round(pct([d["S"] for d in aft], 50), 2)
        r["after_Sq_p95"] = round(pct([d["Sq"] for d in aft], 95), 2)
        r["after_uni_med"] = round(pct([d["uni"] for d in aft], 50), 2)
        first = next((d["ts"] for d in aft if d["sil"] >= 0.999), None)
        r["silence_after_stop_s"] = None if first is None else round(first - 88.0, 1)
        r["silent_frac_after"] = round(float(np.mean([d["sil"] for d in aft])), 3)
    return r


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("runs", nargs="+"); ap.add_argument("--json")
    a = ap.parse_args()
    out = {}
    for run in a.runs:
        r = score(run.rstrip("/"))
        out[run] = r
        print(run, json.dumps(r))
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
