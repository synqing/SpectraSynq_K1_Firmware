#!/usr/bin/env python3
"""Run tools/esp_emulator/run.py unchanged, with the A/B bench serial commands
added to its scheduling allowlist. run.py has uncommitted work from another
lane, so it is imported, not edited. Same CLI as run.py."""
import importlib.util
import sys
from pathlib import Path

RUN = Path("/Users/spectrasynq/SpectraSynq_K1_Firmware/tools/esp_emulator/run.py")
sys.path.insert(0, str(RUN.parent))
spec = importlib.util.spec_from_file_location("k1_emu_run", RUN)
mod = importlib.util.module_from_spec(spec)
sys.modules["k1_emu_run"] = mod
spec.loader.exec_module(mod)
mod.SUPPORTED_COMMANDS |= {"secondary_control", "hue_drive", "pal_map", "hue_speed", "bulb_opacity", "fps", "vp_status"}
sys.exit(mod.main())
