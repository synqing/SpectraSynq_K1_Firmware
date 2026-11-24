// K1 microphone capture (bench diagnostic). See k1_mic_capture.h.
#ifdef K1_MIC_CAPTURE_V1
#include <Arduino.h>
#include <string.h>
#include <stdlib.h>
#include "esp_crc.h"
#include "esp32-hal-psram.h"
#include "../system/globals.h"
#include "k1_mic_capture.h"

static const uint32_t K1_MICCAP_MAX_SECONDS = 300;
static const uint32_t K1_MICCAP_LINE_SAMPLES = 256;

enum : uint8_t { MICCAP_IDLE = 0, MICCAP_RECORDING = 1, MICCAP_DONE = 2 };

static int16_t* s_buf = nullptr;
static uint32_t s_capacity = 0;          // samples allocated
static volatile uint32_t s_count = 0;    // samples written
static volatile uint8_t s_state = MICCAP_IDLE;
static uint32_t s_start_ms = 0;
static uint32_t s_rate = 12800;

// The serial command runs on the audio owner; the dump drains on an idle-priority
// task so a multi-megabyte USB write never blocks new microphone hops (same
// pattern as visual/k1_render_trace.cpp).
static StaticTask_t s_drain_storage;
static StackType_t s_drain_stack[6144 / sizeof(StackType_t)];
static TaskHandle_t s_drain_task = nullptr;
static volatile bool s_drain_busy = false;

static void miccap_write_dump() {
  const uint32_t n = s_count;
  if (s_buf == nullptr || n == 0) {
    USBSerial.println("[MICPCM-BEGIN samples=0 crc32=0]");
    USBSerial.println("[MICPCM-END]");
    return;
  }
  const uint32_t crc = esp_crc32_le(0, (const uint8_t*)s_buf, (size_t)n * sizeof(int16_t));
  USBSerial.printf("[MICPCM-BEGIN samples=%lu sr=%lu fmt=s16le line=%lu start_ms=%lu crc32=%08lx]\n",
                   (unsigned long)n, (unsigned long)s_rate, (unsigned long)K1_MICCAP_LINE_SAMPLES,
                   (unsigned long)s_start_ms, (unsigned long)crc);
  static const char* hexc = "0123456789abcdef";
  static char line[K1_MICCAP_LINE_SAMPLES * 4 + 1];
  for (uint32_t off = 0, li = 0; off < n; off += K1_MICCAP_LINE_SAMPLES, ++li) {
    const uint32_t m = (n - off < K1_MICCAP_LINE_SAMPLES) ? (n - off) : K1_MICCAP_LINE_SAMPLES;
    const uint8_t* p = (const uint8_t*)&s_buf[off];   // little-endian s16 bytes, in memory order
    size_t h = 0;
    for (uint32_t b = 0; b < m * 2U; ++b) {
      line[h++] = hexc[p[b] >> 4];
      line[h++] = hexc[p[b] & 0x0F];
    }
    line[h] = '\0';
    USBSerial.printf("M,%lu,", (unsigned long)li);
    USBSerial.println(line);
  }
  USBSerial.println("[MICPCM-END]");
}

static void miccap_drain_task(void*) {
  for (;;) {
    ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    miccap_write_dump();
    s_drain_busy = false;
  }
}

static void miccap_status() {
  static const char* names[] = {"idle", "recording", "done"};
  USBSerial.printf("[MICCAP] state=%s samples=%lu capacity=%lu sr=%lu seconds=%.2f start_ms=%lu buf=%s drain=%s\n",
                   names[s_state < 3 ? s_state : 0], (unsigned long)s_count, (unsigned long)s_capacity,
                   (unsigned long)s_rate, (double)s_count / (double)s_rate, (unsigned long)s_start_ms,
                   s_buf ? "psram" : "none", s_drain_busy ? "busy" : "idle");
}

static void miccap_arm(const char* args) {
  if (s_drain_busy) { USBSerial.println("[MICCAP] ARM FAIL: dump in progress"); return; }
  const long seconds = (args && args[0]) ? atol(args) : 0;
  if (seconds < 1 || seconds > (long)K1_MICCAP_MAX_SECONDS) {
    USBSerial.println("[MICCAP] ARM FAIL: seconds must be 1..300");
    return;
  }
  s_state = MICCAP_IDLE;
  s_rate = CONFIG.SAMPLE_RATE ? CONFIG.SAMPLE_RATE : 12800;
  const uint32_t want = (uint32_t)seconds * s_rate;
  if (s_buf != nullptr && s_capacity < want) { free(s_buf); s_buf = nullptr; s_capacity = 0; }
  if (s_buf == nullptr) {
    s_buf = (int16_t*)ps_malloc((size_t)want * sizeof(int16_t));
    if (s_buf == nullptr) { USBSerial.println("[MICCAP] ARM FAIL: ps_malloc returned NULL"); return; }
    s_capacity = want;
  }
  s_count = 0;
  s_start_ms = 0;
  // Record exactly `want` samples even if the buffer is larger from an earlier arm.
  s_capacity = want;
  s_state = MICCAP_RECORDING;
#if defined(K1_MIC_IM73D_PDM_V1)
  USBSerial.printf("[MICCAP] ARMED: %ld s, %lu samples at %lu Hz (raw IM73D, before gain)\n",
#else
  USBSerial.printf("[MICCAP] ARMED: %ld s, %lu samples at %lu Hz (raw IM69D, before gain)\n",
#endif
                   seconds, (unsigned long)want, (unsigned long)s_rate);
}

static void miccap_dump() {
  if (s_drain_busy) { USBSerial.println("[MICCAP] DUMP FAIL: dump in progress"); return; }
  if (s_drain_task == nullptr) {
    s_drain_task = xTaskCreateStaticPinnedToCore(miccap_drain_task, "miccap_drain", sizeof(s_drain_stack),
                                                 nullptr, tskIDLE_PRIORITY, s_drain_stack, &s_drain_storage, 0);
    if (s_drain_task == nullptr) { USBSerial.println("[MICCAP] DUMP FAIL: drain task unavailable"); return; }
  }
  s_state = (s_count > 0) ? MICCAP_DONE : MICCAP_IDLE;   // stop recording; data is now immutable
  s_drain_busy = true;
  xTaskNotifyGive(s_drain_task);
}

void k1_mic_capture_note(const int16_t* samples, uint32_t n) {
  if (s_state != MICCAP_RECORDING || s_buf == nullptr) return;
  if (s_count == 0) s_start_ms = millis();
  const uint32_t room = s_capacity - s_count;
  const uint32_t m = (n < room) ? n : room;
  memcpy(&s_buf[s_count], samples, (size_t)m * sizeof(int16_t));
  s_count = s_count + m;
  if (s_count >= s_capacity) s_state = MICCAP_DONE;
}

bool k1_mic_capture_dispatch(const char* command_type, char* command_data) {
  if (strcmp(command_type, "mic_arm") == 0) { miccap_arm(command_data); return true; }
  if (strcmp(command_type, "mic_status") == 0) { miccap_status(); return true; }
  if (strcmp(command_type, "mic_dump") == 0) { miccap_dump(); return true; }
  return false;
}
#endif  // K1_MIC_CAPTURE_V1
