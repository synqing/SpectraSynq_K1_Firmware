import json, sys
for p in sys.argv[1:]:
    d = json.load(open(p)); b, r = d["build"], d["drop"]
    s = [x[1] for x in d["series"]]
    low = sum(1 for v in s if v is None or v < 0.1) / len(s)
    print(f"{p}: crc={d['crc_ok']} frames={d['frames']} dot build {b['radius_median']}/{b['radius_p10']} drop {r['radius_median']}/{r['radius_p10']} dark {b['dark_share']}/{r['dark_share']} | whole-run share dark-or-dot<0.1: {low:.0%}")
