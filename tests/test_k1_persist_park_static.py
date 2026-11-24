"""Gate-7B: production persist/cache park without enabling the effect framework."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIO = ROOT / "platformio.ini"
GLOBALS = ROOT / "SPECTRASYNQ_K1_FIRMWARE" / "system" / "globals.h"
BRIDGE = ROOT / "SPECTRASYNQ_K1_FIRMWARE" / "persistence" / "bridge_fs.h"
INO = ROOT / "SPECTRASYNQ_K1_FIRMWARE" / "SPECTRASYNQ_K1_FIRMWARE.ino"
PERSIST_CPP = ROOT / "SPECTRASYNQ_K1_FIRMWARE" / "persistence" / "k1_persistence_request.cpp"
SYSTEM_H = ROOT / "SPECTRASYNQ_K1_FIRMWARE" / "system" / "system.h"


def _k1_hardware_section() -> str:
    text = PIO.read_text(encoding="utf-8")
    start = text.index("[env:k1_hardware]\n")
    end = text.find("\n[env:", start + 1)
    return text[start : end if end >= 0 else len(text)]


def _fn_body(src: str, signature: str) -> str:
    idx = src.index(signature)
    brace = src.index("{", idx)
    depth = 0
    for i, ch in enumerate(src[brace:], brace):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[brace : i + 1]
    raise AssertionError(f"unbalanced body for {signature}")


def test_k1_hardware_enables_persist_park_not_effect_framework():
    section = _k1_hardware_section()
    assert "-DK1_PERSIST_PARK_V1=1" in section
    assert "-DK1_EFFECT_FRAMEWORK_V1" not in section


def test_park_macro_covers_framework_or_persist_park():
    text = GLOBALS.read_text(encoding="utf-8")
    assert "defined(K1_EFFECT_FRAMEWORK_V1) || defined(K1_PERSIST_PARK_V1)" in text
    assert "#ifdef K1_LED_PARK_V1" in text
    assert "inline volatile bool render_thread_parked" in text
    lock = _fn_body(text, "inline void lock_leds()")
    assert "led_thread_halt = true" in lock
    # F1 (24 Nov 2026): lock_leds waits for a FRESH park acknowledgement after a full fence,
    # never for the render_thread_parked flag (a stale flag let a flash write start mid-frame).
    assert "std::atomic_thread_fence(std::memory_order_seq_cst)" in lock
    assert "k1_render_park_acks.load" in lock
    assert "while (render_thread_parked" not in lock
    assert lock.index("led_thread_halt = true") < lock.index("atomic_thread_fence") < lock.index("acks_at_halt")
    assert "led_task == nullptr" in lock


def test_led_task_parks_under_k1_led_park_v1():
    text = INO.read_text(encoding="utf-8")
    assert "#ifdef K1_LED_PARK_V1" in text
    assert "render_thread_parked = true" in text
    assert "vTaskDelay(1)" in text


def _failed_open_unlocks(body: str) -> bool:
    idx = body.find("if (!file)")
    if idx < 0:
        idx = body.find("if(!file)")
    if idx < 0:
        return False
    window = body[idx : idx + 600]
    return "unlock_leds();" in window


def test_save_config_unlocks_on_failed_open():
    body = _fn_body(BRIDGE.read_text(encoding="utf-8"), "bool save_config_checked()")
    assert _failed_open_unlocks(body)


def test_load_and_noise_cal_unlock_on_failed_open():
    text = BRIDGE.read_text(encoding="utf-8")
    assert _failed_open_unlocks(_fn_body(text, "void load_config()"))
    assert _failed_open_unlocks(_fn_body(text, "void save_ambient_noise_calibration()"))
    assert _failed_open_unlocks(_fn_body(text, "void load_ambient_noise_calibration()"))


def test_g7a_mailbox_is_not_the_flash_writer():
    persist = PERSIST_CPP.read_text(encoding="utf-8")
    for banned in ("LittleFS", "fopen", "SPIFFS", "nvs_set", "EEPROM"):
        assert banned not in persist
    system = SYSTEM_H.read_text(encoding="utf-8")
    settings = _fn_body(system, "void check_settings(uint32_t t_now)")
    assert "save_config();" in settings
    ino = INO.read_text(encoding="utf-8")
    assert "check_settings(t_now);" in ino
    assert "k1_persist_service_stub_once();" in ino
