#include <cstdio>

#include "globals.h"
#include "k1_effect_queue.h"
#include "k1_tempo.h"

K1TempoEvent k1_tempo_read() { return {}; }
void save_config_delayed() {}

static bool matches(uint8_t slot, uint8_t mode, float photons) {
  K1ChannelPreset preset{};
  return k1_preset_slot_get(slot, &preset) &&
         preset.lightshow_mode == mode && preset.photons == photons;
}

static bool check(bool ok, const char *message) {
  if (!ok) std::fprintf(stderr, "%s\n", message);
  return ok;
}

int main(int argc, char **argv) {
  if (argc != 4) return 2;
  const char *operation = argv[1];
  const char *bank = K1_PRESET_SLOTS_FILE;
  uint8_t original[K1_HOST_FS_BYTES];
  auto *fixture = std::fopen(argv[2], "rb");
  if (!fixture) return 2;
  const size_t length = std::fread(original, 1, sizeof(original), fixture);
  const bool read_ok = length > 0 && std::feof(fixture) && !std::ferror(fixture);
  std::fclose(fixture);
  if (!read_ok || !k1_host_fs_put(bank, original, length)) return 2;

  if (strcmp(operation, "boot_old") == 0)
    return check(matches(0, 3, .25f) && matches(9, LIGHT_MODE_BLOOM, .5f), "old bank slots") ? 0 : 1;
  if (strcmp(operation, "boot_new") == 0)
    return check(matches(0, 7, .75f) && matches(9, LIGHT_MODE_BLOOM, .5f), "replacement bank slots") ? 0 : 1;

  const bool malformed = strcmp(operation, "malformed") == 0;
  const bool unreadable = strcmp(operation, "committed_open") == 0;
  const bool success = strcmp(operation, "replace") == 0;
  const bool blocked = malformed || unreadable;
  if (!blocked && !check(matches(0, 3, .25f) && matches(9, LIGHT_MODE_BLOOM, .5f), "old bank slots")) return 1;

  struct FaultCase { const char *name; Fault fault; };
  const FaultCase cases[] = {
    {"open_write", Fault::open_write}, {"short_write", Fault::short_write},
    {"open_readback", Fault::open_readback}, {"corrupt_readback", Fault::corrupt_readback},
    {"rename", Fault::rename}, {"committed_open", Fault::committed_open},
  };
  for (const auto &item : cases) {
    if (strcmp(operation, item.name) == 0) fault = item.fault;
  }

  SECONDARY_LIGHTSHOW_MODE = 7;
  SECONDARY_PHOTONS = .75f;
  const bool saved = k1_preset_slot_save(0, true);
  fault = Fault::none;
  const auto *entry = k1_host_fs_find(bank);
  if (!check(entry != nullptr, "committed bank missing")) return 1;

  bool ok = check(saved == success, "save returned wrong result");
  ok &= check(injections == unsigned(!success && !malformed), "fault injection count");
  const bool unchanged = entry->len == length && memcmp(entry->data, original, length) == 0;
  ok &= check(unchanged != success, "committed bank changed unexpectedly");
  unsigned active_files = 0;
  for (const auto &file : k1_host_fs_table) active_files += file.used;
  ok &= check(active_files == 1, "temporary file left behind");
  ok &= check(blocked ? write_path[0] == '\0' : write_path[0] && strcmp(write_path, bank) != 0,
              "write target must stage separately, or stay closed if old bank cannot load");
  const bool publishes = success || strcmp(operation, "rename") == 0;
  ok &= check(rename_calls == unsigned(publishes), "unexpected rename");
  const bool expects_readback = publishes || strcmp(operation, "open_readback") == 0 ||
                               strcmp(operation, "corrupt_readback") == 0;
  ok &= check(readbacks == unsigned(expects_readback), "unexpected staged readback count");
  if (!malformed) {
    ok &= check(matches(0, success ? 7 : 3, success ? .75f : .25f) && matches(9, LIGHT_MODE_BLOOM, .5f),
                "in-memory bank slots");
  }

  auto *output = std::fopen(argv[3], "wb");
  if (!output) return 2;
  const bool wrote = std::fwrite(entry->data, 1, entry->len, output) == entry->len;
  if (std::fclose(output) != 0 || !wrote) return 2;
  return ok ? 0 : 1;
}
