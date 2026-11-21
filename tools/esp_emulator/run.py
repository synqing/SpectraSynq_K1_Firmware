#!/usr/bin/env python3
"""Canonical K1 ESP32-S3 emulator replay runner. Never flashes or opens hardware.

    python3 tools/esp_emulator/run.py \
        --scenario tools/esp_emulator/s3_music_regression.json \
        --output _scratch/esp-emulator/<fresh-name> [--suite default|long]

Builds the emulator replay env and the normal product env, runs every case of
the selected suite through the pinned esp-emu, accepts each capture with the one
acceptance function in emu_capture.py, evaluates the declared comparisons and
planted negative cases, and writes one result.json plus report.html in the
run-owned output directory. Exit status 0 only when every enabled software
criterion passes. README.md beside this file is the contract.
"""

from __future__ import annotations

import argparse
import array
import copy
import datetime as dt
import glob
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import uuid
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))

import audio_provenance as provenance  # noqa: E402
import emu_blob  # noqa: E402
import emu_capture as ec  # noqa: E402
import emu_client  # noqa: E402
import emu_report_data as rd  # noqa: E402

STATUSES = ("PASS", "FAIL", "NOT_RUN", "DEFERRED_EXTERNAL", "NOT_APPLICABLE")


class ScenarioError(ValueError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def place_copy(src: Path, dst: Path) -> None:
    """Put a copy of src at dst without spending disk space on it where the volume allows.

    On APFS this is a clone: dst is its own file holding the same bytes, and a later write
    to either file never touches the other. Where a clone is not possible (another volume,
    another filesystem, another OS) this is an ordinary copy. Either way dst is
    byte-identical to src and dated now, exactly as shutil.copy leaves it. Every run folder
    used to hold a full 24 MB copy of the same firmware.elf (2,530 of them on 10 Nov 2026).
    """
    try:
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        if libc.clonefile(os.fsencode(src), os.fsencode(dst), 0) == 0:
            os.utime(dst, None)
            return
    except (OSError, AttributeError):
        pass
    shutil.copy(src, dst)


# --------------------------------------------------------------------------
# Scenario schema: unknown fields, unsupported commands and bad windows are
# rejected before anything is built or run.
# --------------------------------------------------------------------------

HOST_CHECK_KEYS = {"pytest", "builds", "requires_git"}
TOP_KEYS = {"schema", "name", "description", "profile", "tool_lock", "time", "assets",
            "compositions", "cases", "comparisons", "planted", "suites", "historical",
            "host_checks", "fields_doc", "client"}
CLIENT_KEYS = {"name", "argv", "note"}          # top-level: the existing control client
CASE_CLIENT_KEYS = {"composition", "commands", "note"}
PROFILE_KEYS = {"env", "product_env", "adapter_flags", "forbidden_in_product", "trace", "emulator",
                "limiter"}
TRACE_KEYS = {"edges", "px", "bpp", "fmt", "native_order", "boundary"}
EMULATOR_KEYS = {"chip", "psram", "batch_size", "timeout_s"}
TIME_KEYS = {"rate_hz", "hop_samples", "convention", "coordinate", "elapsed_formula"}
ASSET_KEYS = {"kind", "path", "inventory", "fixture_id", "excerpt", "conversion", "sha256",
              "samples", "origin", "provenance", "segments", "generator", "note", "source_sha256"}
CASE_KEYS = {"purpose", "pcm", "tail_hops", "partial_hop", "epoch", "capture", "commands",
             "composition", "flash", "save_state", "stall_ms", "expect", "semantic", "trace_novelty",
             "client", "rx_stream"}
RX_KEYS = {"schedule", "sha256", "note"}   # RX-record adapter
CAPTURE_KEYS = {"start_hop", "end_hop", "every"}
COMMAND_KEYS = {"hop", "text", "expect"}
FLASH_KEYS = {"from", "recovery"}
EXPECT_KEYS = {"end_reason", "saves"}
EPOCH_KEYS = {"policy", "us"}
COMPARISON_KEYS = {"id", "kind", "a", "b", "edge", "from_hop", "criterion", "label", "before_case",
                   "default_case", "note", "expect"}
COMPARISON_KINDS = {"equal", "isolation", "limit_coupling", "gx_limit_coupling", "recovery_state",
                    "fallback_state", "differs", "case", "startup_quiet_return", "tempo_lane",
                    "semantic_continuity", "reverse"}

# Production command names the scenario may schedule (production parser vocabulary;
# serial_cmd_handlers.cpp / serial_menu.cpp). Anything else is rejected up front.
SUPPORTED_COMMANDS = {
    "set_mode", "secondary_mode", "photons", "secondary_photons", "palette_index",
    "secondary_palette_index", "palette_mode", "secondary_palette_mode", "chroma",
    "secondary_chroma", "mood", "secondary_mood", "saturation", "secondary_saturation",
    "prism_count", "secondary_prism_count", "mirror_enabled", "secondary_mirror_enabled",
    "reverse_order", "secondary_reverse_order", "base_coat", "secondary_base_coat",
    "incandescent_filter", "auto_color_shift", "secondary_auto_color_shift",
    "temporal_dithering", "incandescent_mode", "secondary_incandescent_mode", "look", "secondary_look",
    "secondary_enabled", "edge_enabled", "edge_mode", "edge_strength", "edge_spread",
    "edge_rotation", "edge_uniform", "edge_dual", "max_current_ma", "save_show",
    # af-emu guard A/B (10 Nov 2026): production parser commands, serial_cmd_handlers.cpp:290
    # (sensitivity) and serial_menu.cpp:3611 (k1_loud_guard, K1_LOUD_GUARD_V1).
    "sensitivity", "k1_loud_guard",
    # K1-FE-SHOW lead session 3 (10 Nov 2026): chroma sparseness gate probe, production parser
    # serial_cmd_handlers.cpp:821 (vp_chroma_gate -> VP_FIX_CHROMAGRAM_SPARSENESS). Scratch export only.
    "vp_chroma_gate",
    # AFE2 exposure (audio/k1_afe2.*): production typed commands, serial_typed_dispatch.cpp.
    "k1_afe", "k1_afe_level", "k1_afe_gamma", "k1_afe_floor",
}


def _check_keys(obj: dict, allowed: set[str], where: str) -> None:
    if not isinstance(obj, dict):
        raise ScenarioError(f"{where}: expected an object")
    unknown = sorted(set(obj) - allowed)
    if unknown:
        raise ScenarioError(f"{where}: unknown field(s) {unknown}")


def _command_name(text: str) -> str:
    return text.split("=", 1)[0]


def load_scenario(path: Path) -> dict:
    raw = path.read_text()

    def no_dupes(pairs):
        out = {}
        for k, v in pairs:
            if k in out:
                raise ScenarioError(f"duplicate JSON key {k!r}")
            out[k] = v
        return out

    sc = json.loads(raw, object_pairs_hook=no_dupes)
    _check_keys(sc, TOP_KEYS, "scenario")
    if sc.get("schema") != "k1-emu-scenario/2":
        raise ScenarioError(f"schema {sc.get('schema')!r} is not k1-emu-scenario/2")
    prof = sc["profile"]
    _check_keys(prof, PROFILE_KEYS, "profile")
    _check_keys(prof["trace"], TRACE_KEYS, "profile.trace")
    _check_keys(prof["emulator"], EMULATOR_KEYS, "profile.emulator")
    t = sc["time"]
    _check_keys(t, TIME_KEYS, "time")
    if t["hop_samples"] != 96 or t["rate_hz"] != 12800 or t["convention"] != "hop_end":
        raise ScenarioError("time contract must be 12800 Hz, 96-sample hops, hop_end")
    for aid, asset in sc["assets"].items():
        _check_keys(asset, ASSET_KEYS, f"assets.{aid}")
        if asset["kind"] not in {"c_array_inc", "inventory_excerpt", "concat", "preloaded", "generated_control"}:
            raise ScenarioError(f"assets.{aid}: unsupported kind {asset['kind']!r}")
        if asset["kind"] not in ("concat", "generated_control"):
            provenance.read_manifest(asset.get("provenance"))
    for cid, comp in sc.get("compositions", {}).items():
        if not isinstance(comp, dict) or set(comp) - {"commands", "note"}:
            raise ScenarioError(f"compositions.{cid}: expected {{commands, note}}")
        for text in comp["commands"]:
            if _command_name(text) not in SUPPORTED_COMMANDS:
                raise ScenarioError(f"compositions.{cid}: unsupported command {text!r}")
    for cid, case in sc["cases"].items():
        where = f"cases.{cid}"
        _check_keys(case, CASE_KEYS, where)
        if case["pcm"] not in sc["assets"]:
            raise ScenarioError(f"{where}: unknown pcm asset {case['pcm']!r}")
        cap = case.get("capture", {"start_hop": 0, "end_hop": None, "every": 1})
        _check_keys(cap, CAPTURE_KEYS, f"{where}.capture")
        if cap.get("every", 1) < 1 or cap.get("start_hop", 0) < 0:
            raise ScenarioError(f"{where}.capture: invalid window")
        if cap.get("end_hop") is not None and cap["end_hop"] <= cap.get("start_hop", 0):
            raise ScenarioError(f"{where}.capture: end_hop must exceed start_hop")
        if case.get("partial_hop", "reject") not in {"reject", "zero_pad"}:
            raise ScenarioError(f"{where}: partial_hop must be reject or zero_pad")
        ep = case.get("epoch", {"policy": "boot_monotonic"})
        _check_keys(ep, EPOCH_KEYS, f"{where}.epoch")
        if ep["policy"] not in emu_blob.EPOCH_POLICIES:
            raise ScenarioError(f"{where}.epoch: unknown policy {ep['policy']!r}")
        if (ep["policy"] == "declared") != ("us" in ep):
            raise ScenarioError(f"{where}.epoch: 'us' is required exactly for the declared policy")
        if case.get("composition") and case["composition"] not in sc.get("compositions", {}):
            raise ScenarioError(f"{where}: unknown composition {case['composition']!r}")
        for c in case.get("commands", []):
            _check_keys(c, COMMAND_KEYS, f"{where}.commands")
            if _command_name(c["text"]) not in SUPPORTED_COMMANDS:
                raise ScenarioError(f"{where}: unsupported command {c['text']!r}")
            if c.get("expect", "applied") not in {"applied", "rejected"}:
                raise ScenarioError(f"{where}: command expect must be applied or rejected")
            if not isinstance(c["hop"], int) or c["hop"] < 0:
                raise ScenarioError(f"{where}: command hop must be a non-negative hop boundary")
        if "client" in case:
            cl = case["client"]
            _check_keys(cl, CASE_CLIENT_KEYS, f"{where}.client")
            if "client" not in sc:
                raise ScenarioError(f"{where}: client lines need the top-level client declaration")
            if cl.get("composition") and cl["composition"] not in sc.get("compositions", {}):
                raise ScenarioError(f"{where}.client: unknown composition {cl['composition']!r}")
            if not cl.get("composition") and not cl.get("commands"):
                raise ScenarioError(f"{where}.client: declares no client lines")
            for c in cl.get("commands", []):
                _check_keys(c, COMMAND_KEYS, f"{where}.client.commands")
                if _command_name(c["text"]) not in SUPPORTED_COMMANDS:
                    raise ScenarioError(f"{where}.client: unsupported command {c['text']!r}")
                if c.get("expect", "applied") not in {"applied", "rejected"}:
                    raise ScenarioError(f"{where}.client: command expect must be applied or rejected")
                if not isinstance(c["hop"], int) or c["hop"] < 0:
                    raise ScenarioError(f"{where}.client: command hop must be a non-negative hop boundary")
        fl = case.get("flash", {"from": "blank", "recovery": False})
        _check_keys(fl, FLASH_KEYS, f"{where}.flash")
        if fl["from"] != "blank" and fl["from"] not in sc["cases"]:
            raise ScenarioError(f"{where}.flash: unknown source case {fl['from']!r}")
        if fl.get("recovery") and (case.get("commands") or case.get("composition") or case.get("client")):
            raise ScenarioError(f"{where}: a recovery run may not schedule commands, client lines or a composition")
        if fl["from"] != "blank" and not sc["cases"][fl["from"]].get("save_state"):
            raise ScenarioError(f"{where}.flash: source case {fl['from']!r} does not save state")
        _check_keys(case.get("expect", {}), EXPECT_KEYS, f"{where}.expect")
        if "rx_stream" in case:
            _check_keys(case["rx_stream"], RX_KEYS, f"{where}.rx_stream")
    for comp in sc.get("comparisons", []):
        _check_keys(comp, COMPARISON_KEYS, "comparisons")
        if comp.get("kind") == "recovery_state" and "before_case" not in comp:
            raise ScenarioError(f"comparison {comp.get('id')}: recovery_state requires before_case")
        if comp["kind"] not in COMPARISON_KINDS:
            raise ScenarioError(f"comparison {comp.get('id')}: unknown kind {comp['kind']!r}")
        for key in ("a", "b", "before_case", "default_case"):
            if key in comp and comp[key] not in sc["cases"]:
                raise ScenarioError(f"comparison {comp['id']}: unknown case {comp[key]!r}")
    if "client" in sc:
        _check_keys(sc["client"], CLIENT_KEYS, "client")
        try:
            emu_client.check_client_argv(sc["client"].get("argv"))
        except emu_client.ClientSpecError as exc:
            raise ScenarioError(f"client: {exc}") from None
    _check_keys(sc.get("host_checks", {}), HOST_CHECK_KEYS, "host_checks")
    for name, members in sc["suites"].items():
        for cid in members:
            if cid not in sc["cases"]:
                raise ScenarioError(f"suite {name}: unknown case {cid!r}")
    return sc


# --------------------------------------------------------------------------
# Tool, toolchain and identity resolution (no hard-coded user directories).
# --------------------------------------------------------------------------

def resolve_esp_emu(lock: dict) -> tuple[Path, list[str]]:
    """K1_ESP_EMU env -> tools/esp_emulator/esp-emu.local.json -> PATH. Each is hash-checked."""
    tried = []
    candidates = []
    if os.environ.get("K1_ESP_EMU"):
        candidates.append(("K1_ESP_EMU", Path(os.environ["K1_ESP_EMU"])))
    local = HERE / "esp-emu.local.json"
    if local.is_file():
        candidates.append(("esp-emu.local.json", Path(json.loads(local.read_text())["executable"])))
    which = shutil.which("esp-emu")
    if which:
        candidates.append(("PATH", Path(which)))
    for source, path in candidates:
        if not path.is_file():
            tried.append(f"{source}: {path} missing")
            continue
        digest = sha256_file(path)
        if digest != lock["executable_sha256"]:
            tried.append(f"{source}: {path} sha256 {digest} != lock")
            continue
        return path, tried
    raise SystemExit("pinned esp-emu not found; tried: " + "; ".join(tried or ["no candidate"]))


def platformio_core_dir() -> Path:
    return Path(os.environ.get("PLATFORMIO_CORE_DIR", Path.home() / ".platformio"))


S31_DIR = REPO / "targets/esp32s31"


def chip_of(sc: dict) -> str:
    return sc["profile"]["emulator"]["chip"]


def build_dir_for(sc: dict, env: str) -> Path:
    """Where an env's firmware.elf/.bin, bootloader.bin and partitions.bin are.

    esp32s3: the PlatformIO build. esp32s31: the plain ESP-IDF v6.1 build of the same
    PlatformIO env (targets/esp32s31/build.sh), staged under the same file names.
    """
    if chip_of(sc) == "esp32s31":
        return S31_DIR / "build" / env / "stage"
    return REPO / ".pio/build" / env


def find_nm(chip: str = "esp32s3") -> Path | None:
    if chip == "esp32s31":
        hits = sorted(glob.glob(str(Path.home() / ".espressif/tools/riscv32-esp-elf/*/riscv32-esp-elf/bin/riscv32-esp-elf-nm")))
        return Path(hits[-1]) if hits else None
    hits = sorted(glob.glob(str(platformio_core_dir() / "packages/toolchain-xtensa-esp*/bin/xtensa-esp32s3-elf-nm")))
    return Path(hits[0]) if hits else None


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, check=False).stdout.strip()


IDENTITY_PATHS = ["SPECTRASYNQ_K1_FIRMWARE", "platformio.ini", "tools/esp_emulator", "scripts/platformio",
                  "tests/test_esp_emulator_acceptance.py", "tests/test_esp_emulator_report.py"]


def source_identity() -> dict:
    if not (REPO / ".git").exists():
        # A clean export (git archive) carries its commit in .k1-source-identity.json.
        marker = REPO / ".k1-source-identity.json"
        rec = json.loads(marker.read_text()) if marker.is_file() else {}
        h = hashlib.sha256()
        for rel in IDENTITY_PATHS:
            for p in sorted((REPO / rel).rglob("*")) if (REPO / rel).is_dir() else [REPO / rel]:
                if p.is_file() and "__pycache__" not in p.parts and ".pio" not in p.parts:
                    h.update(str(p.relative_to(REPO)).encode() + b"\0" + p.read_bytes())
        return {"repository": str(REPO), "kind": "export", "head": rec.get("commit", "unknown"),
                "branch": rec.get("branch"), "dirty_paths": [], "dirty_inputs_sha256": h.hexdigest(),
                "export_tree_sha256": h.hexdigest(), "identity_paths": IDENTITY_PATHS}
    status = git("status", "--porcelain", "--untracked-files=all", "--", *IDENTITY_PATHS)
    diff = subprocess.run(["git", "diff", "HEAD", "--binary", "--", *IDENTITY_PATHS], cwd=REPO,
                          capture_output=True, check=False).stdout
    h = hashlib.sha256(diff)
    untracked = []
    for line in status.splitlines():
        if line.startswith("?? "):
            rel = line[3:]
            p = REPO / rel
            if p.is_file() and "__pycache__" not in rel:
                h.update(rel.encode() + b"\0" + p.read_bytes())
                untracked.append(rel)
    return {
        "repository": str(REPO), "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "head": git("rev-parse", "HEAD"), "dirty_paths": [l for l in status.splitlines() if "__pycache__" not in l],
        "dirty_inputs_sha256": h.hexdigest(), "untracked_inputs": untracked,
        "identity_paths": IDENTITY_PATHS,
    }


def effective_env(env: str) -> dict:
    out = subprocess.run(["pio", "project", "config", "--json-output"], cwd=REPO, capture_output=True,
                         text=True, check=True).stdout
    for name, items in json.loads(out):
        if name == f"env:{env}":
            return {k: v for k, v in items}
    raise SystemExit(f"env {env} not in platformio.ini")


def build(env: str, log: Path, sc: dict | None = None) -> dict:
    t0 = time.time()
    if sc is not None and chip_of(sc) == "esp32s31":
        # ESP32-S31: the same PlatformIO env built by plain ESP-IDF v6.1 (build only, never flashes).
        argv = ["bash", "targets/esp32s31/build.sh", env]
        d = build_dir_for(sc, env)
    else:
        # The repository's prescribed build-only wrapper (allowlisted envs; never uploads).
        argv = ["bash", "scripts/agent/pio-build.sh", env]
        d = REPO / ".pio/build" / env
    with log.open("w") as fh:
        rc = subprocess.run(argv, cwd=REPO, stdout=fh, stderr=subprocess.STDOUT).returncode
    rec = {"env": env, "exit_code": rc, "seconds": round(time.time() - t0, 1), "log": str(log),
           "command": " ".join(argv)}
    for name in ("firmware.elf", "firmware.bin", "bootloader.bin", "partitions.bin"):
        if (d / name).is_file():
            rec[f"{name}_sha256"] = sha256_file(d / name)
    return rec


def flag_names(values) -> set[str]:
    names = set()
    for v in values if isinstance(values, list) else [values]:
        for tok in str(v).split():
            if tok.startswith("-D"):
                names.add(tok[2:].split("=", 1)[0])
    return names


def symbols(elf: Path, nm: Path | None) -> set[str]:
    if nm is None or not elf.is_file():
        return set()
    out = subprocess.run([str(nm), "-C", str(elf)], capture_output=True, text=True, check=False).stdout
    return {line.split()[-1] for line in out.splitlines() if line.split()}


FIXTURE_SYMBOL_RE = re.compile(r"k1_emu_fixture|k1_render_trace|rtrace_")
FIXTURE_STRINGS = (b"EMU_FIXTURE_ARMED", b"K1EMUSC2", b"EMU_END reason", b"RTRACE-BEGIN")


def normal_build_check(sc: dict, out: Path, nm: Path | None) -> dict:
    """WP3: actual normal-target build, effective flags and symbols, with a positive control."""
    prof = sc["profile"]
    rec = build(prof["product_env"], out / "build-product.log", sc)
    env = effective_env(prof["product_env"])
    emu_env = effective_env(prof["env"])
    product_flags = flag_names(env.get("build_flags", []))
    emu_flags = flag_names(emu_env.get("build_flags", []))
    forbidden = set(prof["forbidden_in_product"])
    leaked = sorted(product_flags & forbidden)
    src_flags = " ".join(env.get("build_src_flags", []) if isinstance(env.get("build_src_flags"), list)
                         else [str(env.get("build_src_flags", ""))])
    forced_clock = "k1_emu_clock_force" in src_flags
    added = sorted(emu_flags - product_flags)
    removed = sorted(product_flags - emu_flags)
    elf = build_dir_for(sc, prof["product_env"]) / "firmware.elf"
    emu_elf = build_dir_for(sc, prof["env"]) / "firmware.elf"
    prod_syms = {s for s in symbols(elf, nm) if FIXTURE_SYMBOL_RE.search(s)}
    emu_syms = {s for s in symbols(emu_elf, nm) if FIXTURE_SYMBOL_RE.search(s)}
    blob = elf.read_bytes() if elf.is_file() else b""
    emu_blob_bytes = emu_elf.read_bytes() if emu_elf.is_file() else b""
    prod_strings = [s.decode() for s in FIXTURE_STRINGS if s in blob]
    emu_strings = [s.decode() for s in FIXTURE_STRINGS if s in emu_blob_bytes]
    identities = json.loads((REPO / "scripts/platformio/k1_device_identities.json").read_text())
    blocked = prof["env"] in identities.get("blocked_envs", {})
    ok = (rec["exit_code"] == 0 and not leaked and not forced_clock and not prod_syms and not prod_strings
          and set(added) == set(prof["adapter_flags"]) and not removed and blocked
          and bool(emu_syms) and bool(emu_strings) and nm is not None)
    return {
        "status": "PASS" if ok else "FAIL", "build": rec,
        "product_flags_forbidden_present": leaked, "product_forced_clock_include": forced_clock,
        "emu_minus_product_flags": added, "product_minus_emu_flags": removed,
        "declared_adapter_flags": prof["adapter_flags"],
        "product_fixture_symbols": sorted(prod_syms)[:20], "product_fixture_strings": prod_strings,
        "positive_control_emu_symbols": len(emu_syms), "positive_control_emu_strings": emu_strings,
        "emu_env_upload_blocked": blocked, "nm": str(nm) if nm else None,
    }


# --------------------------------------------------------------------------
# PCM assets
# --------------------------------------------------------------------------

def _read_c_array_inc(path: Path) -> bytes:
    text = path.read_text()
    body = text[text.index("{") + 1:text.rindex("}")]
    values = [int(v, 0) for v in re.findall(r"-?0x[0-9a-fA-F]+|-?\d+", body)]
    if all(-32768 <= v <= 32767 for v in values) and "int16_t" in text:
        return array.array("h", values).tobytes()
    return bytes(v & 0xFF for v in values)


def _sample_position(seg: dict, field: str, rate: int) -> int:
    index = field + ("_samples" if field == "zeros" else "_sample")
    millis = field + "_ms"
    if (index in seg) == (millis in seg):
        raise provenance.ProvenanceError(f"provide exactly one of {index} or {millis}")
    value = seg.get(index, seg.get(millis))
    if type(value) is not int or value < 0:
        raise provenance.ProvenanceError(f"invalid {field} sample position")
    return value if index in seg else value * rate // 1000


def _generated_manifest(generator: Path, pcm: bytes, purpose: str) -> dict:
    return {"source_class": "other_recording", "source_path": str(generator.resolve().relative_to(REPO)),
            "source_sha256": sha256_file(generator), "pcm_sha256": sha256_bytes(pcm),
            "capture_device": "Deterministic software generator", "capture_date": dt.date.today().isoformat(),
            "capture_purpose": purpose, "music_over_background_db": None, "captain_listened": False}


def load_asset(sc: dict, aid: str, cache: dict, workdir: Path) -> tuple[bytes, dict]:
    a = sc.get("assets", {}).get(aid)
    if not isinstance(a, dict) or "qualification" in a:
        raise provenance.ProvenanceError(f"assets.{aid}: declare provenance, never a qualification string")
    rate = sc["time"]["rate_hz"]
    meta = {"id": aid, "kind": a.get("kind"), "origin": a.get("origin")}
    # A concatenation is reconstructed from individually verified sources. A caller
    # cannot replace a verified recipe by seeding the cache with unrelated bytes.
    derived = a.get("kind") in ("concat", "generated_control")
    if derived and "provenance" in a:
        raise provenance.ProvenanceError("generated input takes provenance from its recipe")
    if aid in cache and not derived:
        pcm, _ = cache[aid]
        if not isinstance(pcm, bytes) or len(pcm) % 2 or not pcm:
            raise provenance.ProvenanceError("cached PCM must be immutable bytes")
        digest = sha256_bytes(pcm)
        try:
            receipt = provenance.validate_input(a.get("provenance"), pcm_sha256=digest)
        except provenance.UnregisteredPCM:
            if a.get("kind") != "inventory_excerpt":
                raise
            # This conversion has no pinned output. Re-decode rather than trusting
            # the caller-supplied cached bytes or metadata.
            regenerated, receipt = load_asset(sc, aid, {}, workdir)
            if regenerated != pcm:
                raise provenance.ProvenanceError("cached input differs from freshly decoded master")
            return regenerated, receipt
        if a.get("sha256") and a["sha256"] != digest:
            raise provenance.ProvenanceError("cached PCM differs from scenario digest")
        if a.get("samples") is not None and a["samples"] != len(pcm) // 2:
            raise provenance.ProvenanceError("cached PCM length differs from scenario")
        if a.get("source_sha256") and a["source_sha256"] != receipt["manifest"]["source_sha256"]:
            raise provenance.ProvenanceError("cached source differs from scenario digest")
        return pcm, {**meta, **receipt, "samples": len(pcm) // 2, "sha256": receipt["manifest"]["pcm_sha256"]}
    if a["kind"] == "c_array_inc":
        src = REPO / a["path"]
        pcm = _read_c_array_inc(src)
        meta["source"] = a["path"]
    elif a["kind"] == "inventory_excerpt":
        inv = json.loads((REPO / a["inventory"]).read_text())
        entry = next((f for f in inv["fixtures"] if f["id"] == a["fixture_id"]), None)
        if entry is None:
            raise ScenarioError(f"assets.{aid}: fixture {a['fixture_id']} not in inventory")
        src = Path(os.path.expanduser(entry["path"]))
        if not src.is_absolute():
            src = REPO / src
        meta.update({"inventory": a["inventory"], "fixture_id": a["fixture_id"], "fixture_status": entry.get("status"),
                     "fixture_required": entry.get("required"), "fixture_type": entry.get("fixture_type")})
        if not src.is_file() and a.get("provenance"):
            # A local master may move; the inventory digest and manifest still bind it.
            fallback = provenance.resolve_path(provenance.read_manifest(a["provenance"])["source_path"])
            if a.get("source_sha256") and fallback.is_file() and sha256_file(fallback) == a["source_sha256"]:
                src = fallback
        if not src.is_file():
            raise FileNotFoundError(f"asset {aid}: source {src} is not accessible")
        meta["source_sha256"] = sha256_file(src)
        if a.get("source_sha256") and a["source_sha256"] != meta["source_sha256"]:
            raise ScenarioError(f"assets.{aid}: source sha256 {meta['source_sha256']} != declared")
        manifest = provenance.read_manifest(a.get("provenance"))
        if manifest["source_sha256"] != meta["source_sha256"]:
            raise provenance.ProvenanceError("decoded source differs from the audio manifest")
        provenance._validate(manifest, manifest["pcm_sha256"], decoded=True)
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            raise FileNotFoundError(f"asset {aid}: ffmpeg is not accessible for the declared conversion")
        ex = a["excerpt"]
        conv = a["conversion"]
        raw = workdir / f"asset-{aid}.raw.s16le"
        cmd = [ffmpeg, "-y", "-nostdin", "-v", "error", "-ss", f"{ex['start_ms'] / 1000:.3f}", "-t",
               f"{ex['duration_ms'] / 1000:.3f}", "-i", str(src), "-map", "0:a:0", "-ac", "1", "-ar", str(rate),
               "-af", "aresample=resampler=soxr" if conv.get("resampler") == "soxr" else "anull",
               "-f", "s16le", "-acodec", "pcm_s16le", str(raw)]
        subprocess.run(cmd, check=True)
        version = subprocess.run([ffmpeg, "-version"], capture_output=True, text=True).stdout.splitlines()[0]
        samples = array.array("h")
        samples.frombytes(raw.read_bytes())
        peak = max((abs(s) for s in samples), default=0)
        target = conv["gain"]["peak"]
        gain = (target / peak) if peak else 1.0
        scaled = array.array("h", (max(-32768, min(32767, int(round(s * gain)))) for s in samples))
        pcm = scaled.tobytes()
        meta.update({"excerpt": ex, "conversion": {**conv, "ffmpeg": version, "argv": cmd[1:],
                                                   "decoded_peak": peak, "applied_gain": gain}})
    elif a["kind"] == "preloaded":
        raise provenance.ProvenanceError("preloaded audio requires PCM bytes")
    elif a["kind"] == "generated_control":
        # case_pcm dispatches the closed synthetic generator list. Never dispatch
        # a file source through this diagnostic-only path.
        sys.path.insert(0, str(REPO / "scripts/regression-harness"))
        import tempo_lane_emu
        recipe = a["generator"]
        if recipe.get("kind") != "synthetic":
            raise provenance.ProvenanceError("generated control requires a synthetic recipe")
        pcm, details = tempo_lane_emu.case_pcm({"source": recipe}, workdir)
        meta.update(manifest=_generated_manifest(Path(tempo_lane_emu.__file__), pcm, details["source"]),
                    qualification="synthetic_diagnostic", k1_microphone_evidence=False)
    elif a["kind"] == "concat":
        parts = []
        segs = []
        lineages = []
        for seg in a["segments"]:
            if "zeros_ms" in seg or "zeros_samples" in seg:
                n = _sample_position(seg, "zeros", rate)
                if n == 0:
                    raise provenance.ProvenanceError("empty zero segment")
                parts.append(b"\0" * (2 * n))
                segs.append({"zeros_samples": n, "label": seg.get("label", "diagnostic zero section")})
            else:
                src_pcm, parent = load_asset(sc, seg["asset"], cache, workdir)
                lineages.append(parent)
                lo = _sample_position(seg, "from", rate)
                hi = _sample_position(seg, "to", rate)
                if not lo < hi <= len(src_pcm) // 2:
                    raise provenance.ProvenanceError("audio segment outside verified source")
                parts.append(src_pcm[2 * lo:2 * hi])
                segs.append({"asset": seg["asset"], "from_sample": lo, "to_sample": hi, "label": seg.get("label")})
        pcm = b"".join(parts)
        if not pcm:
            raise provenance.ProvenanceError("empty generated input")
        music = (all(row["qualification"] == "real_music" for row in lineages)
                 and not any("zeros_samples" in seg for seg in segs))
        if not lineages:
            meta["manifest"] = _generated_manifest(Path(__file__), pcm, "Generated digital silence")
        meta.update(segments=segs, sources=lineages, qualification="real_music" if music else "diagnostic_composite",
                    k1_microphone_evidence=music and all(row["k1_microphone_evidence"] for row in lineages))
    else:  # pragma: no cover - schema already restricts kinds
        raise ScenarioError(aid)
    meta["samples"] = len(pcm) // 2
    meta["sha256"] = sha256_bytes(pcm)
    if derived and aid in cache and pcm != cache[aid][0]:
        raise provenance.ProvenanceError("cached audio differs from verified generator or composition")
    if not derived:
        receipt = provenance._validate(a.get("provenance"), meta["sha256"], decoded=(a["kind"] == "inventory_excerpt"))
        if sha256_file(src) != receipt["manifest"]["source_sha256"]:
            raise provenance.ProvenanceError("decoded source differs from the audio manifest")
        meta.update(receipt)
    if a.get("sha256") and a["sha256"] != meta["sha256"]:
        raise ScenarioError(f"assets.{aid}: PCM sha256 {meta['sha256']} != declared {a['sha256']}")
    if a.get("samples") and a["samples"] != meta["samples"]:
        raise ScenarioError(f"assets.{aid}: {meta['samples']} samples != declared {a['samples']}")
    cache[aid] = (pcm, meta)
    return cache[aid]


# --------------------------------------------------------------------------
# Running one case
# --------------------------------------------------------------------------

def case_commands(sc: dict, case: dict) -> list[dict]:
    cmds = []
    if case.get("composition"):
        cmds += [{"hop": 0, "text": t, "expect": "applied"} for t in sc["compositions"][case["composition"]]["commands"]]
    cmds += [{"hop": c["hop"], "text": c["text"], "expect": c.get("expect", "applied")} for c in case.get("commands", [])]
    order = sorted(range(len(cmds)), key=lambda i: (cmds[i]["hop"], i))
    return [cmds[i] for i in order]


def case_client_lines(sc: dict, case: dict) -> list[dict]:
    """Command lines the existing client delivers, each at its declared replay hop."""
    cl = case.get("client") or {}
    lines = []
    if cl.get("composition"):
        lines += [{"hop": 0, "text": t, "expect": "applied"} for t in sc["compositions"][cl["composition"]]["commands"]]
    lines += [{"hop": c["hop"], "text": c["text"], "expect": c.get("expect", "applied")} for c in cl.get("commands", [])]
    order = sorted(range(len(lines)), key=lambda i: (lines[i]["hop"], i))
    return [lines[i] for i in order]


def resolve_client(sc: dict) -> tuple[list[str] | None, dict]:
    """The declared existing client, resolved on PATH. Never installed or fetched."""
    spec = sc.get("client") or {}
    argv = list(spec.get("argv") or [])
    exe = shutil.which(argv[0]) if argv else None
    rec = {"name": spec.get("name"), "declared_argv": argv, "executable": exe}
    if exe is None:
        return None, rec
    try:
        rec["version"] = subprocess.run([exe, "--version"], capture_output=True, text=True,
                                        timeout=60).stdout.strip().splitlines()[-1:]
    except (OSError, subprocess.SubprocessError) as exc:
        rec["version_error"] = repr(exc)
    return [exe, *argv[1:]], rec


def run_case(sc: dict, cid: str, out: Path, emu: Path, build_dir: Path, assets: dict,
             results: dict) -> dict:
    case = sc["cases"][cid]
    run_dir = out / cid
    run_dir.mkdir()
    hop = sc["time"]["hop_samples"]
    rate = sc["time"]["rate_hz"]
    rec = {"case": cid, "purpose": case.get("purpose"), "dir": str(run_dir)}
    try:
        pcm, pmeta = load_asset(sc, case["pcm"], assets, out)
    except provenance.ProvenanceError as exc:
        rec.update(status="FAIL", reasons=[str(exc)])
        return rec
    except FileNotFoundError as exc:
        rec.update(status="DEFERRED_EXTERNAL", reasons=[str(exc)])
        return rec
    rec["pcm"] = pmeta
    real = len(pcm) // 2
    if real % hop and case.get("partial_hop", "reject") == "reject":
        rec.update(status="FAIL", reasons=[f"PCM has {real} samples, not a multiple of {hop}, and partial_hop=reject"])
        return rec
    tail_hops = case.get("tail_hops", 0)
    total_hops = -(-real // hop) + tail_hops
    cap = case.get("capture", {})
    start = cap.get("start_hop", 0)
    end = cap.get("end_hop")
    end = total_hops if end is None else min(end, total_hops)
    every = cap.get("every", 1)
    n_capture = len(range(start, end, every))
    if n_capture > 2000:
        rec.update(status="FAIL", reasons=[f"window needs {n_capture} frames; trace capacity is 2000"])
        return rec
    cmds = case_commands(sc, case)
    client_lines = case_client_lines(sc, case)
    client_argv = None
    if client_lines:
        client_argv, client_rec = resolve_client(sc)
        rec["client_resolution"] = client_rec
        if client_argv is None:
            rec.update(status="DEFERRED_EXTERNAL",
                       reasons=[f"declared client {client_rec['declared_argv'][:1]} is not on PATH (named dependency)"])
            return rec
    for c in cmds + client_lines:
        if c["hop"] >= total_hops:
            rec.update(status="FAIL", reasons=[f"command at hop {c['hop']} is beyond the {total_hops} declared hops"])
            return rec
    blob_cmds = [(c["hop"], c["text"]) for c in cmds] + [(c["hop"], c["text"], emu_blob.CMD_CLIENT)
                                                        for c in client_lines]
    blob_cmds.sort(key=lambda e: e[0])
    rx_records = b""
    if case.get("rx_stream"):
        # RX-record adapter: hop-tagged raw bytes for the production check_serial().
        rxs = case["rx_stream"]
        sched = Path(rxs["schedule"])
        rx_records = sched.read_bytes()
        rec["rx_stream"] = {"schedule": str(sched), "sha256": sha256_bytes(rx_records),
                            "records": len(rx_records) // emu_blob.RX_RECORD_BYTES}
        if rxs.get("sha256") and rxs["sha256"] != rec["rx_stream"]["sha256"]:
            rec.update(status="FAIL", reasons=["rx schedule sha256 differs from the declared value"])
            return rec
        last = 0
        for k in range(0, len(rx_records), emu_blob.RX_RECORD_BYTES):
            h = int.from_bytes(rx_records[k:k + 4], "little")
            if h < last or h >= total_hops:
                rec.update(status="FAIL", reasons=[f"rx record {k // emu_blob.RX_RECORD_BYTES} hop {h} out of order or beyond {total_hops} hops"])
                return rec
            last = h
    ep = case.get("epoch", {"policy": "boot_monotonic"})
    flash_spec = case.get("flash", {"from": "blank", "recovery": False})
    run_id = uuid.uuid4().hex
    spec = emu_blob.BlobSpec(run_id=run_id, sample_rate=rate, hop_samples=hop, pcm=pcm,
                             pad_samples=tail_hops * hop, capture_start_hop=start, capture_end_hop=end,
                             capture_every=every, recovery=bool(flash_spec.get("recovery")),
                             commands=blob_cmds,
                             stall_ms=case.get("stall_ms", 20000), epoch_policy=ep["policy"],
                             declared_epoch_us=ep.get("us", 0),
                             novelty_trace=bool(case.get("trace_novelty")),
                             client_transport=bool(client_lines), rx_records=rx_records)
    blob, payload_crc = emu_blob.build_blob(spec)
    boot = (build_dir / "bootloader.bin").read_bytes()
    parts = (build_dir / "partitions.bin").read_bytes()
    app = (build_dir / "firmware.bin").read_bytes()
    boot_at = emu_blob.BOOTLOADER_AT_BY_CHIP[chip_of(sc)]
    if flash_spec["from"] == "blank":
        flash = emu_blob.merge_flash(boot, parts, app, boot_at)
        input_fs = None
    else:
        src = results.get(flash_spec["from"])
        if not src or src.get("status") != "PASS" or not src.get("flash_after"):
            rec.update(status="FAIL", reasons=[f"source flash case {flash_spec['from']} did not produce a passing saved flash"])
            return rec
        flash = bytearray(Path(src["flash_after"]).read_bytes())
        # Same built image; only the LittleFS region carries over from the saved run.
        fresh = emu_blob.merge_flash(boot, parts, app, boot_at)
        fs = emu_blob.littlefs_region(flash)
        flash = fresh
        flash[emu_blob.LITTLEFS_AT:emu_blob.LITTLEFS_AT + emu_blob.LITTLEFS_SIZE] = fs
        input_fs = sha256_bytes(fs)
    emu_blob.place_blob(flash, blob)
    flash_path = run_dir / "flash-run.bin"
    flash_path.write_bytes(flash)
    (run_dir / "scenario-blob.bin").write_bytes(blob)
    executed = {
        "flash_sha256": sha256_bytes(bytes(flash)),
        "app_region_matches_build": emu_blob.app_region(flash, len(app)) == app,
        "app_sha256": sha256_bytes(app), "scenario_blob_sha256": sha256_bytes(blob),
        "payload_crc32": f"{payload_crc:08x}", "input_littlefs_sha256": input_fs or sha256_bytes(emu_blob.littlefs_region(flash)),
        "input_flash_from": flash_spec["from"], "image_patched": False,
    }
    elf = run_dir / "firmware.elf"
    place_copy(build_dir / "firmware.elf", elf)
    emu_cfg = sc["profile"]["emulator"]
    base = [str(emu), "--chip", emu_cfg["chip"], "--firmware", str(flash_path), "--elf", str(elf),
            "--psram-size", emu_cfg["psram"], "--net", "user",
            "--batch-size", str(emu_cfg["batch_size"]), "--timeout", f"{emu_cfg['timeout_s']}s"]
    if case.get("save_state"):
        base.append("--save-state")
    t0 = time.time()
    client_reasons: list[str] = []
    if client_lines:
        # Existing client -> run-owned pty -> product USBSerial; trace on UART1.
        cres = emu_client.run_client_case(
            emu_argv=base, client_argv=client_argv,
            lines=[emu_client.ClientLine(c["hop"], c["text"], c["expect"]) for c in client_lines],
            run_dir=run_dir, timeout_s=emu_cfg["timeout_s"] + 60)
        code = cres.exit_code
        argv = [str(emu), *cres.record["emulator_argv"]]
        client_reasons = [f"client: {r}" for r in cres.reasons]
        terminal = (run_dir / "client-terminal.txt").read_bytes()
        rb_reasons, segments = emu_client.check_readback(terminal, cres.record["typed"])
        client_reasons += [f"client readback: {r}" for r in rb_reasons]
        rec["client"] = {**cres.record, "readback": segments}
        # The emulator's own --exit-on follows the USB console, so the runner
        # observes the terminal string on the UART1 trace and stops the child.
        process = ec.Process(code, cres.terminal_observed)
    else:
        argv = [*base[:base.index("--batch-size")], "--console", "uart0", *base[base.index("--batch-size"):],
                "--exit-on", "[RTRACE-END]"]
        with (run_dir / "uart.txt").open("w") as so, (run_dir / "emu-stderr.txt").open("w") as se:
            try:
                proc = subprocess.run(argv, stdout=so, stderr=se, timeout=emu_cfg["timeout_s"] + 60)
                code = proc.returncode
            except subprocess.TimeoutExpired:
                code = -9
        stderr = (run_dir / "emu-stderr.txt").read_text(errors="replace")
        process = ec.Process(code, "Exit-on string" in stderr)
    wall = round(time.time() - t0, 2)
    uart = (run_dir / "uart.txt").read_text(errors="replace")
    (run_dir / "exit_code.txt").write_text(f"{code}\n")
    expect = ec.Expect(
        run_id=run_id, payload_crc32=payload_crc, real_samples=real, pad_samples=tail_hops * hop,
        rate_hz=rate, hop_samples=hop, capture_start_hop=start, capture_end_hop=end, capture_every=every,
        recovery=bool(flash_spec.get("recovery")), commands=cmds,
        end_reason=case.get("expect", {}).get("end_reason", "eof"), saves=case.get("expect", {}).get("saves"),
        epoch_policy=ep["policy"], declared_epoch_us=ep.get("us"),
        client_commands=client_lines, client_transport=bool(client_lines))
    decode_error = None
    cap_obj = None
    try:
        cap_obj = ec.decode(uart)
    except ec.CaptureError as exc:
        decode_error = str(exc)
    reasons = ec.accept(cap_obj, expect, process, decode_error) + client_reasons
    status = "PASS" if not reasons else "FAIL"
    flash_after = None
    if case.get("save_state"):
        flash_after = str(flash_path)
        executed["output_littlefs_sha256"] = sha256_bytes(emu_blob.littlefs_region(flash_path.read_bytes()))
        executed["littlefs_changed"] = executed["output_littlefs_sha256"] != executed["input_littlefs_sha256"]
    rec.update({
        "status": status, "reasons": reasons, "run_id": run_id, "argv": argv[1:], "exit_code": code,
        "exit_on_found": process.exit_on_found, "wall_seconds": wall, "executed": executed,
        "requested": {"real_samples": real, "tail_hops": tail_hops, "total_hops": total_hops,
                      "capture": {"start_hop": start, "end_hop": end, "every": every, "frames": n_capture},
                      "epoch": ep, "commands": cmds, "client_commands": client_lines,
                      "flash": flash_spec, "stall_ms": spec.stall_ms},
        "flash_after": flash_after,
    })
    if cap_obj is not None:
        rec["observed"] = {
            "frames": len(cap_obj.frames), "payload_sha256": ec.payload_sha256(cap_obj),
            "header": cap_obj.header, "end": cap_obj.ends[0] if cap_obj.ends else None,
            "epoch": cap_obj.epochs[0] if cap_obj.epochs else None,
            "saves": cap_obj.saves, "rejects": cap_obj.rejects, "power_limits": cap_obj.power_limits,
            "boot_show_state": cap_obj.show_states[0]["hex"] if cap_obj.show_states else None,
            "nonzero_frames": {"A": sum(1 for f in cap_obj.frames if any(f.A)),
                               "B": sum(1 for f in cap_obj.frames if any(f.B))},
        }
        if client_lines:
            # Original text, parser outcome, and the generation the applied state
            # first reaches (a line applied before hop h affects generation h+1).
            hstates = [s for s in cap_obj.show_states if s.get("when") == "hcmd"]
            rec["observed"]["client_commands"] = [
                {"hop": int(h.get("hop", -1)), "text": h.get("text"),
                 "rejected": (r or {}).get("rejected") == "1",
                 "first_effect_generation": int(h.get("hop", -1)) + 1,
                 "show_state_hex": (s or {}).get("hex")}
                for h, r, s in zip(cap_obj.host_commands,
                                   cap_obj.host_results + [None] * len(cap_obj.host_commands),
                                   hstates + [None] * len(cap_obj.host_commands))]
            rec["observed"]["client_gates"] = cap_obj.client_gates
    rec["_capture"] = cap_obj
    rec["_uart"] = uart
    rec["_expect"] = expect
    rec["_process"] = process
    return rec


# --------------------------------------------------------------------------
# Comparisons
# --------------------------------------------------------------------------

def _by_hop(cap: ec.Capture, hop_samples: int) -> dict[int, ec.Frame]:
    out = {}
    for f in cap.frames:
        h = ec.frame_hop(cap, f, hop_samples)
        if h is not None:
            out[h] = f
    return out


def _decode_show_state(hex_text: str) -> dict:
    """Independent reader of the K1ShowState V1 encoding (oracle for the firmware codec)."""
    b = bytes.fromhex(hex_text)
    magic, version, _ = struct.unpack_from("<IHH", b, 0)
    off = 8

    def preset():
        nonlocal off
        fmt = "<BBffffffBBBBfBB"
        vals = struct.unpack_from(fmt, b, off)
        off += struct.calcsize(fmt)
        keys = ["lightshow_mode", "mirror_enabled", "photons", "chroma", "mood", "saturation", "prism_count",
                "incandescent_filter", "incandescent_mode", "base_coat", "reverse_order", "auto_color_shift",
                "base_coat_intensity", "palette_index", "palette_mode_enabled"]
        return dict(zip(keys, vals))

    p, s = preset(), preset()
    e = dict(zip(["enabled", "mode", "strength", "spread", "rotation", "uniform", "dual"],
                 struct.unpack_from("<BBfBBBB", b, off)))
    off += struct.calcsize("<BBfBBBB")
    enable = b[off]
    off += 1
    crc = struct.unpack_from("<I", b, off)[0]
    return {"magic": magic, "version": version, "primary": p, "secondary": s, "edge": e,
            "enable_secondary": enable, "crc_ok": zlib.crc32(b[8:off]) == crc, "bytes": len(b)}


def _encode_show_state(d: dict) -> str:
    keys = ["lightshow_mode", "mirror_enabled", "photons", "chroma", "mood", "saturation", "prism_count",
            "incandescent_filter", "incandescent_mode", "base_coat", "reverse_order", "auto_color_shift",
            "base_coat_intensity", "palette_index", "palette_mode_enabled"]
    payload = struct.pack("<BBffffffBBBBfBB", *[d["primary"][k] for k in keys])
    payload += struct.pack("<BBffffffBBBBfBB", *[d["secondary"][k] for k in keys])
    e = d["edge"]
    payload += struct.pack("<BBfBBBB", e["enabled"], e["mode"], e["strength"], e["spread"], e["rotation"],
                           e["uniform"], e["dual"])
    payload += bytes([d["enable_secondary"]])
    return (struct.pack("<IHH", d["magic"], d["version"], 0) + payload
            + struct.pack("<I", zlib.crc32(payload) & 0xFFFFFFFF)).hex()


FIELD_OF_COMMAND = {
    "set_mode": ("primary", "lightshow_mode"), "secondary_mode": ("secondary", "lightshow_mode"),
    "palette_index": ("primary", "palette_index"), "secondary_palette_index": ("secondary", "palette_index"),
    "photons": ("primary", "photons"), "secondary_photons": ("secondary", "photons"),
    "chroma": ("primary", "chroma"), "secondary_chroma": ("secondary", "chroma"),
    "mood": ("primary", "mood"), "secondary_mood": ("secondary", "mood"),
    "saturation": ("primary", "saturation"), "secondary_saturation": ("secondary", "saturation"),
    "edge_enabled": ("edge", "enabled"), "edge_strength": ("edge", "strength"), "edge_spread": ("edge", "spread"),
    "secondary_enabled": (None, "enable_secondary"),
    "reverse_order": ("primary", "reverse_order"),
    "secondary_reverse_order": ("secondary", "reverse_order"),
}


def requested_fields_mismatch(commands: list[dict], state: dict) -> list[str]:
    """Check the applied state holds what each composition command asked for."""
    bad = []
    for c in commands:
        name, _, value = c["text"].partition("=")
        if name not in FIELD_OF_COMMAND:
            continue
        grp, key = FIELD_OF_COMMAND[name]
        got = state[key] if grp is None else state[grp][key]
        want = {"true": 1, "false": 0}.get(value, None)
        want = float(value) if want is None else want
        if abs(float(got) - want) > 1e-6:
            bad.append(f"{name}: applied {got} != requested {value}")
    return bad


def last_state_before_save(cap: ec.Capture) -> str | None:
    """Applied show state (shown readback) immediately before the save command."""
    save_hop = next((int(c["hop"]) for c in cap.commands + cap.host_commands if c["text"] == "save_show"), None)
    best = None
    for st in cap.show_states:
        if st["when"] == "shown" and save_hop is not None and int(st["gen"]) <= save_hop:
            best = st["hex"]
    return best


def evaluate_comparison(comp: dict, results: dict, hop_samples: int) -> dict:
    kind = comp["kind"]
    a = results.get(comp.get("a"))
    b = results.get(comp.get("b"))
    out = {"id": comp["id"], "kind": kind, "a": comp.get("a"), "b": comp.get("b"),
           "criterion": comp.get("criterion"), "label": comp.get("label")}
    needed = [x for x in (comp.get("a"), comp.get("b"), comp.get("before_case"), comp.get("default_case")) if x]
    missing = [x for x in needed if x not in results]
    if missing:
        out.update(status="NOT_RUN", detail=f"case(s) not in this suite: {missing}")
        return out
    deferred = [x for x in needed if results[x].get("status") == "DEFERRED_EXTERNAL"]
    if deferred:
        out.update(status="DEFERRED_EXTERNAL", detail=f"depends on deferred case(s) {deferred}")
        return out
    failed = [x for x in needed if results[x].get("status") != "PASS"]
    if failed:
        out.update(status="FAIL", detail=f"case(s) {failed} were not accepted")
        return out
    ca, cb = a["_capture"], b["_capture"] if b else None
    if kind == "case":
        first = ca.sidecars.get(0)
        end = ca.ends[0] if ca.ends else {}
        ep = ca.epochs[0] if ca.epochs else {}
        out.update(status="PASS", detail=(
            f"accepted: end={end.get('reason')} admitted={end.get('admitted')} processed={end.get('processed')} "
            f"published={end.get('published')} shown={end.get('last_shown')} captured={end.get('captured')}; "
            f"epoch {ep.get('policy')} {ep.get('epoch_us')} us; first captured hop app_us={first.app_us if first else None} "
            f"(processed {first.processed if first else None})"))
        return out
    if kind == "reverse":
        edge = comp["edge"]
        other = "B" if edge == "A" else "A"
        start = comp["from_hop"]
        fa, fb = _by_hop(ca, hop_samples), _by_hop(cb, hop_samples)
        bad = []
        changed = 0
        for hop in sorted(fa.keys() & fb.keys()):
            original = getattr(fa[hop], edge)
            # Independent wire oracle: permute complete G16/R16/B16 pixels,
            # never reverse bytes within a channel or alter the other edge.
            expected = b"".join(original[i:i + 6] for i in range(len(original) - 6, -1, -6)) if hop >= start else original
            if hop >= start and expected != original:
                changed += 1
            if getattr(fb[hop], edge) != expected or getattr(fb[hop], other) != getattr(fa[hop], other):
                bad.append(hop)
        ok = bool(fa) and fa.keys() == fb.keys() and not bad and changed > 0
        out.update(status="PASS" if ok else "FAIL", detail=(
            f"edge {edge}: full 48-bit pixel reversal from hop {start}; "
            f"asymmetric frames={changed}, mismatch hops={bad[:10]}, other edge unchanged required"))
        return out
    if kind == "semantic_continuity":
        frames = ca.frames
        ms = [ca.meanings.get(f.index) for f in frames]
        missing = sum(1 for m in ms if m is None)
        mismatched = [f.index for f, m in zip(frames, ms) if m is not None and m.producer() != m.consumed()]
        gens_ok = all(m.c_generation == ca.sidecars[f.index].generation for f, m in zip(frames, ms) if m)
        seq = [(m.c_onset_seq, m.c_beat_seq) for m in ms if m]
        monotone = all(b[0] >= a[0] and b[1] >= a[1] for a, b in zip(seq, seq[1:]))
        ok = bool(frames) and not missing and not mismatched and gens_ok and monotone
        out.update(status="PASS" if ok else "FAIL", detail=(
            f"{len(frames)} frames: producer meaning == render-thread meaning for the same generation on "
            f"{len(frames) - len(mismatched) - missing}/{len(frames)} (first mismatch {mismatched[:1]}); onset/beat sequence "
            f"monotone={monotone}; onset_seq {seq[0][0] if seq else None}->{seq[-1][0] if seq else None}, "
            f"beat_seq {seq[0][1] if seq else None}->{seq[-1][1] if seq else None}"))
        return out
    if kind == "tempo_lane":
        # The repository's own production tempo-lane rule (k1_av_layer_classifier.py) on the
        # render-thread tempo view of every scored frame; no thresholds invented here.
        sys.path.insert(0, str(REPO / "scripts/regression-harness"))
        import k1_av_layer_classifier as avc  # noqa: WPS433
        fx = comp["expect"]
        rows = []
        prev_onset = None
        for f in ca.frames:
            m = ca.meanings[f.index]
            rows.append({"t_ms": ca.sidecars[f.index].app_us // 1000, "bpm": float(m.c_bpm), "lock": m.c_locked,
                         "conf": float(m.c_confidence), "beat": m.c_beat_tick,
                         "onset": int(prev_onset is not None and m.c_onset_seq > prev_onset)})
            prev_onset = m.c_onset_seq
        summary = avc.summarise_production_ap_stream(rows, warm_ms=0, expected_bpm=fx["expected_bpm"])
        summary["lock_frac"] = sum(r["lock"] for r in rows) / max(1, len(rows))
        summary["max_conf"] = max((r["conf"] for r in rows), default=0.0)
        cls, why = avc.classify_production_tempo(summary, expected_bpm=fx["expected_bpm"],
                                                 fixture_type=fx["fixture_type"], tempo_gate=fx.get("tempo_gate"))
        ok = cls in fx["accept"]
        out.update(status="PASS" if ok else "FAIL", classification=cls, detail=(
            f"k1_av_layer_classifier: {cls} ({why}); median bpm {summary['warm_median_bpm']}, near-target "
            f"{summary['warm_near_target_rows']}/{summary['warm_near_target_denominator']}, locked-near "
            f"{summary['warm_locked_near_rows']}, lock_frac {summary['lock_frac']:.2f}, max_conf {summary['max_conf']:.3f}, "
            f"beat ticks {summary['beat_tick_count']}, onsets {summary['onset_count']}"))
        return out
    if kind == "startup_quiet_return":
        x = comp["expect"]
        rows = [(ec.frame_hop(ca, f, hop_samples), ca.sidecars[f.index].app_us, any(f.A), any(f.B)) for f in ca.frames]
        end = ca.ends[0] if ca.ends else {}
        startup_frames = int(end.get("pre_audio_shows", 0))
        before_gate = [r for r in rows if r[1] < x["fade_gate_us"]]
        a_dark_before_gate = bool(before_gate) and not any(r[2] for r in before_gate)
        first_a = next((r for r in rows if r[2]), None)
        b_lit_from_start = bool(rows) and rows[0][3]
        quiet = [r for r in rows if x["zero_from_hop"] <= r[0] < x["return_hop"]]
        last_quiet = quiet[-1] if quiet else None
        dark_by_return = last_quiet is not None and not last_quiet[2] and not last_quiet[3]
        first_dark = next((r[0] for r in quiet if not r[2] and not r[3]), None)
        back = next((r for r in rows if r[0] >= x["return_hop"]), None)
        lit_on_return = back is not None and back[2] and back[3]
        checks = {"startup_traversed": startup_frames >= x["min_startup_frames"],
                  "A_dark_below_fade_gate": a_dark_before_gate,
                  "A_lit_after_gate": first_a is not None and first_a[1] >= x["fade_gate_us"],
                  "B_lit_from_first_hop": b_lit_from_start, "both_dark_before_return": dark_by_return,
                  "both_lit_on_first_return_hop": lit_on_return}
        out.update(status="PASS" if all(checks.values()) else "FAIL",
                   detail=(f"{checks}; startup frames before audio={startup_frames}; first lit A hop={first_a[0] if first_a else None} "
                           f"at app {first_a[1] if first_a else None} us; zero section from hop {x['zero_from_hop']} dark from "
                           f"hop {first_dark}; first return frame hop {back[0] if back else None}"))
        return out
    if kind in ("equal", "differs"):
        va, vb = ec.deterministic_view(ca), ec.deterministic_view(cb)
        same = va == vb
        ok = same if kind == "equal" else not same
        out.update(status="PASS" if ok else "FAIL",
                   detail=f"deterministic payload+source metadata equal={same} frames={len(va)}/{len(vb)} "
                          f"sha {ec.payload_sha256(ca)[:12]}/{ec.payload_sha256(cb)[:12]}")
    elif kind == "isolation":
        edge = 0 if comp["edge"] == "A" else 1
        fa, fb = _by_hop(ca, hop_samples), _by_hop(cb, hop_samples)
        if sorted(fa) != sorted(fb):
            out.update(status="FAIL", detail="hop sets differ; not comparable")
            return out
        pre_diff = changed = other = 0
        first = None
        for h in sorted(fa):
            x, y = (fa[h].A, fa[h].B), (fb[h].A, fb[h].B)
            if h < comp["from_hop"]:
                pre_diff += x != y
            else:
                if x[edge] != y[edge]:
                    changed += 1
                    first = h if first is None else first
                other += x[1 - edge] != y[1 - edge]
        lim = sorted({s.limit_scale for s in cb.sidecars.values()} | {s.limit_scale for s in ca.sidecars.values()})
        ok = pre_diff == 0 and changed > 0 and other == 0 and first == comp["from_hop"] and lim == [255]
        out.update(status="PASS" if ok else "FAIL",
                   detail=f"edge {comp['edge']}: pre-command frames differing={pre_diff}, changed frames={changed} "
                          f"(first at hop {first}), other-edge frames differing={other}, limiter scales={lim}")
    elif kind == "gx_limit_coupling":
        # K1_FE_BOARD_GX (FE profile). The Gx emit block neutralises FastLED's limit and
        # applies k1_fe_gx_led_scale: ONE logical RGB16 scale over both edges, computed from
        # both edges' pre-limit frames (visual/k1_fe_gx_led_power.h). This observes that
        # current behaviour; it does not rule on whether the coupling is product intent.
        # The capture's A/B frames are the packed wire (post-limit); GX lines carry the scale
        # and a CRC-32 of each edge's pre-limit native frame.
        edge = 0 if comp["edge"] == "A" else 1
        other = 1 - edge
        fa, fb = _by_hop(ca, hop_samples), _by_hop(cb, hop_samples)
        ga, gb = ({h: c.gx_limits.get(f.index) for h, f in _by_hop(c, hop_samples).items()} for c in (ca, cb))
        hops = sorted(h for h in fa if h in fb)
        recorded = bool(hops) and all(ga.get(h) is not None and gb.get(h) is not None for h in hops)
        if not recorded:
            out.update(status="FAIL", detail=f"Gx limiter record (GX line) missing on {sum(ga.get(h) is None or gb.get(h) is None for h in hops)}"
                                              f" of {len(hops)} common frames; not a Gx capture")
            return out
        before = [h for h in hops if h < comp["from_hop"]]
        after = [h for h in hops if h >= comp["from_hop"]]
        emit = lambda f, e: (f.A, f.B)[e]
        binding = sum(1 for h in hops if ga[h][0] < 65535)
        pre_scale = sum(ga[h][0] != gb[h][0] for h in before)
        pre_emit = sum((fa[h].A, fa[h].B) != (fb[h].A, fb[h].B) for h in before)
        edge_native = sum(ga[h][1 + edge] != gb[h][1 + edge] for h in after)
        other_native = sum(ga[h][1 + other] != gb[h][1 + other] for h in hops)
        scale_changed = sum(ga[h][0] != gb[h][0] for h in after)
        other_emit = sum(emit(fa[h], other) != emit(fb[h], other) for h in after)
        unexplained = sum(emit(fa[h], other) != emit(fb[h], other) and ga[h][0] == gb[h][0] for h in hops)
        other_lit = sum(any(emit(fb[h], other)) for h in after)
        ok = (binding > 0 and pre_scale == 0 and pre_emit == 0 and edge_native > 0 and other_native == 0
              and scale_changed > 0 and other_emit > 0 and unexplained == 0 and other_lit > 0)
        o = "AB"[other]
        out.update(status="PASS" if ok else "FAIL",
                   detail=f"Gx limiter binding in {binding}/{len(hops)} base frames; before hop {comp['from_hop']}: "
                          f"scale differs {pre_scale}, emitted frames differ {pre_emit}; after: {comp['edge']} "
                          f"pre-limit frames changed {edge_native}, shared scale changed {scale_changed}; edge {o} "
                          f"pre-limit frames differing {other_native} (all hops), emitted {o} frames changed "
                          f"{other_emit} (lit {other_lit}), {o} changes with an equal scale {unexplained}. "
                          f"Observes current behaviour: one Gx scale covers both edges.")
    elif kind == "limit_coupling":
        edge = 0 if comp["edge"] == "A" else 1
        fa, fb = _by_hop(ca, hop_samples), _by_hop(cb, hop_samples)
        sa, sb = ({ec.frame_hop(c, f, hop_samples): c.sidecars[f.index] for f in c.frames} for c in (ca, cb))
        other_native_diff = sum(1 for h in fa if h in fb and (fa[h].A, fa[h].B)[1 - edge] != (fb[h].A, fb[h].B)[1 - edge])
        binding = sum(1 for h, s in sa.items() if s.limit_scale < 255)
        scale_changed = sum(1 for h in sa if h in sb and h >= comp["from_hop"] and sa[h].limit_scale != sb[h].limit_scale)
        pre_changed = sum(1 for h in sa if h in sb and h < comp["from_hop"] and sa[h].limit_scale != sb[h].limit_scale)
        installed = bool(ca.power_limits) and bool(cb.power_limits)
        ok = installed and binding > 0 and other_native_diff == 0 and scale_changed > 0 and pre_changed == 0
        out.update(status="PASS" if ok else "FAIL",
                   detail=f"FastLED power limit installed={installed}; base frames limited={binding}; "
                          f"untouched edge native frames differing={other_native_diff}; shared submission scale "
                          f"changed in {scale_changed} frames after the {comp['edge']}-only command "
                          f"(before: {pre_changed}). The limit is one scale over every registered controller, "
                          f"so an {comp['edge']}-only change moves the other edge's emitted brightness.")
    elif kind == "recovery_state":
        save = results[comp["before_case"]]["_capture"]
        saved = last_state_before_save(save)
        recovered = cb.show_states[0]["hex"] if cb.show_states else None
        fields = None
        if saved and recovered:
            ds, dr = _decode_show_state(saved), _decode_show_state(recovered)
            fields = sorted(f"{grp}.{k}" for grp in ("primary", "secondary", "edge")
                            for k in ds[grp] if ds[grp][k] != dr[grp][k])
            if ds["enable_secondary"] != dr["enable_secondary"]:
                fields.append("enable_secondary")
        saves_ok = any(s.get("kind") == "show" and s.get("ok") == "1" for s in save.saves)
        changed_fs = results[comp["before_case"]]["executed"].get("littlefs_changed")
        cmds = len(cb.commands) + len(cb.host_commands)
        req = results[comp["before_case"]]["requested"]
        requested = [c for c in req["commands"] + req.get("client_commands", []) if c["hop"] == 0]
        not_applied = requested_fields_mismatch(requested, _decode_show_state(saved)) if saved else ["no state"]
        ok = (bool(saved) and saved == recovered and saves_ok and changed_fs and cmds == 0 and not cb.saves
              and not not_applied)
        out.update(status="PASS" if ok else "FAIL",
                   detail=f"applied state before save == recovered boot state: {saved == recovered}; "
                          f"differing fields={fields}; show save ok={saves_ok}; LittleFS changed={changed_fs}; "
                          f"recovery commands={cmds} saves={len(cb.saves)}; requested composition fields "
                          f"applied before save: {not not_applied} {not_applied[:3]}; "
                          f"{_decode_show_state(recovered)['bytes'] if recovered else 0}-byte V1 record")
    elif kind == "fallback_state":
        save = results[comp["before_case"]]["_capture"]
        default = results[comp["default_case"]]["_capture"]
        saved_hex = [st["hex"] for st in save.show_states if st["when"] == "shown"][-1]
        ds, dd = _decode_show_state(saved_hex), _decode_show_state(default.show_states[0]["hex"])
        expected = {**dd, "primary": {**ds["primary"], "palette_index": dd["primary"]["palette_index"],
                                      "palette_mode_enabled": dd["primary"]["palette_mode_enabled"]}}
        exp_hex = _encode_show_state(expected)
        rec_hex = cb.show_states[0]["hex"] if cb.show_states else None
        show_saved = any(s.get("kind") == "show" for s in save.saves)
        cfg_saved = any(s.get("kind") == "config" for s in save.saves)
        ok = rec_hex == exp_hex and cfg_saved and not show_saved and not cb.commands and not cb.saves
        out.update(status="PASS" if ok else "FAIL",
                   detail=f"config saved={cfg_saved}, show file saved={show_saved}; recovered == implementation "
                          f"fallback (primary from saved CONFIG, palettes from the boot palette lock, secondary/edge "
                          f"compiled defaults): {rec_hex == exp_hex}")
    return out


# --------------------------------------------------------------------------
# Planted negative cases: every one goes through ec.accept
# --------------------------------------------------------------------------

def r2_counterexample() -> str:
    """The R2 malformed capture: two valid-CRC frames claiming 135, px=999, bpp=8, edges=7."""
    lines = []
    crc = 0
    for i, (gen, samples) in enumerate(((1, 96), (128, 12288))):
        a = bytes([i + 1]) * 960
        b = bytes([i + 2]) * 960
        crc = zlib.crc32(b, zlib.crc32(a, crc))
        hexa = "".join(a[j + 2:j + 4].hex() + a[j:j + 2].hex() + a[j + 4:j + 6].hex() for j in range(0, 960, 6))
        hexb = "".join(b[j + 2:j + 4].hex() + b[j:j + 2].hex() + b[j + 4:j + 6].hex() for j in range(0, 960, 6))
        lines.append(f"M,{i},{gen},{samples}")
        lines.append(f"F,{i},{i},18,{hexa},{hexb}")
    return (f"[RTRACE-BEGIN frames=135 every=1 px=999 fmt=rgb16hex bpp=8 edges=7 crc32={crc:08x}]\n"
            + "\n".join(lines) + "\n[RTRACE-END]\n")


def planted_cases(base: dict) -> list[dict]:
    uart, expect, process = base["_uart"], base["_expect"], base["_process"]
    lines = uart.splitlines()
    out = []

    def run(name: str, text: str, exp: ec.Expect, proc: ec.Process, needle: str) -> None:
        err = None
        cap = None
        try:
            cap = ec.decode(text)
        except ec.CaptureError as exc:
            err = str(exc)
        reasons = ec.accept(cap, exp, proc, err)
        hit = any(needle in r for r in reasons)
        out.append({"name": name, "rejected": bool(reasons), "expected_reason": needle,
                    "reason_matched": hit, "ok": bool(reasons) and hit, "reasons": reasons[:4]})

    def edit(pred, fn) -> str:
        done = False
        res = []
        for line in lines:
            if not done and pred(line):
                done = True
                r = fn(line)
                if r is not None:
                    res.extend(r if isinstance(r, list) else [r])
            else:
                res.append(line)
        return "\n".join(res) + "\n"

    run("r2-malformed-counterexample", r2_counterexample(), expect, ec.Process(1, False), "header px")
    run("missing-sidecar", edit(lambda l: l.startswith("S,"), lambda l: None), expect, process, "without a sidecar")
    run("duplicate-sidecar", edit(lambda l: l.startswith("S,"), lambda l: [l, l]), expect, process, "duplicate sidecar")
    run("missing-channel", edit(lambda l: l.startswith("F,"), lambda l: ",".join(l.split(",")[:5])), expect, process,
        "two edges")
    run("corrupted-payload", edit(lambda l: l.startswith("F,"),
                                  lambda l: l[:-1] + ("0" if l[-1] != "0" else "1")), expect, process, "native crc")
    wrong = ec.Expect(**{**expect.__dict__, "run_id": uuid.uuid4().hex})
    run("wrong-invocation", uart, wrong, process, "armed run=")
    run("failed-process", uart, expect, ec.Process(1, True), "process exit code 1")
    run("missing-terminal", uart.replace("[RTRACE-END]", "[RTRACE-CUT]"), expect, process, "RTRACE-END count")
    run("duplicate-header-key", uart.replace("[RTRACE-BEGIN frames=", "[RTRACE-BEGIN px=160 frames=", 1), expect,
        process, "duplicate key px")
    run("historical-receipt-substituted",
        uart.replace(f"run={expect.run_id}", "run=physical-rpl-004"), expect, process, "armed run=")
    return out


# --------------------------------------------------------------------------
# Historical references (labelled; never part of the software result)
# --------------------------------------------------------------------------

def historical_references(sc: dict) -> list[dict]:
    out = []
    for item in sc.get("historical", []):
        path = Path(os.path.expanduser(item["path"]))
        rec = {"id": item["id"], "path": str(path), "profile": item["profile"], "role": "historical reference only"}
        if not path.is_file():
            rec["status"] = "unavailable"
            out.append(rec)
            continue
        text = path.read_text(errors="replace")
        m = re.search(r"\[RTRACE-BEGIN ([^\]]*)\]", text)
        fields = dict(t.split("=", 1) for t in (m.group(1).split() if m else []) if "=" in t)
        crc = 0
        pairs = 0
        h = hashlib.sha256()
        for line in text.splitlines():
            if line.startswith("F,"):
                p = line.split(",")
                if len(p) >= 6:
                    a, b = ec.dump_hex_to_wire(p[4]), ec.dump_hex_to_wire(p[5])
                    crc = zlib.crc32(b, zlib.crc32(a, crc))
                    h.update(a)
                    h.update(b)
                    pairs += 1
        rec.update(status="decoded", pairs=pairs, crc32=f"{crc & 0xFFFFFFFF:08x}", header_crc32=fields.get("crc32"),
                   paired_native_sha256=h.hexdigest(),
                   matches_recorded=(f"{crc & 0xFFFFFFFF:08x}" == item.get("crc32") and h.hexdigest() == item.get("sha256")))
        out.append(rec)
    return out


# --------------------------------------------------------------------------
# Host checks
# --------------------------------------------------------------------------

# Host-pytest receipt (Stage A, 10 Nov 2026). The pre-commit gate's single
# `pytest tests/` run records it; --host-receipt lets the replay reuse that run
# instead of executing the whole host suite a second time for the same content.
RECEIPT_SCHEMA = "k1-host-pytest-receipt/1"
RECEIPT_PATHS = ["SPECTRASYNQ_K1_FIRMWARE", "platformio.ini", "tools", "scripts", "tests", "libraries",
                 "pytest.ini", "conftest.py", "pyproject.toml", "setup.cfg"]


def receipt_content_sha256() -> str:
    """Content of every file the host suite reads (tracked or not), independent of HEAD."""
    h = hashlib.sha256()
    for rel in RECEIPT_PATHS:
        root = REPO / rel
        files = sorted(root.rglob("*")) if root.is_dir() else ([root] if root.is_file() else [])
        for p in files:
            if not p.is_file() or {"__pycache__", ".pio", ".pytest_cache"} & set(p.parts):
                continue
            h.update(str(p.relative_to(REPO)).encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def pytest_version() -> str:
    try:
        import pytest  # noqa: PLC0415
        return pytest.__version__
    except ImportError:
        return "missing"


def record_host_pytest(receipt: Path) -> int:
    """Run the host suite once (the commit gate's run) and write the receipt."""
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    before = receipt_content_sha256()
    argv = [sys.executable, "-m", "pytest", "tests/", "-q"]
    proc = subprocess.run(argv, cwd=REPO, capture_output=True, text=True)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    after = receipt_content_sha256()
    lines = [l for l in proc.stdout.strip().splitlines() if l.strip()]
    m = re.search(r"(\d+) passed", lines[-1]) if lines else None
    rec = {"schema": RECEIPT_SCHEMA, "selection": ["tests/"], "ignored": [], "argv": argv[1:],
           "python": sys.executable, "python_version": sys.version.split()[0], "pytest_version": pytest_version(),
           "content_sha256_before": before, "content_sha256_after": after,
           "exit_code": proc.returncode, "summary": lines[-1] if lines else "", "passed": int(m.group(1)) if m else 0,
           "output_sha256": sha256_bytes(proc.stdout.encode()), "started_utc": started,
           "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat()}
    receipt.parent.mkdir(parents=True, exist_ok=True)
    receipt.write_text(json.dumps(rec, indent=2) + "\n")
    return proc.returncode


def validate_host_receipt(receipt: Path, tests: list, ignore: list) -> tuple[dict | None, list]:
    """Reuse only a complete, passing receipt for exactly this content and selection."""
    problems = []
    try:
        rec = json.loads(receipt.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return None, [f"receipt unreadable: {exc}"]
    now = receipt_content_sha256()
    checks = [
        (rec.get("schema") == RECEIPT_SCHEMA, "schema"),
        (rec.get("exit_code") == 0, "pytest exit code not 0"),
        (rec.get("passed", 0) > 0, "no passing tests recorded (vacuous)"),
        (rec.get("content_sha256_before") == rec.get("content_sha256_after"), "inputs changed during the recorded run"),
        (rec.get("content_sha256_after") == now, "inputs changed since the recorded run"),
        (rec.get("selection") == list(tests) and rec.get("ignored") == list(ignore), "different test selection"),
        (rec.get("python") == sys.executable, "different interpreter"),
        (rec.get("pytest_version") == pytest_version(), "different pytest version"),
    ]
    problems = [why for ok, why in checks if not ok]
    return (rec if not problems else None), problems


def host_checks(sc: dict, out: Path, receipt: Path | None = None) -> dict:
    """Repository commit gate: the declared pytest selection and the shipping builds."""
    cfg = sc.get("host_checks", {})
    tests = cfg.get("pytest", [])
    # A clean export has no .git. Tests that read git history (pinned-commit receipts, tracked-file
    # checks) cannot run there; they are excluded by name, recorded, and run in the checkout.
    excluded = list(cfg.get("requires_git", [])) if identity_kind() == "export" else []
    ignore = [f"--ignore={p}" for p in excluded]
    log = out / "host-pytest.log"
    reuse, rejected = (validate_host_receipt(receipt, tests, ignore) if receipt else (None, []))
    if reuse is not None:
        log.write_text(f"REUSED validated host-pytest receipt {receipt} (not executed here)\n{reuse['summary']}\n")
        rc = 0
    else:
        with log.open("w") as fh:
            if receipt:
                fh.write(f"host-pytest receipt {receipt} REJECTED: {'; '.join(rejected)}; executing\n")
                fh.flush()
            rc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *ignore, *tests],
                                cwd=REPO, stdout=fh, stderr=subprocess.STDOUT).returncode
    tail = log.read_text().strip().splitlines()[-1:] or [""]
    builds = [build(env, out / f"build-{env}.log") for env in cfg.get("builds", [])]
    ok = rc == 0 and all(b["exit_code"] == 0 for b in builds)
    summary = tail[0] + "".join(f"; pio run -e {b['env']} exit={b['exit_code']}" for b in builds)
    if excluded:
        summary += f"; {len(excluded)} git-history test file(s) excluded in this export (run in the checkout)"
    if reuse is not None:
        summary = "REUSED receipt: " + summary
    return {"status": "PASS" if ok else "FAIL", "exit_code": rc, "tests": tests, "summary": summary,
            "log": str(log), "builds": builds, "excluded_without_git": excluded,
            "pytest_source": "reused_receipt" if reuse is not None else "executed",
            "receipt": ({"path": str(receipt), "sha256": sha256_file(receipt), "content_sha256":
                         reuse["content_sha256_after"], "summary": reuse["summary"]} if reuse is not None
                        else ({"path": str(receipt), "rejected": rejected} if receipt else None))}


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def select_profile(sc: dict, profile: str) -> dict:
    """Select FE microphone replay without changing the maintained RPL scenario."""
    if profile == "scenario":
        return sc
    if profile != "fe":
        raise ScenarioError(f"unknown replay profile {profile!r}")
    if (sc["profile"]["env"], sc["profile"]["product_env"]) != ("k1_main_rpl_emu", "k1_main_rpl_im69d"):
        raise ScenarioError("FE selection requires the maintained Main RPL base profile")
    sc = copy.deepcopy(sc)
    sc["name"] += "-fe-mic"
    sc["description"] = ("Founders' Edition microphone-path replay of k1_fe. "
        "Physical PCM1808 capture/resampling, jack switching, power hardware and LED transmission "
        "are outside this replay. Identified PCM runs through the FE microphone gain, "
        "analysis, publication, effects and 48-bit packing without changing those product stages.")
    sc["profile"]["env"] = "k1_fe_emu"
    sc["profile"]["product_env"] = "k1_fe"
    sc["profile"]["adapter_flags"].extend(["K1_EMU_FE_MIC_ONLY", "K1_EMU_ONSET_TRACE", "K1_EMU_SPECTRUM_TRACE"])
    sc["profile"]["forbidden_in_product"].extend(["K1_EMU_FE_MIC_ONLY", "K1_EMU_ONSET_TRACE", "K1_EMU_SPECTRUM_TRACE"])
    # k1_fe is the K1-FE-Gx board (c44172fa): its emit block sets FastLED's limit to
    # UINT32_MAX and limits with k1_fe_gx_led_scale, one RGB16 scale over both edges whose
    # model charges 1 mA idle per pixel. 300 mA is below the 2 x 160 px idle model, so the
    # Main RPL value darkens both edges completely (every frame zero on 5bb142bc).
    # 500 mA binds over the smoke PCM before and after hop 40 (the model's demand there is
    # 347-591 mA before and 497-1410 mA after, from the 5bb142bc FE smoke-a/ctl-a frames).
    sc["profile"]["limiter"] = ("K1-FE-Gx: FastLED's limit is neutralised in the Gx emit block; "
        "k1_fe_gx_led_scale applies one logical RGB16 scale over both edges before 48-bit packing "
        "(model: 1 mA idle per pixel + 20 mA per full-scale channel; replay budget = min(max_current_ma, "
        "1900 mA 3 A-source assumption)). The fixture records that scale and each edge's pre-limit "
        "native frame per captured frame (GX lines).")
    for cid, purpose in (("limit-base", "Binding Gx limiter: max_current_ma=500, above the 320 mA idle model."),
                         ("limit-a", "Binding Gx limiter (500 mA) plus A-only photons=0.25 at hop 40.")):
        first = sc["cases"][cid]["commands"][0]
        if first != {"hop": 0, "text": "max_current_ma=300"}:
            raise ScenarioError(f"FE selection expects {cid} to start with max_current_ma=300 at hop 0")
        first["text"] = "max_current_ma=500"
        sc["cases"][cid]["purpose"] = purpose
    for comp in sc["comparisons"]:
        if comp["id"] == "limit-coupling":
            comp["kind"] = "gx_limit_coupling"
            comp["label"] = "binding shared Gx RGB16 limiter (observes current behaviour)"
    sc["compositions"]["fe_reverse_base"] = {
        "commands": ["set_mode=32", "secondary_mode=32", "mirror_enabled=false",
                     "secondary_mirror_enabled=false", "secondary_enabled=true"],
        "note": "Asymmetric centre-out half-scenes expose reversed whole-pixel order."}
    sc["cases"]["fe-reverse-base"] = {**copy.deepcopy(sc["cases"]["smoke-a"]),
        "purpose": "Asymmetric source for independent 48-bit reversal comparison.", "composition": "fe_reverse_base"}
    new_cases = ["fe-reverse-base"]
    for edge, cmd in (("a", "reverse_order"), ("b", "secondary_reverse_order")):
        cid = f"fe-reverse-{edge}"
        sc["cases"][cid] = {**copy.deepcopy(sc["cases"]["fe-reverse-base"]),
            "purpose": f"Reverse only edge {edge.upper()} at hop 40 through the product parser.",
            "commands": [{"hop": 40, "text": f"{cmd}=true"}]}
        sc["comparisons"].append({"id": cid, "kind": "reverse", "a": "fe-reverse-base", "b": cid,
            "edge": edge.upper(), "from_hop": 40, "criterion": "SW05", "label": "48-bit reversal and edge isolation"})
        new_cases.append(cid)
    sc["compositions"]["fe_reverse_saved"] = copy.deepcopy(sc["compositions"]["studio_ab"])
    sc["compositions"]["fe_reverse_saved"]["commands"] += ["reverse_order=true", "secondary_reverse_order=true"]
    for suffix in ("save", "ref", "recover"):
        cid = f"fe-reverse-{suffix}"
        sc["cases"][cid] = copy.deepcopy(sc["cases"][f"comp-{suffix}"])
        sc["cases"][cid]["purpose"] = f"Both edges reversed: {suffix} through product show persistence."
        if suffix == "recover":
            sc["cases"][cid]["flash"]["from"] = "fe-reverse-save"
        else:
            sc["cases"][cid]["composition"] = "fe_reverse_saved"
        new_cases.append(cid)
    for kind, a in (("recovery_state", "fe-reverse-save"), ("equal", "fe-reverse-ref")):
        comp = {"id": f"fe-reverse-boot-{kind}", "kind": kind,
                "a": a, "b": "fe-reverse-recover", "criterion": "SW06",
                "label": "Reversed edges survive boot and emit current frames"}
        if kind == "recovery_state":
            comp["before_case"] = "fe-reverse-save"
        sc["comparisons"].append(comp)
    sc["suites"]["default"].extend(new_cases)
    return sc


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == "--record-host-pytest":
        return record_host_pytest(Path(sys.argv[2]))
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--host-receipt", default=None,
                        help="reuse the commit gate's host-pytest receipt if it matches this exact content")
    parser.add_argument("--suite", default="default")
    parser.add_argument("--profile", choices=("scenario", "fe"), default="scenario")
    args = parser.parse_args()
    scenario_path = Path(args.scenario)
    if not scenario_path.is_absolute():
        scenario_path = (Path.cwd() / scenario_path).resolve()
    try:
        sc = select_profile(load_scenario(scenario_path), args.profile)
    except (ScenarioError, provenance.ProvenanceError, KeyError, json.JSONDecodeError) as exc:
        raise SystemExit(f"scenario rejected before build/run: {exc}")
    if args.suite not in sc["suites"]:
        raise SystemExit(f"unknown suite {args.suite!r}; scenario declares {sorted(sc['suites'])}")
    out = Path(args.output)
    if not out.is_absolute():
        out = (Path.cwd() / out).resolve()
    if out.exists():
        raise SystemExit(f"output already exists, choose a fresh directory: {out}")
    out.mkdir(parents=True)
    assets = {}
    try:
        for cid in sc["suites"][args.suite]:
            load_asset(sc, sc["cases"][cid]["pcm"], assets, out)
    except (ValueError, FileNotFoundError) as exc:
        raise SystemExit(f"audio rejected before build/run: {exc}")
    invocation = uuid.uuid4().hex
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    lock_path = (scenario_path.parent / sc["tool_lock"]).resolve()
    lock = json.loads(lock_path.read_text())
    emu, tried = resolve_esp_emu(lock)
    nm = find_nm(chip_of(sc))
    identity = source_identity()
    if args.profile == "scenario":
        shutil.copy(scenario_path, out / "scenario.json")
    else:
        (out / "scenario.json").write_text(json.dumps(sc, indent=2) + "\n")
    print(f"invocation {invocation} source {identity['head'][:12]} dirty_inputs {identity['dirty_inputs_sha256'][:12]}")
    emu_build = build(sc["profile"]["env"], out / "build-emu.log", sc)
    if emu_build["exit_code"] != 0:
        print("emulator env build failed; see", emu_build["log"])
    build_dir = build_dir_for(sc, sc["profile"]["env"])
    product = normal_build_check(sc, out, nm)
    hosts = host_checks(sc, out, Path(args.host_receipt).resolve() if args.host_receipt else None)
    results: dict[str, dict] = {}
    for cid in sc["suites"][args.suite]:
        if emu_build["exit_code"] != 0:
            results[cid] = {"case": cid, "status": "FAIL", "reasons": ["emulator env build failed"]}
            continue
        print(f"case {cid} ...", flush=True)
        results[cid] = run_case(sc, cid, out, emu, build_dir, assets, results)
        r = results[cid]
        print(f"  {r['status']} {('; '.join(r.get('reasons', [])[:3]))}", flush=True)
    comparisons = [evaluate_comparison(c, results, sc["time"]["hop_samples"]) for c in sc.get("comparisons", [])]
    planted_base = results.get(sc.get("planted", {}).get("base_case", ""))
    planted = planted_cases(planted_base) if planted_base and planted_base.get("status") == "PASS" else []
    history = historical_references(sc)
    criteria = criteria_matrix(sc, results, comparisons, planted, product, hosts, emu_build)
    enabled = [c for c in criteria if c["status"] not in ("DEFERRED_EXTERNAL", "NOT_APPLICABLE")]
    software_complete = bool(enabled) and all(c["status"] == "PASS" for c in enabled)
    overall = "SOFTWARE COMPLETE" if software_complete else "SOFTWARE INCOMPLETE"
    result = {
        "schema": "k1-emu-result/3", "invocation_id": invocation, "started_utc": started,
        "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "overall": overall,
        "suite": args.suite, "hardware_accessed": False,
        "scenario": {"path": str(scenario_path), "sha256": sha256_file(out / "scenario.json"),
                     "source_sha256": sha256_file(scenario_path), "profile_selection": args.profile, "name": sc["name"]},
        "tool": {"lock": str(lock_path), "lock_sha256": sha256_file(lock_path), "executable": str(emu),
                 "executable_sha256": lock["executable_sha256"], "version": lock["version"], "rejected_candidates": tried},
        "source": identity, "emu_build": emu_build, "profile": sc["profile"],
        "effective_emu_env": effective_env(sc["profile"]["env"]),
        "normal_build": product, "host_checks": hosts,
        "cases": {k: {kk: vv for kk, vv in v.items() if not kk.startswith("_")} for k, v in results.items()},
        "comparisons": comparisons, "planted": planted, "criteria": criteria,
        "historical_references": history,
        "deferred": sc.get("fields_doc", {}).get("deferred", []),
    }
    (out / "result.json").write_text(json.dumps(result, indent=2, default=str) + "\n")
    write_report(sc, out, result, results)
    rc = result.get("report_checks", {"status": "FAIL", "detail": "report not built"})
    for c in criteria:
        if c["id"] == "SW10":
            c["status"] = rc["status"]
            c["evidence"] = f"report.html from this invocation; {rc.get('detail')}"
    enabled = [c for c in criteria if c["status"] not in ("DEFERRED_EXTERNAL", "NOT_APPLICABLE") and not c.get("optional")]
    software_complete = bool(enabled) and all(c["status"] == "PASS" for c in enabled)
    overall = "SOFTWARE COMPLETE" if software_complete else "SOFTWARE INCOMPLETE"
    result["overall"] = overall
    result["criteria"] = criteria
    (out / "result.json").write_text(json.dumps(result, indent=2, default=str) + "\n")
    write_report(sc, out, result, results, check=False)  # header carries the final criteria
    for c in criteria:
        print(f"{c['id']:5} {c['status']:18} {c['evidence'][:150]}")
    print(f"result {out / 'result.json'}")
    print(f"report {out / 'report.html'}")
    print(overall)
    return 0 if software_complete else 1


def write_report(sc: dict, out: Path, result: dict, results: dict, check: bool = True) -> None:
    cases = []
    for cid, r in results.items():
        cap = r.get("_capture")
        ep = (cap.epochs[0] if cap is not None and cap.epochs else {})
        req = r.get("requested", {})
        cases.append(rd.case_record(
            cid, cap, status=r["status"], reasons=r.get("reasons", []), run_id=r.get("run_id", ""),
            profile={"env": sc["profile"]["env"], "product_env": sc["profile"]["product_env"],
                     "trace": sc["profile"]["trace"]["boundary"]},
            initial_state={"flash": req.get("flash", {}).get("from", "blank"),
                           "recovery": req.get("flash", {}).get("recovery", False),
                           "startup": "normal (product startup animation and fade)",
                           "epoch": req.get("epoch"), "epoch_us": int(ep.get("epoch_us", 0)) if ep else None},
            window=req.get("capture", {}), epoch_us=int(ep["epoch_us"]) if ep else None,
            hop_samples=sc["time"]["hop_samples"], rate_hz=sc["time"]["rate_hz"],
            pcm=r.get("pcm", {})))
    comps = []
    for c in result["comparisons"]:
        if c.get("a") and c.get("b") and c["kind"] in ("equal", "isolation", "limit_coupling", "gx_limit_coupling",
                                                       "differs"):
            comps.append(rd.comparison_record(
                c["id"], "equal" if c["kind"] == "equal" else "labelled", c["a"], c["b"],
                compatible=c["status"] in ("PASS", "FAIL") and "not comparable" not in c.get("detail", ""),
                status=c["status"], detail=c.get("detail", ""), strict=c["kind"] == "equal",
                label=c.get("label") or c["kind"]))
    data = {"schema": "k1-emu-report-data/1",
            "invocation": {"id": result["invocation_id"], "overall": result["overall"], "scenario": sc["name"],
                           "source": {"head": result["source"]["head"],
                                      "dirty_inputs_sha256": result["source"]["dirty_inputs_sha256"]},
                           },
            "criteria": result["criteria"], "cases": cases, "comparisons": comps}
    (out / "report-data.json").write_text(json.dumps(data) + "\n")
    try:
        import report  # noqa: WPS433 - sibling module (WP7)
        report.write_report(data, out / "report.html")
        if check:
            result["report_checks"] = report_checks(report, data, out / "report.html", result["invocation_id"])
    except Exception as exc:  # report failure must be visible, never silent
        (out / "report.html").write_text(f"<!doctype html><title>report failed</title><pre>{exc!r}</pre>")
        result["report_error"] = repr(exc)
        result["report_checks"] = {"status": "FAIL", "detail": repr(exc)}


def report_checks(report, data: dict, html_path: Path, invocation: str) -> dict:
    """SW10 on this invocation's real data: identical pair, one planted native byte, incompatible pair."""
    import copy
    cases = {c["case"]: c for c in data["cases"]}
    out = {}
    a, b = cases.get("smoke-a"), cases.get("smoke-b")
    if not (a and b and a["frames"]):
        return {"status": "NOT_RUN", "detail": "smoke-a/smoke-b not in this suite"}
    same = report.compare_cases(a, b)
    out["identical_pair"] = same["aligned_ok"] and same["diff_pixels_total"] == 0
    planted = copy.deepcopy(a)
    fi, px = len(planted["frames"]) // 2, 79
    wire = bytearray.fromhex(planted["frames"][fi]["A"])
    wire[px * 6 + 1] ^= 0x01  # one LSB of G16 on edge A: invisible in an 8-bit projection
    planted["frames"][fi]["A"] = wire.hex()
    diff = report.compare_cases(a, planted)
    first = diff.get("first_difference") or {}
    out["planted_pixel"] = (diff["diff_pixels_total"] == 1 and first.get("edge") == "A"
                            and first.get("pixel") == px and first.get("hop") == planted["frames"][fi]["hop"])
    other = next((c for k, c in cases.items() if c["frames"] and {f["hop"] for f in c["frames"]} != {f["hop"] for f in a["frames"]}), None)
    out["incompatible_rejected"] = other is not None and not report.compare_cases(a, other)["aligned_ok"]
    html = html_path.read_text(errors="replace")
    out["self_contained"] = not re.search(r"(src|href)=[\"']https?://", html) and "@import url(http" not in html
    out["names_invocation"] = invocation in html
    ok = all(out.values())
    return {"status": "PASS" if ok else "FAIL", "checks": out, "planted_first_difference": first,
            "detail": f"{out}; html {html_path.stat().st_size} bytes"}


def criteria_matrix(sc, results, comparisons, planted, product, hosts, emu_build) -> list[dict]:
    comp = {c["id"]: c for c in comparisons}
    rows = []

    def from_comps(cid: str, ids: list[str], extra_ok: bool = True, note: str = "") -> None:
        got = [comp[i] for i in ids if i in comp]
        if not got:
            rows.append({"id": cid, "status": "NOT_RUN", "evidence": "no comparison in this suite"})
            return
        st = [g["status"] for g in got]
        if all(s == "PASS" for s in st) and extra_ok:
            status = "PASS"
        elif any(s == "FAIL" for s in st) or not extra_ok:
            status = "FAIL"
        elif all(s == "DEFERRED_EXTERNAL" for s in st):
            status = "DEFERRED_EXTERNAL"
        else:
            status = "NOT_RUN"
        rows.append({"id": cid, "status": status,
                     "evidence": (note + " " + " | ".join(f"{g['id']}: {g['status']} {g['detail']}" for g in got)).strip()})

    mapping = {c["id"]: c.get("criterion") for c in sc.get("comparisons", [])}
    by_crit: dict[str, list[str]] = {}
    for k, v in mapping.items():
        if v:
            by_crit.setdefault(v, []).append(k)
    accepted = [r for r in results.values() if r.get("status") == "PASS"]
    ran = [r for r in results.values() if r.get("status") not in ("DEFERRED_EXTERNAL",)]
    all_ok = bool(ran) and all(r.get("status") == "PASS" for r in ran)
    identity_ok = all_ok and all(r.get("executed", {}).get("app_region_matches_build") for r in accepted)
    rows.append({"id": "SW01", "status": "PASS" if identity_ok and emu_build["exit_code"] == 0 else "FAIL",
                 "evidence": f"{len(accepted)}/{len(ran)} runs accepted with firmware-observed run id, scenario CRC "
                             f"and counters; executed app region == built firmware.bin; image never patched"})
    from_comps("SW02", by_crit.get("SW02", []), all_ok)
    from_comps("SW03", by_crit.get("SW03", []), all_ok)
    planted_ok = bool(planted) and all(p["ok"] for p in planted)
    rows.append({"id": "SW04", "status": "PASS" if planted_ok and all_ok else "FAIL",
                 "evidence": f"{sum(p['ok'] for p in planted)}/{len(planted)} planted captures rejected for the stated "
                             f"reason through ec.accept; " + ", ".join(p["name"] for p in planted if not p["ok"])})
    from_comps("SW05", by_crit.get("SW05", []))
    from_comps("SW06", by_crit.get("SW06", []))
    rows.append({"id": "SW07", "status": product["status"],
                 "evidence": f"pio run -e {sc['profile']['product_env']} exit={product['build']['exit_code']}; "
                             f"forbidden flags={product['product_flags_forbidden_present']}; fixture symbols="
                             f"{len(product['product_fixture_symbols'])}; emu-only flags={product['emu_minus_product_flags']}; "
                             f"positive control symbols={product['positive_control_emu_symbols']}; upload blocked="
                             f"{product['emu_env_upload_blocked']}; host tests {hosts['status']} ({hosts['summary']})"})
    if hosts["status"] != "PASS":
        rows[-1]["status"] = "FAIL"
    for cid in ("SW08", "SW09"):
        from_comps(cid, by_crit.get(cid, []))
    rows.append({"id": "SW10", "status": "NOT_RUN", "evidence": "set after report.html is built"})
    exported = identity_kind() == "export"
    others = all(r["status"] == "PASS" for r in rows if r["id"] not in ("SW10",))
    rows.append({"id": "SW11", "status": ("PASS" if exported and others else "FAIL") if exported else "NOT_RUN",
                 "evidence": ("invocation ran from a clean export of the committed candidate (no .git, no prior outputs, "
                              "no emulator-workspace sources); tool via K1_ESP_EMU, hash-checked" if exported else
                              "this invocation ran in the maintained working checkout; SW11 is proven only by the clean-export run")})
    model_syms = model_symbols(sc)
    rows.append({"id": "SW12", "status": "NOT_APPLICABLE" if not model_syms else "NOT_RUN",
                 "evidence": ("no learned-model runtime in the product ELF (no tflite/tensorflow/interpreter/esp_nn/"
                              "MicroInterpreter symbols); model inference is not active on k1_main_rpl_im69d") if not model_syms
                             else f"model-like symbols present: {model_syms[:5]}"})
    client_runs = [r for r in results.values() if r.get("requested", {}).get("client_commands")
                   or r.get("client_resolution")]
    if by_crit.get("SW13") or client_runs:
        deferred = [r["case"] for r in client_runs if r.get("status") == "DEFERRED_EXTERNAL"]
        client_ok = bool(client_runs) and all(r.get("status") == "PASS" for r in client_runs)
        from_comps("SW13", by_crit.get("SW13", []), client_ok and not deferred,
                   note=(f"local client chain (existing client -> run-owned pty -> esp-emu USB-Serial/JTAG -> "
                         f"production parser), not physical USB; client cases "
                         f"{[(r['case'], r.get('status')) for r in client_runs]}"))
        if deferred and all(r.get("status") == "DEFERRED_EXTERNAL" for r in client_runs):
            rows[-1]["status"] = "DEFERRED_EXTERNAL"
    else:
        rows.append({"id": "SW13", "status": "NOT_RUN", "optional": True,
                     "evidence": "no client-transport case in this suite"})
    rows.append({"id": "EX01", "status": "DEFERRED_EXTERNAL",
                 "evidence": "physical parity, device/optical/AV/leave-state evidence: shelved by the Captain's R3 instruction; no hardware accessed"})
    rows.append({"id": "EX02", "status": "DEFERRED_EXTERNAL",
                 "evidence": "hosted CI/publication: no push authorised; no Linux-pinned esp-emu executable hash exists, so CI only builds k1_main_rpl_im69d and k1_main_rpl_emu"})
    return rows


def identity_kind() -> str:
    return "export" if not (REPO / ".git").exists() else "checkout"


def model_symbols(sc: dict) -> list[str]:
    elf = build_dir_for(sc, sc["profile"]["product_env"]) / "firmware.elf"
    syms = symbols(elf, find_nm(chip_of(sc)))
    return sorted(s for s in syms if re.search(r"tflite|tensorflow|MicroInterpreter|esp_nn|onnx", s, re.I))[:20]


if __name__ == "__main__":
    raise SystemExit(main())
