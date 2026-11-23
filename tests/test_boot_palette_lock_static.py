"""Boot palette: the compiled default is K1_Naberius_Gold_gp; the saved state wins.

Captain, 24 Nov 2026: "Boot palette lock need not continue to exist. Boot config is
whatever the saved light show mode(s) configuration is." The 2026-08-05 lock that
forced palette 40 over the saved CONFIG on every boot is gone (the last test pins
that). A unit with nothing saved still starts on palette 40, so the index checks
below still matter. The risk they remove is a
SILENT one: K1_BOOT_PALETTE_INDEX is a bare number, and the palette it names is
decided purely by position in two arrays in visual/Palettes.h. Insert or reorder a
SILENT one: K1_BOOT_PALETTE_INDEX is a bare number, and the palette it names is
decided purely by position in two arrays in visual/Palettes.h. Insert or reorder a
palette and index 40 quietly becomes a different colour -- the firmware still
builds, still boots, still lights up, and nothing anywhere reports that the boot
colour changed. These tests turn that into a build failure.
"""

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "SPECTRASYNQ_K1_FIRMWARE"
PALETTES_H = FW / "visual" / "Palettes.h"
CONFIG_TYPES_H = FW / "system" / "config_types.h"
GLOBALS_CONFIG_CPP = FW / "system" / "globals_config.cpp"
GLOBALS_H = FW / "system" / "globals.h"
BRIDGE_FS_H = FW / "persistence" / "bridge_fs.h"

EXPECTED_PALETTE = "K1_Naberius_Gold_gp"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def parse_array(source: str, pattern: str) -> list[str]:
    match = re.search(pattern, source, re.S)
    assert match, f"could not locate array with pattern {pattern!r}"
    return [entry.strip().strip('"') for entry in match.group(1).split(",") if entry.strip()]


def gradient_palettes() -> list[str]:
    return parse_array(read(PALETTES_H), r"gGradientPalettes\[\]\s*=\s*\{(.*?)\};")


def palette_names() -> list[str]:
    return parse_array(read(PALETTES_H), r"paletteNames\[\]\s*PROGMEM\s*=\s*\{(.*?)\};")


def boot_palette_index() -> int:
    match = re.search(r"#define\s+K1_BOOT_PALETTE_INDEX\s+(\d+)", read(CONFIG_TYPES_H))
    assert match, "K1_BOOT_PALETTE_INDEX is not defined in config_types.h"
    return int(match.group(1))


def test_boot_index_names_naberius_gold_in_the_data_array():
    palettes = gradient_palettes()
    index = boot_palette_index()

    assert index < len(palettes), (
        f"K1_BOOT_PALETTE_INDEX={index} is out of range for "
        f"gGradientPalettes[] ({len(palettes)} entries)"
    )
    assert palettes[index] == EXPECTED_PALETTE, (
        f"K1_BOOT_PALETTE_INDEX={index} now selects {palettes[index]!r}, not "
        f"{EXPECTED_PALETTE!r}. The palette array was reordered -- update "
        f"K1_BOOT_PALETTE_INDEX to {palettes.index(EXPECTED_PALETTE)} "
        if EXPECTED_PALETTE in palettes
        else f"K1_BOOT_PALETTE_INDEX={index} does not select {EXPECTED_PALETTE!r} "
        "and that palette no longer exists at all."
    )


def test_name_table_and_data_array_stay_in_lockstep():
    """The index is only meaningful because both arrays share one ordering."""
    palettes = gradient_palettes()
    names = palette_names()

    assert len(palettes) == len(names), (
        f"gGradientPalettes[] has {len(palettes)} entries but paletteNames[] has "
        f"{len(names)}; the index-to-name mapping is no longer trustworthy"
    )
    assert palettes == names, (
        "gGradientPalettes[] and paletteNames[] disagree at: "
        + ", ".join(
            f"index {i}: data={d!r} name={n!r}"
            for i, (d, n) in enumerate(zip(palettes, names))
            if d != n
        )
    )


def test_compiled_defaults_select_the_boot_palette_on_both_channels():
    config_defaults = read(GLOBALS_CONFIG_CPP)
    assert re.search(
        r"K1_BOOT_PALETTE_INDEX,\s*//\s*PALETTE_INDEX", config_defaults
    ), "CONFIG_DEFAULTS.PALETTE_INDEX must be K1_BOOT_PALETTE_INDEX"
    assert re.search(
        r"true,\s*//\s*PALETTE_MODE_ENABLED", config_defaults
    ), "CONFIG_DEFAULTS.PALETTE_MODE_ENABLED must default to true"

    globals_h = read(GLOBALS_H)
    assert re.search(
        r"SECONDARY_PALETTE_INDEX\s*=\s*K1_BOOT_PALETTE_INDEX", globals_h
    ), "SECONDARY_PALETTE_INDEX must default to K1_BOOT_PALETTE_INDEX"
    assert re.search(
        r"SECONDARY_PALETTE_MODE_ENABLED\s*=\s*true", globals_h
    ), "SECONDARY_PALETTE_MODE_ENABLED must default to true"


def test_saved_palette_is_not_overridden_at_boot():
    """No boot palette lock: boot config is the saved configuration.

    **Source:** Captain, 2026-11-24 (+08), VP fix session -- "Boot palette lock
    need not continue to exist. Boot config is whatever the saved light show
    mode(s) configuration is"

    Nothing in load_config() may write the palette fields after the persisted blob
    is adopted; the saved show file (k1_show_state_load) then sets both edges when
    it exists.
    """
    source = read(BRIDGE_FS_H)
    assert "k1_apply_boot_palette_lock" not in source, (
        "the boot palette lock is back; it was removed on 2026-11-24"
    )
    load_config = re.search(r"void load_config\(\)\s*\{(.*?)\n\}", source, re.S)
    assert load_config, "could not isolate load_config()"
    body = load_config.group(1)
    for field in ("PALETTE_INDEX =", "PALETTE_MODE_ENABLED ="):
        assert field not in body, f"load_config() writes {field.strip(' =')} after loading"
