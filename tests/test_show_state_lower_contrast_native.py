"""Lower-edge contrast in the show file (decision 2, 2026-11-24), on the REAL code.

The writer process runs the real k1_show_state_save() with the lower edge's own
contrast (SECONDARY_SQUARE_ITER) set; boot processes run the real load_config()
then k1_show_state_load() in init_fs() order. Variant files are made from the real
writer's bytes (strip, corrupt or re-value the extension block), never by changing
firmware. The emulator's independent version-1 reader (tools/esp_emulator/run.py)
must still accept a file that carries the block, which is what older firmware sees.
"""

from __future__ import annotations

import binascii
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "regression-harness" / "golden"))
sys.path.insert(0, str(ROOT / "tools" / "esp_emulator"))

import oracle_serial_replay as osr  # noqa: E402  (compile recipe: stubs, defines, -I set)

FW = ROOT / "SPECTRASYNQ_K1_FIRMWARE"
SHOW = "SHOW_STATE_V1.BIN"
TAG = 0x31495153  # 'SQI1'

DRIVER = r"""
#include <LittleFS.h>
#include "globals.h"
#include "serial_replay_host_stubs.h"
#include "bridge_fs.h"
#include "k1_show_state.h"
#include "k1_tempo.h"
#include <dirent.h>
#include <stdio.h>
#include <math.h>

K1TempoEvent k1_tempo_read() { K1TempoEvent e = {}; return e; }
bool k1_persist_request_push(const K1PersistRequest&) { return true; }
void reboot() { printf("REBOOT\n"); }

static void dump_fs(const char* dir) {
  for (int i = 0; i < K1_HOST_FS_FILES; i++) {
    if (!k1_host_fs_table[i].used) continue;
    char p[512];
    snprintf(p, sizeof(p), "%s/%s", dir, k1_host_fs_table[i].path + 1);
    FILE* f = fopen(p, "wb");
    fwrite(k1_host_fs_table[i].data, 1, k1_host_fs_table[i].len, f);
    fclose(f);
  }
}
static void load_fs(const char* dir) {
  DIR* d = opendir(dir);
  struct dirent* de;
  while ((de = readdir(d)) != nullptr) {
    if (de->d_name[0] == '.') continue;
    char p[512];
    snprintf(p, sizeof(p), "%s/%s", dir, de->d_name);
    FILE* f = fopen(p, "rb");
    static uint8_t buf[K1_HOST_FS_BYTES];
    const size_t n = fread(buf, 1, sizeof(buf), f);
    fclose(f);
    char path[K1_HOST_FS_PATH];
    snprintf(path, sizeof(path), "/%s", de->d_name);
    k1_host_fs_put(path, buf, n);
  }
  closedir(d);
}

int main(int argc, char** argv) {
  if (argc < 3) return 2;
  update_config_filename(FIRMWARE_VERSION);
  if (strcmp(argv[1], "write") == 0) {
    memcpy(&CONFIG, &CONFIG_DEFAULTS, sizeof(CONFIG));
    CONFIG.SQUARE_ITER = 2.0f;            // upper edge
    SECONDARY_SQUARE_ITER = 3.0f;         // lower edge's own
    if (!k1_show_state_save()) { printf("FAIL show_save\n"); return 3; }
    dump_fs(argv[2]);
    printf("WROTE\n");
    return 0;
  }
  load_fs(argv[2]);
  load_config();
  SECONDARY_SQUARE_ITER = 7.0f;           // stale RAM value: boot must replace it
  printf("show_loaded=%d\n", k1_show_state_load() ? 1 : 0);
  printf("upper=%.6g\n", (double)CONFIG.SQUARE_ITER);
  printf("lower=%.6g\n", (double)SECONDARY_SQUARE_ITER);
  return 0;
}
"""


def _compile(tmp: Path) -> Path:
    cc = osr._detect_compiler()
    drv = tmp / "sqi_drv.cpp"
    drv.write_text(DRIVER, encoding="utf-8")
    exe = tmp / "sqi_drv"
    srcs = [FW / s for s in osr.COMMON_SOURCES] + [osr.HOST_GLOBALS] + [
        FW / "control" / "k1_show_state.cpp",
        FW / "control" / "k1_effect_queue.cpp",
        FW / "director" / "k1_edgemixer.cpp",
    ]
    cmd = [cc, "-std=c++17", "-O0", "-fno-fast-math", "-w",
           *[f"-D{d}" for d in osr.DEFINES if d != "K1_SERIAL_REPLAY_HOST"],
           "-I", str(osr.STUBS), "-I", str(ROOT / "scripts" / "regression-harness" / "golden"),
           "-I", str(osr.FIXEDPOINTS), "-I", str(FW),
           *[a for d in osr.FW_SUBDIRS for a in ("-I", str(FW / d))],
           str(drv), *map(str, srcs), "-o", str(exe)]
    r = subprocess.run(cmd, text=True, capture_output=True)
    assert r.returncode == 0, r.stderr[-6000:]
    return exe


def _run(exe: Path, *args: str) -> dict:
    r = subprocess.run([str(exe), *args], text=True, capture_output=True, timeout=120)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    return dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line) | {"_stdout": r.stdout}


@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    return _compile(tmp_path_factory.mktemp("sqi_build"))


@pytest.fixture(scope="module")
def written(exe, tmp_path_factory):
    d = tmp_path_factory.mktemp("sqi_files")
    assert "WROTE" in _run(exe, "write", str(d))["_stdout"]
    return d


def _variant(written: Path, tmp: Path, name: str, mutate) -> Path:
    d = tmp / name
    shutil.copytree(written, d)
    p = d / SHOW
    p.write_bytes(mutate(p.read_bytes()))
    return d


def test_writer_appends_the_block_after_the_v1_crc(written):
    data = (written / SHOW).read_bytes()
    v1_len = len(data) - 12
    tag, value, crc = struct.unpack("<IfI", data[v1_len:])
    assert tag == TAG and value == 3.0
    assert crc == binascii.crc32(data[v1_len:v1_len + 8]) & 0xFFFFFFFF
    # The version-1 part is byte-for-byte a version-1 file: its own CRC covers the payload.
    assert struct.unpack("<I", data[v1_len - 4:v1_len])[0] == binascii.crc32(data[8:v1_len - 4]) & 0xFFFFFFFF


def test_older_reader_still_accepts_the_file(written):
    import run  # tools/esp_emulator/run.py: independent version-1 reader
    d = run._decode_show_state((written / SHOW).read_bytes().hex())
    assert d["magic"] == 0x53534253 and d["version"] == 1 and d["crc_ok"]


def test_saved_lower_contrast_is_restored(exe, written):
    b = _run(exe, "boot", str(written))
    assert b["show_loaded"] == "1" and float(b["upper"]) == 2.0 and float(b["lower"]) == 3.0


def test_file_without_the_block_gives_the_upper_contrast(exe, written, tmp_path):
    d = _variant(written, tmp_path, "v1", lambda b: b[:-12])
    b = _run(exe, "boot", str(d))
    assert b["show_loaded"] == "1" and float(b["lower"]) == 2.0


def test_block_with_bad_crc_is_ignored(exe, written, tmp_path):
    d = _variant(written, tmp_path, "badcrc", lambda b: b[:-1] + bytes([b[-1] ^ 0xFF]))
    b = _run(exe, "boot", str(d))
    assert b["show_loaded"] == "1" and float(b["lower"]) == 2.0


def test_non_finite_saved_value_is_ignored(exe, written, tmp_path):
    def nan_block(b: bytes) -> bytes:
        body = struct.pack("<If", TAG, float("nan"))
        return b[:-12] + body + struct.pack("<I", binascii.crc32(body) & 0xFFFFFFFF)
    d = _variant(written, tmp_path, "nan", nan_block)
    b = _run(exe, "boot", str(d))
    assert b["show_loaded"] == "1" and float(b["lower"]) == 2.0


def test_no_show_file_gives_the_upper_contrast(exe, written, tmp_path):
    d = tmp_path / "noshow"
    shutil.copytree(written, d)
    (d / SHOW).unlink()
    b = _run(exe, "boot", str(d))
    assert b["show_loaded"] == "0" and float(b["lower"]) == 2.0
