// K1 Bloom brightness-reference probe (bench instrument). See k1_bloom_ref_probe.h.
#ifdef K1_BLOOM_REF_PROBE_V1
#include <Arduino.h>
#include <math.h>
#include <string.h>
#include <stdlib.h>
#include "esp32-hal-psram.h"
#include "../system/globals.h"
#include "k1_bloom_ref_probe.h"

static const uint32_t K1_HOPLOG_MAX_SECONDS = 300;
static const uint32_t K1_HOPLOG_LINE_HOPS = 64;
static const float K1_BLOOM_REF_DEFAULT = 128.0f;   // the constant the product build uses
static const float K1_BLOOM_REF_MIN = 8.0f;
static const float K1_BLOOM_REF_MAX = 1024.0f;

enum : uint8_t { HOPLOG_IDLE = 0, HOPLOG_RECORDING = 1, HOPLOG_DONE = 2 };

static volatile float s_reference = K1_BLOOM_REF_DEFAULT;
static uint16_t* s_buf = nullptr;
static uint32_t s_capacity = 0;          // hops allocated
static volatile uint32_t s_count = 0;    // hops written
static volatile uint8_t s_state = HOPLOG_IDLE;
static uint32_t s_start_ms = 0;
static uint32_t s_end_ms = 0;

// The serial command runs on the audio owner; the dump drains on an idle-priority task so
// the USB write never blocks new microphone hops (same pattern as audio/k1_mic_capture.cpp).
static StaticTask_t s_drain_storage;
static StackType_t s_drain_stack[4096 / sizeof(StackType_t)];
static TaskHandle_t s_drain_task = nullptr;
static volatile bool s_drain_busy = false;

static uint8_t* s_chroma = nullptr;       // 12 bytes per frame, same capacity as the hop buffer
static volatile uint32_t s_chroma_count = 0;

float k1_bloom_ref_counts() { return s_reference; }

void k1_bloom_ref_note_chroma(const float strengths[12]) {
  if (s_state != HOPLOG_RECORDING || s_chroma == nullptr) return;
  const uint32_t n = s_chroma_count;
  if (n >= s_capacity) return;
  for (unsigned i = 0; i < 12; ++i) {
    float v = isfinite(strengths[i]) ? strengths[i] : 0.0f;
    v = v < 0.0f ? 0.0f : (v > 1.0f ? 1.0f : v);
    s_chroma[n * 12u + i] = uint8_t(lroundf(v * 255.0f));
  }
  s_chroma_count = n + 1;
}

void k1_bloom_ref_note_hop(float rms_counts, bool silence_gate) {
  if (s_state != HOPLOG_RECORDING || s_buf == nullptr) return;
  if (s_count == 0) s_start_ms = millis();
  float scaled = isfinite(rms_counts) ? rms_counts * 4.0f : 0.0f;
  if (scaled < 0.0f) scaled = 0.0f;
  if (scaled > 32767.0f) scaled = 32767.0f;
  s_buf[s_count] = uint16_t(lroundf(scaled)) | (silence_gate ? 0x8000U : 0U);
  s_count = s_count + 1;
  if (s_count >= s_capacity) { s_end_ms = millis(); s_state = HOPLOG_DONE; }
}

static void hoplog_write_dump() {
  const uint32_t n = s_count;
  const uint32_t end_ms = s_end_ms ? s_end_ms : millis();
  USBSerial.printf("[HOPLOG-BEGIN hops=%lu line=%lu fmt=u16be:sil<<15|rms_x4 start_ms=%lu end_ms=%lu "
                   "sr=%lu chunk=%lu ref=%.2f]\n",
                   (unsigned long)n, (unsigned long)K1_HOPLOG_LINE_HOPS, (unsigned long)s_start_ms,
                   (unsigned long)end_ms, (unsigned long)CONFIG.SAMPLE_RATE,
                   (unsigned long)CONFIG.SAMPLES_PER_CHUNK, (double)s_reference);
  static const char* hexc = "0123456789abcdef";
  static char line[K1_HOPLOG_LINE_HOPS * 4 + 1];
  for (uint32_t off = 0, li = 0; s_buf != nullptr && off < n; off += K1_HOPLOG_LINE_HOPS, ++li) {
    const uint32_t m = (n - off < K1_HOPLOG_LINE_HOPS) ? (n - off) : K1_HOPLOG_LINE_HOPS;
    size_t h = 0;
    for (uint32_t i = 0; i < m; ++i) {
      const uint16_t v = s_buf[off + i];
      line[h++] = hexc[(v >> 12) & 0x0F];
      line[h++] = hexc[(v >> 8) & 0x0F];
      line[h++] = hexc[(v >> 4) & 0x0F];
      line[h++] = hexc[v & 0x0F];
    }
    line[h] = '\0';
    USBSerial.printf("H,%lu,", (unsigned long)li);
    USBSerial.println(line);
  }
  USBSerial.println("[HOPLOG-END]");
  const uint32_t frames = s_chroma_count;
  USBSerial.printf("[CHROMA-BEGIN frames=%lu line=16 fmt=12xu8]\n", (unsigned long)frames);
  static char cline[16 * 24 + 1];
  for (uint32_t off = 0, li = 0; s_chroma != nullptr && off < frames; off += 16, ++li) {
    const uint32_t m = (frames - off < 16) ? (frames - off) : 16;
    size_t h = 0;
    for (uint32_t i = 0; i < m * 12u; ++i) {
      const uint8_t v = s_chroma[off * 12u + i];
      cline[h++] = hexc[v >> 4];
      cline[h++] = hexc[v & 0x0F];
    }
    cline[h] = '\0';
    USBSerial.printf("C,%lu,", (unsigned long)li);
    USBSerial.println(cline);
  }
  USBSerial.println("[CHROMA-END]");
}

static void hoplog_drain_task(void*) {
  for (;;) {
    ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    hoplog_write_dump();
    s_drain_busy = false;
  }
}

static void hoplog_status() {
  static const char* names[] = {"idle", "recording", "done"};
  USBSerial.printf("[HOPLOG] state=%s hops=%lu capacity=%lu start_ms=%lu ref=%.2f rms_now=%.2f "
                   "silence=%d buf=%s drain=%s\n",
                   names[s_state < 3 ? s_state : 0], (unsigned long)s_count, (unsigned long)s_capacity,
                   (unsigned long)s_start_ms, (double)s_reference, (double)k1_fe_bloom_input_rms_counts,
                   silence ? 1 : 0, s_buf ? "psram" : "none", s_drain_busy ? "busy" : "idle");
}

static void hoplog_arm(const char* args) {
  if (s_drain_busy) { USBSerial.println("[HOPLOG] ARM FAIL: dump in progress"); return; }
  const long seconds = (args && args[0]) ? atol(args) : 0;
  if (seconds < 1 || seconds > (long)K1_HOPLOG_MAX_SECONDS) {
    USBSerial.println("[HOPLOG] ARM FAIL: seconds must be 1..300");
    return;
  }
  s_state = HOPLOG_IDLE;
  const uint32_t rate = CONFIG.SAMPLE_RATE ? CONFIG.SAMPLE_RATE : 12800;
  const uint32_t chunk = CONFIG.SAMPLES_PER_CHUNK ? CONFIG.SAMPLES_PER_CHUNK : 96;
  const uint32_t want = ((uint32_t)seconds * rate + chunk - 1) / chunk;
  if (s_buf != nullptr && s_capacity < want) { free(s_buf); s_buf = nullptr; s_capacity = 0; free(s_chroma); s_chroma = nullptr; }
  if (s_chroma == nullptr) s_chroma = (uint8_t*)ps_malloc((size_t)want * 12u);   // absent: hops still record
  s_chroma_count = 0;
  if (s_buf == nullptr) {
    s_buf = (uint16_t*)ps_malloc((size_t)want * sizeof(uint16_t));
    if (s_buf == nullptr) { USBSerial.println("[HOPLOG] ARM FAIL: ps_malloc returned NULL"); return; }
  }
  s_capacity = want;   // record exactly `want` hops even if the buffer is larger from an earlier arm
  s_count = 0;
  s_start_ms = 0;
  s_end_ms = 0;
  s_state = HOPLOG_RECORDING;
  USBSerial.printf("[HOPLOG] ARMED: %ld s, %lu hops (%lu samples at %lu Hz each), ref=%.2f\n",
                   seconds, (unsigned long)want, (unsigned long)chunk, (unsigned long)rate,
                   (double)s_reference);
}

static void hoplog_dump() {
  if (s_drain_busy) { USBSerial.println("[HOPLOG] DUMP FAIL: dump in progress"); return; }
  if (s_drain_task == nullptr) {
    s_drain_task = xTaskCreateStaticPinnedToCore(hoplog_drain_task, "hoplog_drain", sizeof(s_drain_stack),
                                                 nullptr, tskIDLE_PRIORITY, s_drain_stack, &s_drain_storage, 0);
    if (s_drain_task == nullptr) { USBSerial.println("[HOPLOG] DUMP FAIL: drain task unavailable"); return; }
  }
  if (s_state == HOPLOG_RECORDING) s_end_ms = millis();
  s_state = (s_count > 0) ? HOPLOG_DONE : HOPLOG_IDLE;   // stop recording; data is now immutable
  s_drain_busy = true;
  xTaskNotifyGive(s_drain_task);
}

static void bloom_ref_set(const char* args) {
  const float v = (args && args[0]) ? (float)atof(args) : 0.0f;
  if (!(v >= K1_BLOOM_REF_MIN && v <= K1_BLOOM_REF_MAX)) {
    USBSerial.printf("[BLOOMREF] FAIL: counts must be %.0f..%.0f (now %.2f)\n",
                     (double)K1_BLOOM_REF_MIN, (double)K1_BLOOM_REF_MAX, (double)s_reference);
    return;
  }
  s_reference = v;
  USBSerial.printf("[BLOOMREF] ref=%.2f counts (RAM only; a restart returns to %.0f)\n",
                   (double)s_reference, (double)K1_BLOOM_REF_DEFAULT);
}

bool k1_bloom_ref_dispatch(const char* command_type, char* command_data) {
  if (strcmp(command_type, "hoplog_arm") == 0) { hoplog_arm(command_data); return true; }
  if (strcmp(command_type, "hoplog_status") == 0) { hoplog_status(); return true; }
  if (strcmp(command_type, "hoplog_dump") == 0) { hoplog_dump(); return true; }
  if (strcmp(command_type, "bloom_ref") == 0) { bloom_ref_set(command_data); return true; }
  return false;
}
#endif  // K1_BLOOM_REF_PROBE_V1
