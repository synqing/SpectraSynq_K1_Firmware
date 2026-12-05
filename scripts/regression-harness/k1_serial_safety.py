#!/usr/bin/env python3
"""Machine-checkable safety classification for the K1 serial command surface.

WHY THIS EXISTS
---------------
2026-08-11: an agent sent ``:led_count`` to bench K1v2 (chip ``B489A500``)
intending a *read*.  ``led_count`` is a SETTER.  With no ``=value`` the legacy
metadata parser in ``serial_menu.cpp`` yields ``command_data == ""``, and
``serial_cmd_handlers.cpp`` does::

    CONFIG.LED_COUNT = constrain(atol(command_data), 1, 10000);  // atol("") -> 0 -> 1
    save_config();
    reboot();

The device replied ``CONFIG.LED_COUNT: 1`` and rebooted.  Nothing in the tooling
stopped it, because nothing in the tooling knew which command names are setters.
This module is that knowledge, generated from the firmware's own dispatch tables.

SOURCE OF TRUTH
---------------
Two X-macro tables, BOTH parsed (a guard that covers one table has a hole — the
incident command lives in the typed table, while ``dump`` / ``start_noise_cal`` /
``factory_reset`` live in the bare table):

  SPECTRASYNQ_K1_FIRMWARE/serial/serial_typed_cmd_table.def   (188 rows)
  SPECTRASYNQ_K1_FIRMWARE/serial/serial_cmd_table.def         (38 rows)

The blob each literal set was generated from is pinned in ``TYPED_DEF_BLOB_SHA``
/ ``BARE_DEF_BLOB_SHA`` below; verify with ``git hash-object <path>``.
``tests/test_k1_serial_safety.py`` re-parses both files and fails if the literals
below have drifted, so an edit to a ``.def`` without regenerating this module is
caught by the host gate.

The ``CMD_PERSISTS`` column itself is checked against the handler code by
``tests/test_serial_cmd_persist_flags_static.py``: a row carries it exactly when
the code that runs for that name writes persistent storage (2026-11-10 audit,
``docs/forensics/runtime-evidence/20261110-fe-show-fixes/serial-cmd-persist-audit.md``).

Rows inside ``#if`` blocks are included unconditionally.  That is deliberate and
conservative: a command that is compiled out simply does not exist on the device
(the firmware answers ``bad_command``), whereas omitting it here could let a
dangerous name be classified as absent-and-therefore-fine.

READ THIS BEFORE TRUSTING ``SAFE_READONLY_COMMANDS``
----------------------------------------------------
"Flag-clean" is NOT the same as "read-only".  Many rows carry no flags yet still
mutate volatile runtime state (``secondary_mode``, ``debug``, the ``vp_*`` /
``edge_*`` / ``smart_*`` / ``secondary_*`` / ``silence_*`` tuning families) or
drive the LEDs (``vp_out_test``, ``mp_flash``,
``vpml``).  ``SAFE_READONLY_COMMANDS`` means *"cannot persist to flash, cannot
reboot, cannot wipe calibration, does not assume silence"* — it does NOT promise
the device is unchanged.  ``FLAG_CLEAN_COMMANDS`` is the raw predicate the flags
alone support; ``SAFE_READONLY_COMMANDS`` additionally removes
``CMD_IRREVERSIBLE`` and ``CMD_NEEDS_SILENCE`` rows, because
``clear_noise_cal`` (wipes calibration) and ``start_noise_cal`` (Captain-gated
silence window, ``.claude/CLAUDE.md``) are flag-clean under the naive
disruptive/persists-only predicate and must never be reachable through a set
called "safe".

Genuinely read-only witnesses for device state: ``dump``, ``chip_id``,
``version``, ``build``, ``runtime_id``, ``image_id``, ``reset_reason``,
``fps``, ``led_fps``, ``get_mode``, ``get_num_modes``, ``slot_list``,
``vp_status``, ``smart_status``, ``edge_status``, ``event_status``,
``authored_status``.
``dump`` prints ``CONFIG.LED_COUNT`` (``serial_menu.cpp`` ``dump_info()``), which
is the correct way to read an LED count.
"""

from __future__ import annotations

__all__ = [
    "SAFE_READONLY_COMMANDS",
    "FLAG_CLEAN_COMMANDS",
    "DISRUPTIVE_COMMANDS",
    "PERSISTING_COMMANDS",
    "IRREVERSIBLE_COMMANDS",
    "SILENCE_GATED_COMMANDS",
    "ROW1_BARE_COMMANDS",
    "ALL_COMMANDS",
    "TYPED_DEF_BLOB_SHA",
    "BARE_DEF_BLOB_SHA",
    "assert_read_only",
    "assert_safe_to_send",
]

TYPED_DEF_PATH = "SPECTRASYNQ_K1_FIRMWARE/serial/serial_typed_cmd_table.def"
BARE_DEF_PATH = "SPECTRASYNQ_K1_FIRMWARE/serial/serial_cmd_table.def"
TYPED_DEF_BLOB_SHA = "c92ad24d1018bf0e8c0d5da12d9a0ead144b8562"  # 2026-12-04: + fe_ctrl (K1_FE_S31_WS2812_V1, G02 controls harness); 2026-12-05: + line_floor/line_hpf/line_abs_floor/line_cfg (K1_FE_BOARD_V1, AFE2-S7 line-in front end, RAM only); 2026-11-27: + bloom_colour (K1_BLOOM_HYBRID_V1, RAM only); 2026-11-26: + hoplog_arm/hoplog_status/hoplog_dump/bloom_ref (K1_BLOOM_REF_PROBE_V1) and bloom_fix (K1_BLOOM_HYBRID_V1), bench env k1_s31_zero_bench_bloomlab only
BARE_DEF_BLOB_SHA = "c0a494d45e0317aff62f44b63ddff7cdc604d721"  # 2026-11-10: vp_out_test row gated by ENABLE_VP_PROBE_CMD (classification unchanged)

# --------------------------------------------------------------------------
# Literals generated from the two .def files (see module docstring).
# --------------------------------------------------------------------------

#: Rows whose flags contain CMD_DISRUPTIVE — these reboot the device.
DISRUPTIVE_COMMANDS = frozenset({
    "audio_src",
    "bass_mode",
    "boot_animation",
    "bootloop_inject",
    "factory_reset",
    "led_color_order",
    "led_count",
    "led_type",
    "look_clear",
    "look_load",
    "note_offset",
    "reset",
    "restore_defaults",
    "sample_rate",
    "samples_per_chunk",
    "set_chroma_profile",
})

#: Rows whose flags contain CMD_PERSISTS — these write or delete persistent
#: storage (save_config / save_config_delayed / show-state / preset slots / look
#: files / LittleFS deletes / the FE PD controller NVM), directly or by a write
#: they schedule, and the effect survives a power cycle.
PERSISTING_COMMANDS = frozenset({
    "auto_color_shift",
    "base_coat",
    "bass_mode",
    "boot_animation",
    "bulb_opacity",
    "chroma",
    "fe_ctrl",  # 2026-12-04 G02 physical-controls harness (K1_FE_S31_WS2812_V1): an injected press can change and save the top edge's mode/palette/brightness
    "chromagram_range",
    "clear_noise_cal",
    "commit",
    "factory_reset",
    "incandescent_filter",
    "incandescent_mode",
    "led_color_order",
    "led_count",
    "led_interpolation",
    "led_type",
    "look",
    "look_clear",
    "look_load",
    "max_current_ma",
    "mirror_enabled",
    "mood",
    "note_offset",
    "palette_index",
    "palette_mode",
    "pd_nvm_write",
    "photons",
    "preset",
    "prism_count",
    "restore_defaults",
    "reverse_order",
    "sample_rate",
    "samples_per_chunk",
    "saturation",
    "save_show",
    "secondary_look",
    "sensitivity",
    "set_chroma_profile",
    "set_mode",
    "slot_load",
    "slot_save",
    "square_iter",
    "sweet_spot_max",
    "sweet_spot_min",
    "temporal_dithering",
    "tune_save",
})

#: Rows whose flags contain CMD_IRREVERSIBLE — destroy state that cannot be
#: recovered by re-sending a value.
IRREVERSIBLE_COMMANDS = frozenset({
    "clear_noise_cal",
    "factory_reset",
    "restore_defaults",
})

#: Rows whose flags contain CMD_NEEDS_SILENCE. Captain-verbal-gated, always —
#: see the calibration command policy in .claude/CLAUDE.md. Never agent-fired.
SILENCE_GATED_COMMANDS = frozenset({
    "start_noise_cal",
})

#: Every row in serial_cmd_table.def (the "Row 1" bare table). A name in this
#: set is a real bare command: sending ``:<name>`` with no value dispatches the
#: table row. A name NOT in this set falls through to the legacy metadata parser
#: and is handled as ``type=value`` with an EMPTY value — see VALUELESS_SETTER
#: below.
ROW1_BARE_COMMANDS = frozenset({
    "H",
    "SB?",
    "V",
    "authored_status",
    "bootloop_inject",
    "build",
    "chip_id",
    "clear_noise_cal",
    "commit",
    "dial_status",
    "dump",
    "edge_status",
    "event_status",
    "factory_reset",
    "fps",
    "get_buttons",
    "get_knobs",
    "get_mode",
    "get_num_modes",
    "h",
    "help",
    "identify",
    "image_id",
    "led_fps",
    "reset",
    "reset_reason",
    "restore_defaults",
    "runtime_id",
    "save_show",
    "slot_list",
    "smart_status",
    "start_noise_cal",
    "stop",
    "trace",
    "v",
    "version",
    "vp_out_test",
    "vp_status",
})

#: Rows carrying NEITHER CMD_DISRUPTIVE NOR CMD_PERSISTS. This is the raw
#: predicate the flags support — it still contains clear_noise_cal and
#: start_noise_cal. Prefer SAFE_READONLY_COMMANDS.
FLAG_CLEAN_COMMANDS = frozenset({
    "H",
    "SB?",
    "V",
    "ap_capture",
    "ap_frontend_debug",
    "ap_stream",
    "apcad_abort",
    "apcad_capture",
    "apcad_clear",
    "apcad_dump",
    "apcad_soak",
    "apcad_soak_status",
    "apcad_status",
    "apdbg",
    "authored_status",
    "beat_director",
    "ble_stream",
    "build",
    "chip_id",
    "chromatic",
    "commit_quantise",
    "debug",
    "diag",
    "dial_status",
    "dump",
    "dump_raw",
    "edge_bench",
    "edge_dual",
    "edge_enabled",
    "edge_mode",
    "edge_rotation",
    "edge_spread",
    "edge_status",
    "edge_stm",
    "edge_strength",
    "edge_uniform",
    "edge_xform",
    "event_status",
    "fe_status",
    "fps",
    "frame_dump",
    "gdft_agc_probe",
    "gdft_probe",
    "gdft_sweep",
    "get_buttons",
    "get_knobs",
    "get_mode",
    "get_mode_name",
    "get_num_modes",
    "h",
    "help",
    "hue_drive",
    "hue_speed",
    "identify",
    "image_id",
    "k1_afe",
    "k1_afe_floor",
    "k1_afe_gamma",
    "k1_afe_level",
    "k1_loud_guard",
    "k1_pin_evidence",
    "led_fps",
    "look_status",
    "mic_health",
    "mic_health_fault",
    "mp_flash",
    "mp_off",
    "mp_status",
    "mp_step",
    "nov_capture",
    "nov_clear",
    "nov_dump",
    "nov_status",
    "paint",
    "paint_rgb",
    "paint_status",
    "paint_stops",
    "paint_sv",
    "paint_target",
    "pal_map",
    "pcmpair_arm",
    "pcmpair_dump",
    "pcmpair_status",
    "pcmraw_arm",
    "pcmraw_dump",
    "pcmraw_status",
    "pd_status",
    "queue_mode",
    "reset_reason",
    "response_gain",
    "bloom_fix",    # 2026-11-26 Bloom Hybrid bench switch (K1_BLOOM_HYBRID_V1), RAM only
    "bloom_colour", # 2026-11-27 Bloom note-novelty bench switch (K1_BLOOM_HYBRID_V1), RAM only
    "line_floor",   # 2026-12-04 FE line-in peak-envelope floor (K1_FE_BOARD_V1), RAM only
    "line_hpf",     # 2026-12-04 FE line-in peak measured above the lowest GDFT bin (K1_FE_BOARD_V1), RAM only
    "line_abs_floor",  # 2026-12-04 FE line-in floor kept at the line noise bound (K1_FE_BOARD_V1), RAM only
    "line_cfg",     # 2026-12-05 FE line-in front end switches and line meter floors (AFE2-S7, K1_FE_BOARD_V1), RAM only
    "bloom_ref",    # 2026-11-26 Bloom reference probe (K1_BLOOM_REF_PROBE_V1), RAM only
    "hoplog_arm",
    "hoplog_dump",
    "hoplog_status",
    "mic_arm",      # 2026-11-24 bench microphone recorder (K1_MIC_CAPTURE_V1)
    "mic_dump",
    "mic_status",
    "rtrace_arm",
    "rtrace_dump",
    "rtrace_status",
    "runtime_id",
    "scap_arm",
    "scap_dump",
    "scap_status",
    "scheduling_trace",
    "secondary_auto_color_shift",
    "secondary_base_coat",
    "secondary_chroma",
    "secondary_control",
    "secondary_enabled",
    "secondary_incandescent_mode",
    "secondary_mirror_enabled",
    "secondary_mode",
    "secondary_mood",
    "secondary_palette_index",
    "secondary_palette_mode",
    "secondary_photons",
    "secondary_prism_count",
    "secondary_reverse_order",
    "secondary_saturation",
    "secondary_square_iter",
    "secondary_status",
    "show_skip",
    "show_state",
    "silence_dwell",
    "silence_enter",
    "silence_exit",
    "silence_rms_enter",
    "silence_rms_exit",
    "slot_arm",
    "slot_list",
    "smart_assist",
    "smart_confidence_floor",
    "smart_hooks",
    "smart_scene",
    "smart_status",
    "smart_switching",
    "start_benchmark",
    "start_noise_cal",
    "stop",
    "stream",
    "stream_agc",
    "stream_chromagram",
    "stream_spectrogram",
    "tempo_stream",
    "trace",
    "transition_dip_ms",
    "transition_style",
    "transition_xfade_ms",
    "tune_gain",
    "tune_gamma",
    "tune_reset",
    "tune_status",
    "twitch",
    "v",
    "version",
    "vivid",
    "vivid_black",
    "vivid_chroma",
    "vivid_level",
    "vp_agc_soft",
    "vp_all",
    "vp_bloom_alpha",
    "vp_bloom_decay",
    "vp_bloom_force_sat",
    "vp_bloom_shift",
    "vp_chroma_gate",
    "vp_fix1",
    "vp_fix2",
    "vp_fix3",
    "vp_fix4",
    "vp_fix5",
    "vp_hsv_source_sat",
    "vp_out_test",
    "vp_perf",
    "vp_prism_off",
    "vp_probe",
    "vp_profile",
    "vp_secondary_clean",
    "vp_status",
    "vp_stream",
    "vp_wave_active_fade",
    "vp_wave_blend_gain",
    "vp_wave_fallback",
    "vp_wave_idle_fade",
    "vp_wave_peak_floor",
    "vp_wave_raw_margin",
    "vp_wave_shift",
    "vp_wave_vu_floor",
    "vpab",
    "vpml",
})

#: Every command name known to either table.
ALL_COMMANDS = FLAG_CLEAN_COMMANDS | DISRUPTIVE_COMMANDS | PERSISTING_COMMANDS

#: The set an operator may send without risking flash, a reboot, a calibration
#: wipe, or a silence-gate violation. See the docstring caveat: this is not a
#: promise that device runtime state is unchanged.
SAFE_READONLY_COMMANDS = (
    FLAG_CLEAN_COMMANDS - IRREVERSIBLE_COMMANDS - SILENCE_GATED_COMMANDS
)

#: Flag names, in the order assert_read_only reports them.
_FLAG_SETS = (
    ("CMD_DISRUPTIVE", DISRUPTIVE_COMMANDS),
    ("CMD_PERSISTS", PERSISTING_COMMANDS),
    ("CMD_IRREVERSIBLE", IRREVERSIBLE_COMMANDS),
    ("CMD_NEEDS_SILENCE", SILENCE_GATED_COMMANDS),
)


def assert_read_only(name: str) -> None:
    """Raise RuntimeError unless ``name`` is in SAFE_READONLY_COMMANDS.

    The message names the offending flag(s) so the caller learns *why*, not just
    that it was refused. Unknown names are refused too — an unrecognised token
    reaches the legacy metadata parser, which is where the led_count incident
    happened.
    """
    if name in SAFE_READONLY_COMMANDS:
        return
    offenders = [flag for flag, members in _FLAG_SETS if name in members]
    if offenders:
        raise RuntimeError(
            f"{name!r} is NOT read-only: carries {' | '.join(offenders)} "
            f"(source: {TYPED_DEF_PATH} / {BARE_DEF_PATH}). "
            "Read device state with ':dump' instead."
        )
    raise RuntimeError(
        f"{name!r} is not a known K1 serial command. Unknown tokens fall through "
        "to the legacy 'type=value' parser and may be dispatched as a setter with "
        "an empty value. Refusing to send."
    )


def assert_safe_to_send(line: str) -> None:
    """Raise RuntimeError unless the raw serial line is safe to transmit.

    Encodes the two mechanics that made the 2026-08-11 incident possible:

    1. **The valueless-setter trap.** ``:led_count`` (no ``=``) is not a read.
       Any name absent from ``ROW1_BARE_COMMANDS`` falls through to the metadata
       parser in ``serial_menu.cpp``, arrives at its handler with
       ``command_data == ""``, and setters then apply ``atol("") == 0``.
       For ``led_count`` that is ``constrain(0, 1, 10000) == 1``, saved and
       rebooted.
    2. **Bare bytes are hotkeys.** A line with no ``':'`` prefix is sprayed at
       the single-byte hotkey surface, one keystroke per character.

    Accepts the leading ``':'`` with or without a trailing newline.
    """
    raw = line.strip()
    if not raw:
        raise RuntimeError("refusing to send an empty line")
    if not raw.startswith(":"):
        raise RuntimeError(
            f"{raw!r} has no ':' prefix — bare bytes are dispatched as single-byte "
            "hotkeys, one per character. Prefix with ':'."
        )
    body = raw[1:]
    name, sep, _value = body.partition("=")
    name = name.strip()
    if sep:
        assert_read_only(name)  # a value means an explicit write; caller opted in
        return
    if name in ROW1_BARE_COMMANDS:
        assert_read_only(name)
        return
    raise RuntimeError(
        f"{name!r} is not a bare (Row 1) command, so ':{name}' with no '=value' "
        "falls through to the legacy metadata parser and is dispatched as a "
        "SETTER with an empty value (atol(\"\") == 0). This is exactly the "
        "led_count incident. Send ':dump' to read state."
    )


def _main() -> None:
    for label, members in (
        ("SAFE_READONLY_COMMANDS", SAFE_READONLY_COMMANDS),
        ("DISRUPTIVE_COMMANDS", DISRUPTIVE_COMMANDS),
        ("PERSISTING_COMMANDS", PERSISTING_COMMANDS),
        ("IRREVERSIBLE_COMMANDS", IRREVERSIBLE_COMMANDS),
        ("SILENCE_GATED_COMMANDS", SILENCE_GATED_COMMANDS),
    ):
        print(f"{label} ({len(members)}):")
        for name in sorted(members):
            print(f"  {name}")
        print()
    print(f"ALL_COMMANDS: {len(ALL_COMMANDS)}")
    print(f"typed .def blob: {TYPED_DEF_BLOB_SHA}")
    print(f"bare  .def blob: {BARE_DEF_BLOB_SHA}")


if __name__ == "__main__":
    _main()
