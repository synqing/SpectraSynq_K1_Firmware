"""Paired preset storage (Tab5 performance RECALL/SAVE, from the Tab5 project's c8): compile the real slot
serializer/reader/save code from control/k1_effect_queue.{h,cpp} with deterministic filesystem faults.
Run by run_enc8_host_tests.py."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess

here = Path(__file__).resolve().parents[3]  # repo root
fe = here / "SPECTRASYNQ_K1_FIRMWARE"
header = (fe/"control/k1_effect_queue.h").read_text()
source = (fe/"control/k1_effect_queue.cpp").read_text()
fs = (here/"scripts/regression-harness/stubs/FS.h").read_text()
# Inject environmental failures into the in-memory filesystem double only.
fs = fs.replace("class File {", "inline int fail_operation=0;\nclass File {")
fs = fs.replace("if (!e_ || !writing_ ||", "if (fail_operation==1 && n>0) --n;\n    if (!e_ || !writing_ ||")
fs = fs.replace("if (k) memcpy(buf, e_->data + pos_, k);", "if (k) memcpy(buf, e_->data + pos_, k);\n    if (fail_operation==2 && k && strstr(e_->path,\".tmp\")) buf[0]^=1;")
fs = fs.replace("K1HostFsEntry *e = k1_host_fs_find(from);", "if (fail_operation==3) return false;\n    K1HostFsEntry *e = k1_host_fs_find(from);")
fs = fs.replace("const bool w = mode", "if (fail_operation==4 && strstr(path,\".tmp\")) return File();\n    const bool w = mode")
def between(text, first, last):
    return text[text.index(first):text.index(last,text.index(first))]

preamble = """
#include <cassert>
#include <cstdio>
#include <cstring>
#include <vector>
#include "FS.h"
#include "k1_persisted_repair.h"
"""
structs = between(header, '#define K1_PRESET_SLOTS_FILE', '// --- Crossfade')
structs += between(header, "struct __attribute__((packed)) K1PairExtras", "bool k1_preset_pair_save(")
board = """
struct K1FlashWriteGuard {K1FlashWriteGuard(){} ~K1FlashWriteGuard(){}};
struct Defaults {float PHOTONS, CHROMA, MOOD, SATURATION, PRISM_COUNT, INCANDESCENT_FILTER, BASE_COAT_INTENSITY;} CONFIG_DEFAULTS{};
constexpr uint8_t gGradientPaletteCount=44;
uint8_t light_mode_sanitize_persisted(uint8_t value){return value;}
void queue_lock() {} void queue_unlock() {}
struct {bool pending;} g_mailbox{};
struct {bool valid;} g_effective[2]{};
K1ChannelPreset live[2]{};
K1ChannelPreset k1_queue_capture_live(bool secondary){return live[secondary];}
"""
store = between(source, "struct PresetSlot {", "}  // namespace")
api = between(source, "bool k1_preset_slot_save(", "// Core-1 API")
test = """
void reboot() { std::memset(g_slots,0,sizeof(g_slots)); g_slots_loaded=false;g_pairs={}; }
int mode(unsigned i) {K1ChannelPreset p{};assert(k1_preset_slot_get(i,&p));return p.lightshow_mode;}
std::vector<uint8_t> bytes() {auto* e=k1_host_fs_find(K1_PRESET_SLOTS_FILE);assert(e);return {e->data,e->data+e->len};}
K1PairExtras original{0.3f,72.5f,2,3,4,255,6,1,1,4,45,2,1,2};
K1PairExtras replacement{0.75f,110,4,5,1,3,10,1,1,0,60,1,0,0};
void same_extras(unsigned i, const K1PairExtras& exp) {
    K1PairExtras actual{};assert(k1_preset_pair_extras(i,&actual) && memcmp(&exp,&actual,sizeof(actual))==0);
}
int main(){
    assert(k1_preset_pair_mask()==0);
    live[0].lightshow_mode=1;live[1].lightshow_mode=2;
    assert(k1_preset_pair_save(2,false,original) && k1_preset_pair_mask()==4);
    assert(mode(4)==1 && mode(5)==2);
    live[0].lightshow_mode=7;live[1].lightshow_mode=9;
    const auto old=bytes();
    g_mailbox.pending=true;assert(!k1_preset_pair_save(2,false,replacement));g_mailbox.pending=false;
    g_effective[1].valid=true;assert(!k1_preset_pair_save(2,false,replacement));g_effective[1].valid=false;
    assert(bytes()==old);
    for(int fault=1;fault<=4;++fault) {
        fail_operation=fault;
        assert(!k1_preset_pair_save(2,false,replacement));
        fail_operation=0;
        assert(bytes()==old && mode(4)==1 && mode(5)==2);same_extras(2,original);
        reboot();
        assert(k1_preset_pair_mask()==4 && mode(4)==1 && mode(5)==2);same_extras(2,original);
    }
    assert(k1_preset_pair_save(4,true,replacement));
    reboot();
    assert(k1_preset_pair_mask()==20 && mode(4)==1 && mode(5)==2 && mode(8)==9 && mode(9)==7);
    assert(!k1_preset_pair_save(5,false,replacement));
    assert(k1_preset_pair_save(2,false,replacement));
    reboot();
    assert(k1_preset_pair_mask()==20 && mode(4)==7 && mode(5)==9);
    same_extras(2,replacement);same_extras(4,replacement);
    // A legacy single-edge edit invalidates the old pair metadata and preserves other pairs.
    assert(k1_preset_slot_save(4,true));reboot();
    K1PairExtras check{};assert(!k1_preset_pair_extras(2,&check));same_extras(4,replacement);
    // Read an original unextended slot bank and make a new paired save beside it.
    auto* e=k1_host_fs_find(K1_PRESET_SLOTS_FILE);e->len-=sizeof(PairTrailer);reboot();
    assert(k1_preset_pair_mask()==20 && !k1_preset_pair_extras(4,&check));
    assert(k1_preset_pair_save(3,false,original));reboot();
    assert(k1_preset_pair_mask()==28 && mode(9)==7 && !k1_preset_pair_extras(4,&check));same_extras(3,original);
    // A failed load must leave an unreadable prior bank intact.
    e=k1_host_fs_find(K1_PRESET_SLOTS_FILE);assert(e);--e->len;
    auto truncated=bytes();reboot();
    assert(k1_preset_pair_mask()==-1 && !k1_preset_pair_save(2,false,replacement) && bytes()==truncated);
    puts("PASS real paired slot persistence: reload, atomic overwrite, unrelated pairs, reversed edge mapping, short write, corrupt staging readback, failed rename/open, truncated prior bank");
}
"""
with TemporaryDirectory() as tmp:
    path = Path(tmp)
    (path/"FS.h").write_text(fs)
    (path/"test.cpp").write_text(preamble+structs+board+store+api+test)
    import os
    subprocess.run([os.environ.get("CXX","c++"),"-std=c++17","-Wall","-Wextra","-Werror","-fsanitize=address,undefined",
                    "-I",str(fe/"persistence"),str(path/"test.cpp"),"-o",str(path/"test")],check=True)
    subprocess.run([str(path/"test")],check=True)
