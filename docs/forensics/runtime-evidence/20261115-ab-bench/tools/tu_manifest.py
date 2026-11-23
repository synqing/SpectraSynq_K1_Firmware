#!/usr/bin/env python3
"""Per-translation-unit byte manifest for a PlatformIO env build.

Hashes every firmware object under .pio/build/<env>/src after --strip-debug,
plus the three reproducible loadable sections of firmware.elf. The provenance
defines (K1_BUILD_EPOCH / GIT hash) only change the TUs that reference them,
so those TUs are listed separately rather than silently dropped.

usage: tu_manifest.py <repo> <env> <out.json>
       tu_manifest.py --diff <a.json> <b.json>
"""
import hashlib, json, os, subprocess, sys, tempfile

OBJCOPY = os.path.expanduser(
    "~/.platformio/packages/toolchain-xtensa-esp-elf/bin/xtensa-esp32s3-elf-objcopy")
SECTIONS = [".dram0.data", ".iram0.text", ".iram0.vectors"]


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def manifest(repo, env, out):
    bdir = os.path.join(repo, ".pio", "build", env)
    objs = {}
    with tempfile.TemporaryDirectory() as td:
        for root, _, files in os.walk(os.path.join(bdir, "src")):
            for f in files:
                if not f.endswith(".o"):
                    continue
                p = os.path.join(root, f)
                t = os.path.join(td, "s.o")
                subprocess.run([OBJCOPY, "--strip-debug", p, t], check=True)
                objs[os.path.relpath(p, bdir)] = sha(t)
        elf = os.path.join(bdir, "firmware.elf")
        secs = {}
        for s in SECTIONS:
            t = os.path.join(td, "sec.bin")
            subprocess.run([OBJCOPY, "-O", "binary", "--only-section=" + s, elf, t], check=True)
            secs[s] = sha(t)
    json.dump({"env": env, "objects": objs, "sections": secs}, open(out, "w"), indent=1, sort_keys=True)
    print(f"{env}: {len(objs)} objects hashed -> {out}")


def diff(a, b):
    A, B = json.load(open(a)), json.load(open(b))
    oa, ob = A["objects"], B["objects"]
    changed = sorted(k for k in oa if k in ob and oa[k] != ob[k])
    only_a = sorted(set(oa) - set(ob))
    only_b = sorted(set(ob) - set(oa))
    sec = {s: (A["sections"][s] == B["sections"][s]) for s in A["sections"]}
    print(f"{A['env']}: objects {len(oa)} vs {len(ob)}; changed {len(changed)}; "
          f"only-base {len(only_a)}; only-new {len(only_b)}")
    for k in changed:
        print("  CHANGED", k)
    for k in only_a:
        print("  ONLY-BASE", k)
    for k in only_b:
        print("  ONLY-NEW", k)
    for s, ok in sec.items():
        print(f"  section {s}: {'identical' if ok else 'DIFFERENT'}")


if __name__ == "__main__":
    if sys.argv[1] == "--diff":
        diff(sys.argv[2], sys.argv[3])
    else:
        manifest(sys.argv[1], sys.argv[2], sys.argv[3])
