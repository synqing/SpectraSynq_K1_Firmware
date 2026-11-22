#pragma once

// Reuse the harness filesystem and inject faults at the Arduino file boundary.
#define File UnfaultedFile
#define HostLittleFS UnfaultedLittleFS
#define LittleFS UnfaultedFS
#include "../../../scripts/regression-harness/stubs/FS.h"
#undef LittleFS
#undef HostLittleFS
#undef File

enum class Fault { none, open_write, short_write, open_readback, corrupt_readback, rename, committed_open };
inline Fault fault = Fault::none;
inline unsigned injections = 0;
inline unsigned rename_calls = 0;
inline unsigned readbacks = 0;
inline bool write_closed = false;
inline char write_path[K1_HOST_FS_PATH] = {};

class File : public UnfaultedFile {
 public:
  File(UnfaultedFile file, const char *path, bool writing)
      : UnfaultedFile(file), path_(path), writing_(writing) {}

  size_t write(const uint8_t *bytes, size_t size) {
    if (fault == Fault::short_write && written_ + size > 10) {
      ++injections;
      size = 10 - written_;
    }
    const size_t count = UnfaultedFile::write(bytes, size);
    written_ += count;
    return count;
  }

  void close() {
    if (*this && writing_) {
      write_closed = true;
      auto *entry = k1_host_fs_find(path_);
      if (fault == Fault::corrupt_readback && entry->len > 11) {
        entry->data[11] ^= 1;
        ++injections;
      }
    }
    UnfaultedFile::close();
  }

 private:
  const char *path_;
  bool writing_;
  size_t written_ = 0;
};

class PresetTestFS : public UnfaultedLittleFS {
 public:
  File open(const char *path, const char *mode = FILE_READ) {
    const bool writing = strcmp(mode, FILE_WRITE) == 0;
    if (writing) {
      strncpy(write_path, path, sizeof(write_path) - 1);
      if (fault == Fault::open_write) {
        ++injections;
        return {UnfaultedFile(), path, false};
      }
    } else {
      if (fault == Fault::committed_open && k1_host_fs_find(path)) {
        ++injections;
        return {UnfaultedFile(), path, false};
      }
      if (write_closed && strcmp(path, write_path) == 0) {
        ++readbacks;
        if (fault == Fault::open_readback) {
          ++injections;
          return {UnfaultedFile(), path, false};
        }
      }
    }
    return {UnfaultedLittleFS::open(path, mode), path, writing};
  }

  bool rename(const char *from, const char *to) {
    ++rename_calls;
    if (fault == Fault::rename) {
      ++injections;
      return false;
    }
    return UnfaultedLittleFS::rename(from, to);
  }
};

inline PresetTestFS LittleFS;
