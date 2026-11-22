"""Compile the FE shift producer and its real frame mailbox on the host."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "SPECTRASYNQ_K1_FIRMWARE"


def test_fe_palette_phase_and_publication(tmp_path):
    # Keep Arduino's unrelated LED drivers out of the host translation unit.
    # The producer itself, including prepared-show handling, is compiled verbatim.
    source = (FW / "visual/led_utilities.h").read_text()
    start = source.index("inline void k1_fe_palette_phase_publish(")
    end = source.index("\n}", start) + 2
    (tmp_path / "fe_palette_producer.inc").write_text(source[start:end])
    binary = tmp_path / "fe_palette_phase"
    subprocess.run([
        "c++", "-std=c++17", "-DK1_FE_BOARD_V1", "-DK1_AUDIO_FRAME_HOST_TEST",
        "-I", str(tmp_path), "-I", str(FW / "audio"), "-I", str(FW / "visual"),
        str(ROOT / "tests/k1_fe_palette_phase_host.cpp"),
        str(FW / "audio/k1_audio_frame.cpp"),
        str(FW / "audio/k1_audio_frame_host_shim.c"), "-o", str(binary),
    ], check=True)
    subprocess.run([str(binary)], check=True)
