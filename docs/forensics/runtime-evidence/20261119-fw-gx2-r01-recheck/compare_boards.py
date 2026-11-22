# FW lead scratch, 19 Nov 2026: whole-board pad-net + component comparison of two .epru files.
import json, sys, collections
def load(path):
    best, desig, docs = {}, {}, collections.Counter()
    with open(path, "rb") as f:
        for line in f:
            s = line.decode(errors="replace").rstrip("\n").rstrip("|")
            if "||" not in s: continue
            h, b = s.split("||", 1)
            try: h = json.loads(h); b = json.loads(b)
            except ValueError: continue
            t = h.get("type"); docs[t] += 1
            if t == "PAD_NET":
                k = tuple(json.loads(h["id"]))
                if k not in best or h["ticket"] > best[k][0]: best[k] = (h["ticket"], b.get("padNet") or "")
            elif t == "ATTR" and b.get("key") == "Designator":
                desig[b.get("parentId")] = b.get("value")
    pads = {}
    for k, (_, n) in best.items():
        pads[(desig.get(k[1], "?" + str(k[1])), k[2])] = n
    return pads, desig, docs
a, da, ca = load(sys.argv[1]); b, db, cb = load(sys.argv[2])
print("designators:", len(set(da.values())), "->", len(set(db.values())))
print("only in A:", sorted(set(da.values()) - set(db.values()))[:40])
print("only in B:", sorted(set(db.values()) - set(da.values()))[:40])
print("pads with net record:", len(a), "->", len(b))
nets_a = set(a.values()); nets_b = set(b.values())
print("distinct nets:", len(nets_a), "->", len(nets_b))
print("nets only in A:", sorted(nets_a - nets_b)[:40])
print("nets only in B:", sorted(nets_b - nets_a)[:40])
diff = [(p, a.get(p), b.get(p)) for p in sorted(set(a) | set(b), key=str) if a.get(p) != b.get(p)]
print("pads whose net differs:", len(diff))
for d in diff[:60]: print("  ", d)
print("record types A vs B (changed):")
for t in sorted(set(ca) | set(cb), key=str):
    if ca[t] != cb[t]: print("  ", t, ca[t], "->", cb[t])
