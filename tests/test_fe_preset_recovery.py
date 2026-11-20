"""Exercise preset-bank recovery and slot selection through production C++."""
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "SPECTRASYNQ_K1_FIRMWARE"
FIXTURES = Path(__file__).parent / "fixtures" / "fe_preset_recovery"
sys.path.insert(0, str(ROOT / "scripts" / "regression-harness" / "golden"))
import oracle_serial_replay as serial  # noqa: E402


@pytest.fixture(scope="module")
def preset_bank_driver(tmp_path_factory):
    executable = tmp_path_factory.mktemp("preset_build") / "preset_bank"
    command = [
        serial._detect_compiler(), "-std=c++17", "-O0", "-fno-fast-math",
        *[f"-D{name}" for name in serial.DEFINES if name != "K1_SERIAL_REPLAY_HOST"],
        "-include", str(FIXTURES / "FS.h"),
        "-I", str(FIXTURES), "-I", str(serial.STUBS),
        "-I", str(serial.FIXEDPOINTS), "-I", str(FW),
        *[arg for directory in serial.FW_SUBDIRS for arg in ("-I", str(FW / directory))],
        str(FIXTURES / "preset_bank_driver.cpp"),
        *[str(FW / source) for source in serial.COMMON_SOURCES],
        str(serial.HOST_GLOBALS),
        str(FW / "control" / "k1_effect_queue.cpp"),
        "-o", str(executable),
    ]
    build = subprocess.run(command, text=True, capture_output=True, timeout=120)
    assert build.returncode == 0, build.stderr
    return executable


@pytest.mark.parametrize("operation", [
    "open_write", "short_write", "open_readback", "corrupt_readback",
    "rename", "committed_open", "malformed", "replace",
])
def test_preset_bank_recovery(preset_bank_driver, tmp_path, operation):
    # PRESETS_V1 bytes recorded from the pre-repair writer. This fixture also
    # checks that a successful rewrite retains the established wire format.
    original = bytes.fromhex((FIXTURES / "legacy-bank.hex").read_text())
    if operation == "malformed":
        original = original[:10]
    before, after = tmp_path / "before.bin", tmp_path / "after.bin"
    before.write_bytes(original)

    def run(mode, bank):
        result = subprocess.run(
            [preset_bank_driver, mode, bank, after], capture_output=True, text=True, timeout=10
        )
        assert result.returncode == 0, result.stdout + result.stderr

    run(operation, before)
    if operation == "replace":
        replacement = after.read_bytes()
        assert len(replacement) == len(original)
        assert replacement[:8] == original[:8]  # V1 header
        # Slot 10's old effect ID (2) is now disabled. It normalises to
        # Bloom (3), while the rest of the slot's persisted data survives.
        slot_size = 37
        untouched_slot = original[-slot_size:]
        assert replacement[-slot_size:] == untouched_slot[:1] + bytes([3]) + untouched_slot[2:]
        assert not any(replacement[8 + i * slot_size] for i in range(1, 9))
        run("boot_new", after)
    else:
        assert after.read_bytes() == original
        if operation != "malformed":
            run("boot_old", after)


def test_slot_selector_through_serial_parser(tmp_path, monkeypatch):
    actions = ("save", "load", "arm")
    invalid = (
        "1junk", "10junk,secondary", "0", "11", "1,garbage", "1,secondaryjunk",
        "1,primary,secondary", "1,", "4294967297", "18446744073709551617",
        "999999999999999999999999", "abc", "-1", "", "1.0",
    )
    # Entries name the effects allowed through the normal serial dispatcher,
    # including their order. Invalid arguments may never reach get/save/arm.
    cases = [("secondary_control=false", False, [])]
    for action in actions:
        cases.extend((f"slot_{action}={value}", True, []) for value in invalid)

    for default_secondary in (False, True):
        if default_secondary:
            cases.append(("secondary_control=true", False, []))
        for action in actions:
            for index in range(10):
                for suffix, secondary in (("", default_secondary), (",primary", False), (",secondary", True)):
                    line = f"slot_{action}={index + 1}{suffix}"
                    if action == "save":
                        events = [f"save,{index},{int(secondary)}"]
                    else:
                        events = [f"get,{index},-1", f"arm,{index},{int(secondary)}"]
                        if action == "load":
                            events.append(f"commit,-1,{int(secondary)}")
                    cases.append((line, False, events))

    # Reuse the replay harness's real serial parser and observe only the API
    # calls crossing into the queue. The persistence test above owns that API.
    driver = serial.DRIVER
    anchor = '#include "serial_menu.h"'
    driver = driver.replace(anchor, anchor + """
static void slot_event(const char* op, int slot, int secondary) {
    g_sb_replay_out += std::string("[slot-event:") + op + "," +
                       std::to_string(slot) + "," + std::to_string(secondary) + "]";
}
""", 1)
    observers = {
        "void k1_queue_arm_preset(bool /*secondary*/, const K1ChannelPreset& /*preset*/) {}":
            "void k1_queue_arm_preset(bool secondary, const K1ChannelPreset& preset) { "
            'slot_event("arm", preset.lightshow_mode, secondary); }',
        "bool k1_queue_request_immediate_commit(bool /*secondary*/, uint32_t /*now_ms*/) { return false; }":
            'bool k1_queue_request_immediate_commit(bool secondary, uint32_t) { slot_event("commit", -1, secondary); return true; }',
        "bool k1_preset_slot_save(uint8_t /*slot*/, bool /*from_secondary*/) { return false; }":
            "bool k1_preset_slot_save(uint8_t slot, bool secondary) { "
            'slot_event("save", slot, secondary); return true; }',
        "bool k1_preset_slot_get(uint8_t /*slot*/, K1ChannelPreset* /*out*/) { return false; }":
            "bool k1_preset_slot_get(uint8_t slot, K1ChannelPreset* out) { "
            'slot_event("get", slot, -1); *out = {}; out->lightshow_mode = slot; return true; }',
    }
    for old, new in observers.items():
        assert driver.count(old) == 1, old
        driver = driver.replace(old, new)
    monkeypatch.setattr(serial, "DRIVER", driver)
    monkeypatch.setattr(serial, "CORPUS", [command for command, _, _ in cases])

    records = [json.loads(row) for row in serial._run(serial._compile(tmp_path)).splitlines()]
    actual = [
        (record["cmd"], record["bad_command"], re.findall(r"\[slot-event:([^\]]+)\]", record["emitted"]))
        for record in records
    ]
    assert actual == cases
