#include "k1_fe_board.h"

#ifdef K1_FE_BOARD_V1

#include <Arduino.h>
#include <Wire.h>
#include <driver/gpio.h>
#include <string.h>

#include "k1_pcm1808_input.h"
#include "../audio/k1_afe2.h"  // AFE2-S7 line meter floors (:line_cfg)
#include <math.h>
#ifdef K1_FE_BOARD_GX
#include <atomic>
#include "k1_fe_gx_power_policy.h"
#endif

#ifndef USBSerial
#define USBSerial Serial
#endif

#ifdef K1_FE_S31_WS2812_V1
#include "k1_fe_controls_engine.h"  // G02 physical controls (bench image only)
#endif

#if !K1_PCM1808_LINE_SWITCH
#error "K1_FE_BOARD_V1 needs K1_PCM1808_LINE_SWITCH=1 (jack-selected PCM1808 line-in)"
#endif

// ── Policy timings ──────────────────────────────────────────────────────────
#ifndef K1_FE_BOARD_GX
static const uint32_t K1_FE_PG_RISE_STABLE_MS = 250;  // INPUT_20V_PG high this long before POWER_PERMIT
static const uint32_t K1_FE_PERMIT_TO_LED_MS = 20;    // POWER_PERMIT settles before LED_ENABLE
static const uint32_t K1_FE_LED_PG_READ_MS = 150;     // eFuse + buck soft-start before LED_PG readback
static const uint32_t K1_FE_DARK_REMINDER_MS = 60000; // repeat the "why dark" line while 5 V-only
static const int K1_FE_PG_DROP_LATCH_COUNT = 3;        // this many 20 V drops while lit ...
static const uint32_t K1_FE_PG_DROP_LATCH_WINDOW_MS = 10000; // ... inside this window latch the LEDs off

// ── STUSB4500 registers (ST usb-c/STUSB4500 USB_PD_defines_STUSB-GEN1S.h;
//    NVM sequence follows ST NVM_Flasher as ported by SparkFun_STUSB4500) ────
static const uint8_t STUSB_DEVICE_ID = 0x2F;
static const uint8_t STUSB_DPM_PDO_NUMB = 0x70;
static const uint8_t STUSB_DPM_SNK_PDO1 = 0x85;   // 3 x 32-bit, little-endian
static const uint8_t STUSB_RDO_STATUS = 0x91;     // 32-bit
static const uint8_t STUSB_RW_BUFFER = 0x53;
static const uint8_t STUSB_FTP_PASSWORD_REG = 0x95;
static const uint8_t STUSB_FTP_PASSWORD = 0x47;
static const uint8_t STUSB_FTP_CTRL_0 = 0x96;
static const uint8_t STUSB_FTP_CTRL_1 = 0x97;
static const uint8_t FTP_CUST_PWR = 0x80;
static const uint8_t FTP_CUST_RST_N = 0x40;
static const uint8_t FTP_CUST_REQ = 0x10;
static const uint8_t FTP_CUST_SECT = 0x07;
static const uint8_t FTP_CUST_SER = 0xF8;
static const uint8_t FTP_CUST_OPCODE = 0x07;
static const uint8_t FTP_OP_READ = 0x00;
static const uint8_t FTP_OP_WRITE_PL = 0x01;
static const uint8_t FTP_OP_WRITE_SER = 0x02;
static const uint8_t FTP_OP_ERASE_SECTOR = 0x05;
static const uint8_t FTP_OP_PROG_SECTOR = 0x06;
static const uint8_t FTP_OP_SOFT_PROG_SECTOR = 0x07;
static const uint8_t FTP_ALL_SECTORS = 0x1F;
static const int K1_FE_NVM_SECTORS = 5;
static const int K1_FE_NVM_SECTOR_BYTES = 8;
// ST factory NVM image (SparkFun_STUSB4500 write(defaultVals), decodes to
// 5 V 1.5 A / 15 V 1.5 A / 20 V 1.0 A, GPIO_CFG = error recovery). The FE image
// is this plus the PDO fields, so a write never carries forward unknown bytes.
static const uint8_t K1_FE_ST_FACTORY_NVM[5][8] = {
    {0x00, 0x00, 0xB0, 0xAA, 0x00, 0x45, 0x00, 0x00},
    {0x10, 0x40, 0x9C, 0x1C, 0xFF, 0x01, 0x3C, 0xDF},
    {0x02, 0x40, 0x0F, 0x00, 0x32, 0x00, 0xFC, 0xF1},
    {0x00, 0x19, 0x56, 0xAF, 0xF5, 0x35, 0x5F, 0x00},
    {0x00, 0x4B, 0x90, 0x21, 0x43, 0x00, 0x40, 0xFB},
};

// ── FE sink profile (OI-11; R3 power-connections.json "NVM5V0.5A /20V3A /20V5A") ─
static const uint32_t K1_FE_PD_PDO1_MA = 500;
static const uint32_t K1_FE_PD_PDO2_MA = 3000;
static const uint32_t K1_FE_PD_PDO3_MA = 5000;
static const uint32_t K1_FE_PD_PDO23_MV = 20000;
static const uint8_t K1_FE_PD_PDO_COUNT = 3;

// NVM current code: 0 = flex, 0.5-3.0 A in 0.25 A steps (code 1-11),
// 3.0-5.0 A in 0.5 A steps (code 11-15).
static constexpr uint8_t k1_fe_nvm_current_code(uint32_t ma) {
  return (ma < 500u) ? 0u : (ma <= 3000u) ? (uint8_t)((4u * ma) / 1000u - 1u)
                                         : (uint8_t)((2u * ma) / 1000u + 5u);
}
static constexpr uint32_t k1_fe_nvm_current_ma(uint8_t code) {
  return (code == 0u) ? 0u : (code < 11u) ? (uint32_t)code * 250u + 250u
                                         : (uint32_t)code * 500u - 2500u;
}
static_assert(k1_fe_nvm_current_code(K1_FE_PD_PDO1_MA) == 1, "0.5 A must be NVM code 1");
static_assert(k1_fe_nvm_current_code(K1_FE_PD_PDO2_MA) == 11, "3.0 A must be NVM code 11");
static_assert(k1_fe_nvm_current_code(K1_FE_PD_PDO3_MA) == 15, "5.0 A must be NVM code 15");
static_assert(k1_fe_nvm_current_ma(k1_fe_nvm_current_code(K1_FE_PD_PDO1_MA)) == K1_FE_PD_PDO1_MA, "PDO1 round trip");
static_assert(k1_fe_nvm_current_ma(k1_fe_nvm_current_code(K1_FE_PD_PDO2_MA)) == K1_FE_PD_PDO2_MA, "PDO2 round trip");
static_assert(k1_fe_nvm_current_ma(k1_fe_nvm_current_code(K1_FE_PD_PDO3_MA)) == K1_FE_PD_PDO3_MA, "PDO3 round trip");
static const uint16_t K1_FE_PD_PDO23_V50 = (uint16_t)(K1_FE_PD_PDO23_MV / 50u);  // 10-bit, 50 mV units
static_assert(K1_FE_PD_PDO23_MV / 50u < 1024u, "PDO voltage must fit the 10-bit NVM field");

#endif  // legacy STUSB4500 policy constants
static const uint32_t K1_FE_JACK_STABLE_MS = 100;
static const int64_t K1_FE_HEARTBEAT_HALF_US = 500000;

// ── State ───────────────────────────────────────────────────────────────────
enum K1FeSrcOverride : uint8_t { K1_FE_SRC_AUTO = 0, K1_FE_SRC_MIC = 1, K1_FE_SRC_LINE = 2 };

static bool s_board;            // selected physical profile initialized at boot
#ifdef K1_FE_BOARD_GX
static bool s_i2c_ready;
static int s_vbus_pg = -1;
static K1FeGxPowerPolicy s_gx_power;
alignas(4) static std::atomic<uint32_t> s_gx_budget_token{0};
alignas(4) static std::atomic<uint32_t> s_gx_submitted_token{0};
alignas(4) static std::atomic<uint32_t> s_gx_policy_seen_ms{0};
static uint16_t s_gx_budget_generation;
static uint32_t s_gx_cc1_mv, s_gx_cc2_mv, s_gx_sample_ms;
static bool s_gx_sampled;
#ifdef K1_PLATFORM_S31
// LED enables as last driven (output pins do not read back) and the six controls.
static int s_s31_oe_a = -1, s_s31_oe_b = -1;
static constexpr int kS31CtrlCount = 6;
static const int kS31CtrlPin[kS31CtrlCount] = {K1_FE_USER1_N_PIN,   K1_FE_USER2_N_PIN,
                                               K1_FE_USER3_N_PIN,   K1_FE_NAV_LEFT_PIN,
                                               K1_FE_NAV_PRESS_PIN, K1_FE_NAV_RIGHT_PIN};
static const char* const kS31CtrlName[kS31CtrlCount] = {"user1", "user2", "user3",
                                                        "nav_left", "nav_press", "nav_right"};
static int s_s31_ctrl_level[kS31CtrlCount] = {-1, -1, -1, -1, -1, -1};

// Prints one line per control whose level changed (0 = pressed). Core 0 housekeeping.
static void k1_fe_s31_controls_poll(bool force) {
#ifdef K1_FE_S31_WS2812_V1
  if (!force) {  // the controls engine debounces, logs and acts; :fe_status still prints levels
    k1fc::poll(millis());
    return;
  }
#endif
  for (int i = 0; i < kS31CtrlCount; i++) {
    if (kS31CtrlPin[i] < 0) continue;
    const int level = gpio_get_level((gpio_num_t)kS31CtrlPin[i]);
    if (force || level != s_s31_ctrl_level[i]) {
      USBSerial.printf("[FECTRL] %s=%d gpio=%d%s\n", kS31CtrlName[i], level, kS31CtrlPin[i],
                       level == 0 ? " pressed" : "");
      s_s31_ctrl_level[i] = level;
    }
  }
}
#endif
// Xtensa advertises sometimes-lock-free atomics; this mailbox uses only
// aligned 32-bit loads/stores. Target disassembly is l32i/s32i + memw,
// with no atomic helper, lock, compare/exchange or retry loop.
static_assert(sizeof(std::atomic<uint32_t>) == 4, "Gx mailbox must stay one word");
#else
static uint8_t s_device_id;
static bool s_permit;
static bool s_led_enable;
static uint32_t s_pg_high_since;
static uint32_t s_permit_at;
static uint32_t s_led_enable_at;
static bool s_led_pg_reported;
static int s_led_pg_a = -1;
static int s_led_pg_b = -1;
static int s_pd_fault_n = -1;
static uint32_t s_dark_reported_at;
static bool s_dark_reported;
static bool s_latched_off;      // 20 V input kept dropping while lit: LEDs stay off until reboot
static uint32_t s_pg_drop_at[K1_FE_PG_DROP_LATCH_COUNT];
static int s_pg_drop_n;
#endif  // legacy power-policy state
static bool s_cal_hold_reported;

static bool s_jack_raw;
static bool s_jack_stable;
static uint32_t s_jack_changed_at;
static K1FeSrcOverride s_override = K1_FE_SRC_AUTO;
static bool s_line_selected;
static bool s_line_active;      // latched per hop by k1_fe_audio_line_hop_begin()
static int s_reported_source = -1;
static bool s_unavailable_reported;

#ifndef K1_FE_BOARD_GX
// ── STUSB4500 I2C ───────────────────────────────────────────────────────────
static bool pd_write(uint8_t reg, const uint8_t *data, size_t n) {
  Wire.beginTransmission((uint8_t)K1_FE_STUSB4500_ADDR);
  Wire.write(reg);
  Wire.write(data, n);
  return Wire.endTransmission() == 0;
}

static bool pd_write1(uint8_t reg, uint8_t value) { return pd_write(reg, &value, 1); }

static bool pd_read(uint8_t reg, uint8_t *data, size_t n) {
  Wire.beginTransmission((uint8_t)K1_FE_STUSB4500_ADDR);
  Wire.write(reg);
  if (Wire.endTransmission() != 0) {
    return false;
  }
  if (Wire.requestFrom((uint16_t)K1_FE_STUSB4500_ADDR, n, true) != n) {
    return false;
  }
  for (size_t i = 0; i < n; i++) {
    data[i] = (uint8_t)Wire.read();
  }
  return true;
}

// FTP_CUST_REQ is cleared by the NVM controller when an operation finishes.
static bool pd_wait_req_clear(uint32_t timeout_ms) {
  const uint32_t t0 = millis();
  for (;;) {
    uint8_t v = 0;
    if (!pd_read(STUSB_FTP_CTRL_0, &v, 1)) {
      return false;
    }
    if ((v & FTP_CUST_REQ) == 0) {
      return true;
    }
    if (millis() - t0 >= timeout_ms) {
      return false;
    }
#ifdef K1_AUDIO_FREEZE_GUARD_V1
    feedLoopWDT();  // erase can take hundreds of ms; never let the loop watchdog cut a write
#endif
    delay(2);
  }
}

static bool pd_ftp_op(uint8_t opcode, uint8_t sector, uint32_t timeout_ms) {
  return pd_write1(STUSB_FTP_CTRL_1, (uint8_t)(opcode & FTP_CUST_OPCODE)) &&
         pd_write1(STUSB_FTP_CTRL_0, (uint8_t)((sector & FTP_CUST_SECT) | FTP_CUST_PWR |
                                                FTP_CUST_RST_N | FTP_CUST_REQ)) &&
         pd_wait_req_clear(timeout_ms);
}

static bool pd_nvm_exit() {
  const bool a = pd_write1(STUSB_FTP_CTRL_0, FTP_CUST_RST_N);
  const bool b = pd_write1(STUSB_FTP_PASSWORD_REG, 0x00);
  return a && b;
}

static bool pd_nvm_read(uint8_t s[K1_FE_NVM_SECTORS][K1_FE_NVM_SECTOR_BYTES]) {
  bool ok = pd_write1(STUSB_FTP_PASSWORD_REG, STUSB_FTP_PASSWORD) &&
            pd_write1(STUSB_FTP_CTRL_0, 0x00) &&
            pd_write1(STUSB_FTP_CTRL_0, FTP_CUST_PWR | FTP_CUST_RST_N);
  for (int i = 0; ok && i < K1_FE_NVM_SECTORS; i++) {
    ok = pd_write1(STUSB_FTP_CTRL_0, FTP_CUST_PWR | FTP_CUST_RST_N) &&
         pd_ftp_op(FTP_OP_READ, (uint8_t)i, 500) &&
         pd_read(STUSB_RW_BUFFER, s[i], K1_FE_NVM_SECTOR_BYTES);
  }
  const bool exit_ok = pd_nvm_exit();
  return ok && exit_ok;
}

static bool pd_nvm_write_all(const uint8_t s[K1_FE_NVM_SECTORS][K1_FE_NVM_SECTOR_BYTES]) {
  // Enter write mode and erase all five sectors.
  bool ok = pd_write1(STUSB_FTP_PASSWORD_REG, STUSB_FTP_PASSWORD) &&
            pd_write1(STUSB_RW_BUFFER, 0x00) &&  // must be NULL for the erase
            pd_write1(STUSB_FTP_CTRL_0, 0x00) &&
            pd_write1(STUSB_FTP_CTRL_0, FTP_CUST_PWR | FTP_CUST_RST_N) &&
            pd_write1(STUSB_FTP_CTRL_1, (uint8_t)(((FTP_ALL_SECTORS << 3) & FTP_CUST_SER) |
                                                  (FTP_OP_WRITE_SER & FTP_CUST_OPCODE))) &&
            pd_write1(STUSB_FTP_CTRL_0, FTP_CUST_PWR | FTP_CUST_RST_N | FTP_CUST_REQ) &&
            pd_wait_req_clear(2000) &&
            pd_ftp_op(FTP_OP_SOFT_PROG_SECTOR, 0, 2000) &&
            pd_ftp_op(FTP_OP_ERASE_SECTOR, 0, 2000);
  for (int i = 0; ok && i < K1_FE_NVM_SECTORS; i++) {
    ok = pd_write(STUSB_RW_BUFFER, s[i], K1_FE_NVM_SECTOR_BYTES) &&
         pd_write1(STUSB_FTP_CTRL_0, FTP_CUST_PWR | FTP_CUST_RST_N) &&
         pd_ftp_op(FTP_OP_WRITE_PL, 0, 500) &&
         pd_ftp_op(FTP_OP_PROG_SECTOR, (uint8_t)i, 500);
  }
  const bool exit_ok = pd_nvm_exit();
  return ok && exit_ok;
}

// NVM field map (SparkFun_STUSB4500 read()/write(), checked against ST's
// factory default sectors, which decode to 5 V 1.5 A / 15 V 1.5 A / 20 V 1.0 A).
static void pd_profile_apply(uint8_t s[K1_FE_NVM_SECTORS][K1_FE_NVM_SECTOR_BYTES]) {
  s[3][2] = (uint8_t)((s[3][2] & 0xF9) | (K1_FE_PD_PDO_COUNT << 1));                         // PDO count, bits 2:1
  s[3][2] = (uint8_t)((s[3][2] & 0x0F) | (k1_fe_nvm_current_code(K1_FE_PD_PDO1_MA) << 4));  // PDO1 current
  s[3][4] = (uint8_t)((s[3][4] & 0xF0) | k1_fe_nvm_current_code(K1_FE_PD_PDO2_MA));         // PDO2 current
  s[3][5] = (uint8_t)((s[3][5] & 0x0F) | (k1_fe_nvm_current_code(K1_FE_PD_PDO3_MA) << 4));  // PDO3 current
  s[4][0] = (uint8_t)((s[4][0] & 0x3F) | ((K1_FE_PD_PDO23_V50 & 0x03) << 6));               // PDO2 V bits 1:0
  s[4][1] = (uint8_t)(K1_FE_PD_PDO23_V50 >> 2);                                             // PDO2 V bits 9:2
  s[4][2] = (uint8_t)(K1_FE_PD_PDO23_V50 & 0xFF);                                           // PDO3 V bits 7:0
  s[4][3] = (uint8_t)((s[4][3] & 0xFC) | (K1_FE_PD_PDO23_V50 >> 8));                        // PDO3 V bits 9:8
}

static void pd_profile_print(const char *tag, const uint8_t s[K1_FE_NVM_SECTORS][K1_FE_NVM_SECTOR_BYTES]) {
  const uint32_t pdo2_v50 = ((uint32_t)s[4][1] << 2) | ((uint32_t)s[4][0] >> 6);
  const uint32_t pdo3_v50 = (((uint32_t)s[4][3] & 0x03) << 8) | (uint32_t)s[4][2];
  USBSerial.printf("[PDNVM] %s pdo_count=%u pdo1=5000mV/%umA pdo2=%umV/%umA pdo3=%umV/%umA gpio_cfg=%u\n", tag,
                   (unsigned)((s[3][2] & 0x06) >> 1),
                   (unsigned)k1_fe_nvm_current_ma((uint8_t)((s[3][2] & 0xF0) >> 4)),
                   (unsigned)(pdo2_v50 * 50u), (unsigned)k1_fe_nvm_current_ma((uint8_t)(s[3][4] & 0x0F)),
                   (unsigned)(pdo3_v50 * 50u), (unsigned)k1_fe_nvm_current_ma((uint8_t)((s[3][5] & 0xF0) >> 4)),
                   (unsigned)((s[1][0] & 0x30) >> 4));
  for (int i = 0; i < K1_FE_NVM_SECTORS; i++) {
    USBSerial.printf("[PDNVM] %s sector%d=", tag, i);
    for (int b = 0; b < K1_FE_NVM_SECTOR_BYTES; b++) {
      USBSerial.printf("%02X", s[i][b]);
    }
    USBSerial.println();
  }
}

// golden = operator recovery (`:pd_nvm_write=golden`): write the FE image even
// when the chip holds neither the ST factory image nor the FE image (e.g. a
// write that was interrupted part-way).
static void k1_fe_pd_nvm_write(bool golden) {
  if (!s_board) {
    USBSerial.println("[PDNVM] FAIL reason=stusb4500_not_detected");
    return;
  }
  uint8_t before[K1_FE_NVM_SECTORS][K1_FE_NVM_SECTOR_BYTES] = {};
  if (!pd_nvm_read(before)) {
    USBSerial.println("[PDNVM] FAIL reason=nvm_read_before");
    return;
  }
  pd_profile_print("before", before);
  uint8_t target[K1_FE_NVM_SECTORS][K1_FE_NVM_SECTOR_BYTES];
  memcpy(target, K1_FE_ST_FACTORY_NVM, sizeof(target));
  pd_profile_apply(target);
  const bool already = (memcmp(target, before, sizeof(target)) == 0);
  const bool factory = (memcmp(K1_FE_ST_FACTORY_NVM, before, sizeof(before)) == 0);
  if (already) {
    USBSerial.println("[PDNVM] already_programmed=1 write=SKIPPED");
  } else if (!factory && !golden) {
    USBSerial.println("[PDNVM] FAIL reason=unrecognised_nvm_image (neither ST factory nor FE profile); "
                      "nothing written. Review the sectors above; recovery: :pd_nvm_write=golden");
    return;
  } else {
    USBSerial.printf("[PDNVM] writing %s (show pauses about 1 s)...\n",
                     factory ? "factory->FE" : "GOLDEN over unrecognised image");
    if (!pd_nvm_write_all(target)) {
      USBSerial.println("[PDNVM] FAIL reason=nvm_write (rerun :pd_nvm_write=golden)");
      return;
    }
  }
  uint8_t after[K1_FE_NVM_SECTORS][K1_FE_NVM_SECTOR_BYTES] = {};
  if (!pd_nvm_read(after)) {
    USBSerial.println("[PDNVM] FAIL reason=nvm_read_after");
    return;
  }
  pd_profile_print("after", after);
  const bool match = (memcmp(after, target, sizeof(after)) == 0);
  USBSerial.printf("[PDNVM] %s readback=%s profile=5V0.5A/20V3A/20V5A%s\n", match ? "PASS" : "FAIL",
                   match ? "match" : "MISMATCH",
                   (match && !already) ? " takes_effect=after_unplug_replug" : "");
}

static void k1_fe_pd_status() {
  if (!s_board) {
    USBSerial.println("[FEPD] stusb4500=not_detected");
    return;
  }
  uint8_t numb = 0;
  uint8_t pdo[12] = {};
  uint8_t rdo[4] = {};
  const bool ok = pd_read(STUSB_DPM_PDO_NUMB, &numb, 1) && pd_read(STUSB_DPM_SNK_PDO1, pdo, sizeof(pdo)) &&
                  pd_read(STUSB_RDO_STATUS, rdo, sizeof(rdo));
  if (!ok) {
    USBSerial.println("[FEPD] FAIL reason=i2c_read");
    return;
  }
  USBSerial.printf("[FEPD] sink_pdo_count=%u", (unsigned)(numb & 0x07));
  for (int i = 0; i < 3; i++) {
    const uint32_t w = (uint32_t)pdo[4 * i] | ((uint32_t)pdo[4 * i + 1] << 8) |
                       ((uint32_t)pdo[4 * i + 2] << 16) | ((uint32_t)pdo[4 * i + 3] << 24);
    USBSerial.printf(" pdo%d=%umV/%umA", i + 1, (unsigned)(((w >> 10) & 0x3FF) * 50u),
                     (unsigned)((w & 0x3FF) * 10u));
  }
  USBSerial.println();
  const uint32_t r = (uint32_t)rdo[0] | ((uint32_t)rdo[1] << 8) | ((uint32_t)rdo[2] << 16) |
                     ((uint32_t)rdo[3] << 24);
  const unsigned obj = (unsigned)((r >> 28) & 0x07);
  USBSerial.printf("[FEPD] contract=%s source_pdo=%u op_ma=%u max_ma=%u mismatch=%u input_20v_pg=%d\n",
                   obj ? "PD" : "none(typec_5V)", obj, (unsigned)(((r >> 10) & 0x3FF) * 10u),
                   (unsigned)((r & 0x3FF) * 10u), (unsigned)((r >> 26) & 0x01),
                   digitalRead(K1_FE_INPUT_20V_PG_PIN));
}

// ── Power policy ────────────────────────────────────────────────────────────
static void k1_fe_set_power(bool permit, bool led_enable) {
  // LED_ENABLE always drops before POWER_PERMIT and rises after it.
  if (!led_enable) {
    gpio_set_level((gpio_num_t)K1_FE_LED_ENABLE_PIN, 0);
  }
  gpio_set_level((gpio_num_t)K1_FE_POWER_PERMIT_PIN, permit ? 1 : 0);
  if (led_enable) {
    gpio_set_level((gpio_num_t)K1_FE_LED_ENABLE_PIN, 1);
  }
  s_permit = permit;
  s_led_enable = led_enable;
}

static void k1_fe_report_dark(uint32_t t_now) {
  USBSerial.println("[FEPWR] input=5V_only led_enable=0 permit=0 LEDs stay dark: INPUT_20V_PG is low "
                    "(no 20 V USB-C PD contract). Use a 20 V USB-C PD supply to light the LEDs.");
  s_dark_reported = true;
  s_dark_reported_at = t_now;
}

static void k1_fe_power_poll(uint32_t t_now) {
  const bool pg = digitalRead(K1_FE_INPUT_20V_PG_PIN) != 0;
  if (!pg) {
    s_pg_high_since = 0;
    if (s_permit || s_led_enable) {
      k1_fe_set_power(false, false);
      s_led_pg_a = s_led_pg_b = -1;
      USBSerial.println("[FEPWR] INPUT_20V_PG fell: led_enable=0 permit=0");
      // Strobe guard: a supply that sags under LED load would otherwise cycle
      // the whole plate on and off every ~270 ms.
      const int slot = s_pg_drop_n % K1_FE_PG_DROP_LATCH_COUNT;
      const uint32_t oldest = s_pg_drop_at[slot];
      s_pg_drop_at[slot] = t_now;
      s_pg_drop_n++;
      if (s_pg_drop_n >= K1_FE_PG_DROP_LATCH_COUNT && (t_now - oldest) <= K1_FE_PG_DROP_LATCH_WINDOW_MS) {
        s_latched_off = true;
        USBSerial.printf("[FEPWR] LATCHED OFF: 20 V input dropped %d times in %u ms while lit; LEDs stay off "
                         "until the board is unplugged and replugged. Use a stronger 20 V USB-C PD supply.\n",
                         K1_FE_PG_DROP_LATCH_COUNT, (unsigned)K1_FE_PG_DROP_LATCH_WINDOW_MS);
      }
      k1_fe_report_dark(t_now);
    } else if (!s_dark_reported || (t_now - s_dark_reported_at) >= K1_FE_DARK_REMINDER_MS) {
      k1_fe_report_dark(t_now);
    }
  } else {
    if (s_pg_high_since == 0) {
      s_pg_high_since = t_now ? t_now : 1;
    }
    if (s_latched_off) {
      // stay dark; logged once when the latch tripped
    } else if (!s_permit && (t_now - s_pg_high_since) >= K1_FE_PG_RISE_STABLE_MS) {
      k1_fe_set_power(true, false);
      s_permit_at = t_now;
    } else if (s_permit && !s_led_enable && (t_now - s_permit_at) >= K1_FE_PERMIT_TO_LED_MS) {
      k1_fe_set_power(true, true);
      s_led_enable_at = t_now;
      s_led_pg_reported = false;
      s_dark_reported = false;
      USBSerial.println("[FEPWR] input=20V permit=1 led_enable=1");
    }
  }
  if (s_led_enable && (t_now - s_led_enable_at) >= K1_FE_LED_PG_READ_MS) {
    const int a = digitalRead(K1_FE_LED_PG_A_PIN);
    const int b = digitalRead(K1_FE_LED_PG_B_PIN);
    if (!s_led_pg_reported || a != s_led_pg_a || b != s_led_pg_b) {
      USBSerial.printf("[FEPWR] LED_PG_A=%d LED_PG_B=%d%s\n", a, b,
                       (a && b) ? " banks=OK" : " banks=FAULT (eFuse off: overload, short or no 5 V LED rail)");
      s_led_pg_a = a;
      s_led_pg_b = b;
      s_led_pg_reported = true;
    }
  }
  const int fault_n = digitalRead(K1_FE_PD_FAULT_N_PIN);
  if (fault_n != s_pd_fault_n) {
    USBSerial.printf("[FEPWR] PD_FAULT_N=%d%s\n", fault_n, fault_n ? "" : " (STUSB4500 reports a fault)");
    s_pd_fault_n = fault_n;
  }
}

#else
static const char* k1_fe_gx_source_name(K1FeGxSource source) {
  switch (source) {
    case K1FeGxSource::DefaultUsb: return "default_usb";
    case K1FeGxSource::Amp1_5: return "1.5A";
    case K1FeGxSource::Amp3: return "3A";
    default: return "unqualified";
  }
}

static void k1_fe_gx_power_status_poll(uint32_t now) {
  if (s_gx_sampled && uint32_t(now - s_gx_sample_ms) < 10) return;
  s_gx_sampled = true;
  s_gx_sample_ms = now;
  const int pg = digitalRead(K1_FE_VBUS_PG_PIN);
#if defined(K1_PLATFORM_S31)
  // Gx2 did not wire CC1/CC2 sense to the S31; REV G02 reaches them through posts, but
  // this chip revision has no ADC calibration (bring-up DEF-005), so a millivolt figure
  // cannot be trusted. Feed the policy no CC: its own safe floor (POWER_PERMIT low).
  s_gx_cc1_mv = 0;
  s_gx_cc2_mv = 0;
#else
  // Discard one conversion after each channel change. This is not proof that
  // the fitted 100k source impedance meets ADC settling/error requirements.
  (void)analogReadMilliVolts(K1_FE_CC1_SENSE_PIN);
  s_gx_cc1_mv = analogReadMilliVolts(K1_FE_CC1_SENSE_PIN);
  (void)analogReadMilliVolts(K1_FE_CC2_SENSE_PIN);
  s_gx_cc2_mv = analogReadMilliVolts(K1_FE_CC2_SENSE_PIN);
#endif

  const uint32_t token = s_gx_budget_token.load(std::memory_order_acquire);
  const bool lower_frame = token != 0 && uint16_t(token) <= K1_FE_GX_LED_LOW_MA &&
      s_gx_submitted_token.load(std::memory_order_acquire) == token;
  const bool was_permit = s_gx_power.permit;
  const auto was_source = s_gx_power.observed;
  s_gx_power.update(now, pg != 0, s_gx_cc1_mv, s_gx_cc2_mv, lower_frame);
  // On upgrade set the hardware threshold before publishing a larger LED
  // allowance. On downgrade the policy waits for a reduced frame or timeout.
  if (s_gx_power.permit != was_permit)
    gpio_set_level((gpio_num_t)K1_FE_POWER_PERMIT_PIN, s_gx_power.permit ? 1 : 0);
  if (uint16_t(token) != s_gx_power.led_budget_ma) {
    const uint32_t next = (uint32_t(++s_gx_budget_generation) << 16) |
                          s_gx_power.led_budget_ma;
    s_gx_budget_token.store(next, std::memory_order_release);
  }
  s_gx_policy_seen_ms.store(now, std::memory_order_release);
  if (pg != s_vbus_pg || was_source != s_gx_power.observed ||
      was_permit != s_gx_power.permit || uint16_t(token) != s_gx_power.led_budget_ma) {
    USBSerial.printf("[FEPWR] profile=Gx pg=%d cc1_mv=%u cc2_mv=%u source=%s "
                     "permit=%d led_budget_est_ma=%u board_reserve_est_ma=400\n",
                     pg, (unsigned)s_gx_cc1_mv, (unsigned)s_gx_cc2_mv,
                     k1_fe_gx_source_name(s_gx_power.observed), s_gx_power.permit,
                     (unsigned)s_gx_power.led_budget_ma);
    s_vbus_pg = pg;
  }
}

uint32_t k1_fe_gx_power_budget_snapshot() {
#ifdef K1_EMU_FE_MIC_ONLY
  // This non-uploadable fixture has no CC/PG hardware. Replay uses an explicit
  // 3 A-source assumption; it must never be reported as a supply measurement.
  return K1_FE_GX_LED_HIGH_MA;
#else
  // Observe the publication before sampling now: opposite evaluation order
  // can read a newer cross-core timestamp and underflow into false stale.
  const uint32_t seen_ms = s_gx_policy_seen_ms.load(std::memory_order_acquire);
  const uint32_t now_ms = millis();
  if (uint32_t(now_ms - seen_ms) > 100)
    return 0;  // stale housekeeping must not retain an unrestricted LED frame
  return s_gx_budget_token.load(std::memory_order_acquire);
#endif
}

uint16_t k1_fe_gx_led_budget_ma(uint32_t token, uint32_t requested_ma) {
  return k1_fe_gx_effective_led_ma(requested_ma, uint16_t(token));
}

void k1_fe_gx_frame_submitted(uint32_t token) {
  s_gx_submitted_token.store(token, std::memory_order_release);
}
#endif  // K1_FE_BOARD_GX

// ── Audio source ────────────────────────────────────────────────────────────
static void k1_fe_source_poll(uint32_t t_now) {
  if (s_board) {
    const bool raw = digitalRead(K1_FE_JACK_DET_PIN) != 0;
    if (raw != s_jack_raw) {
      s_jack_raw = raw;
      s_jack_changed_at = t_now;
    } else if (raw != s_jack_stable && (t_now - s_jack_changed_at) >= K1_FE_JACK_STABLE_MS) {
      s_jack_stable = raw;
    }
  }
  bool want_line;
  const char *reason;
  if (s_override == K1_FE_SRC_LINE) {
    want_line = true;
    reason = "override_line";
  } else if (s_override == K1_FE_SRC_MIC) {
    want_line = false;
    reason = "override_mic";
  } else if (!s_board) {
    want_line = false;
    reason = "auto_no_fe_board";  // jack pin is not wired on non-FE units
  } else {
    want_line = s_jack_stable;
    reason = s_jack_stable ? "jack_in" : "jack_out";
  }
  if (want_line && !k1_pcm1808_clock_gate_pass()) {
    if (!s_unavailable_reported) {
      USBSerial.printf("[FEAUD] line-in requested (%s) but UNAVAILABLE: PCM1808 clock gate failed at boot; "
                       "staying on mic\n", reason);
      s_unavailable_reported = true;
    }
    want_line = false;
  } else if (!want_line) {
    s_unavailable_reported = false;
  }
  s_line_selected = want_line;
  if ((int)want_line != s_reported_source) {
    USBSerial.printf("[FEAUD] source=%s reason=%s jack=%s\n", want_line ? "line" : "mic", reason,
                     s_board ? (s_jack_stable ? "in" : "out") : "n/a");
    s_reported_source = (int)want_line;
  }
}

// ── Public ──────────────────────────────────────────────────────────────────
static void k1_fe_input(int pin) {
#ifdef K1_PLATFORM_S31
  if (pin < 0) return;  // K1_FE_PIN_NC: not wired to the S31 on Gx2
#endif
  gpio_config_t io = {};
  io.pin_bit_mask = 1ULL << pin;
  io.mode = GPIO_MODE_INPUT;
  io.pull_up_en = GPIO_PULLUP_DISABLE;     // the board carries the pull resistors
  io.pull_down_en = GPIO_PULLDOWN_DISABLE;
  io.intr_type = GPIO_INTR_DISABLE;
  gpio_config(&io);
}

static void k1_fe_output_low(int pin) {
#ifdef K1_PLATFORM_S31
  if (pin < 0) return;  // K1_FE_PIN_NC: not wired to the S31 on Gx2
#endif
  gpio_set_level((gpio_num_t)pin, 0);
  gpio_config_t io = {};
  io.pin_bit_mask = 1ULL << pin;
  io.mode = GPIO_MODE_OUTPUT;
  io.pull_up_en = GPIO_PULLUP_DISABLE;
  io.pull_down_en = GPIO_PULLDOWN_DISABLE;
  io.intr_type = GPIO_INTR_DISABLE;
  gpio_config(&io);
  gpio_set_level((gpio_num_t)pin, 0);
}

void k1_fe_board_begin() {
#ifdef K1_EMU_FE_MIC_ONLY
#ifndef K1_EMU_FIXTURE
#error "K1_EMU_FE_MIC_ONLY requires the non-uploadable replay fixture"
#endif
  // The replay supplies microphone PCM; it does not model FE peripherals.
  return;
#endif
#ifdef K1_FE_BOARD_GX
  // This explicit board profile has no STUSB4500 to probe. Keep its I2C bus
  // available for the ADC header, regardless of whether a board is plugged in.
  k1_fe_output_low(K1_FE_ADC_SHDNZ_PIN);
  k1_fe_output_low(K1_FE_POWER_PERMIT_PIN);  // low until stable 3 A CC qualification
#if defined(K1_PLATFORM_S31) && K1_S31_LED_OE_DRIVE_HIGH
  // Gx2 pulls both TXU0102 OEs DOWN (R_PWR27/R_PWR33); the S3 Gx board pulled them up.
  // Drive them high so both LED edges are enabled from boot, as on the S3 Gx board.
  k1_fe_output_low(K1_FE_LED_OE_A_PIN);
  k1_fe_output_low(K1_FE_LED_OE_B_PIN);
  gpio_set_level((gpio_num_t)K1_FE_LED_OE_A_PIN, 1);
  gpio_set_level((gpio_num_t)K1_FE_LED_OE_B_PIN, 1);
  s_s31_oe_a = s_s31_oe_b = 1;
  // Six controls: active low, 10k pull-ups on the board. Inputs only, read by
  // k1_fe_board_poll() (state changes) and fe_status.
  for (int i = 0; i < kS31CtrlCount; i++) k1_fe_input(kS31CtrlPin[i]);
#else
  k1_fe_input(K1_FE_LED_OE_A_PIN);          // external 10k pull-up enables buffer
  k1_fe_input(K1_FE_LED_OE_B_PIN);          // these are OE controls, not PG inputs
#endif
  k1_fe_input(K1_FE_CC1_SENSE_PIN);
  k1_fe_input(K1_FE_CC2_SENSE_PIN);
#if !defined(K1_PLATFORM_S31)
  analogSetPinAttenuation(K1_FE_CC1_SENSE_PIN, ADC_11db);
  analogSetPinAttenuation(K1_FE_CC2_SENSE_PIN, ADC_11db);
#endif
  k1_fe_input(K1_FE_ADC_DOUT_PIN);  // separate from PCM_DOUT; never drive the strap
  k1_fe_input(K1_FE_VBUS_PG_PIN);
  k1_fe_input(K1_FE_JACK_DET_PIN);
  k1_fe_output_low(K1_FE_HEARTBEAT_PIN);
#if defined(K1_PLATFORM_S31)
  // Gx2 does not wire I2C to the S31; never let Wire pick its own default pins.
  s_i2c_ready = (K1_FE_I2C_SDA_PIN >= 0 && K1_FE_I2C_SCL_PIN >= 0)
                    ? Wire.begin(K1_FE_I2C_SDA_PIN, K1_FE_I2C_SCL_PIN, 100000) : false;
#else
  s_i2c_ready = Wire.begin(K1_FE_I2C_SDA_PIN, K1_FE_I2C_SCL_PIN, 100000);
#endif
  s_board = true;
  s_jack_raw = s_jack_stable = digitalRead(K1_FE_JACK_DET_PIN) != 0;
  USBSerial.printf("[FEBOARD] profile=Gx i2c=%s sda=%d scl=%d external_adc=held_shutdown\n",
                   s_i2c_ready ? "ready" : "FAIL", K1_FE_I2C_SDA_PIN, K1_FE_I2C_SCL_PIN);
  k1_fe_gx_power_status_poll(millis());
  k1_fe_source_poll(millis());
#else
  s_board = false;
#if defined(K1_S31_ZERO_BENCH_EDGE_V1)
  // Bare S31-Zero: no STUSB4500, and the legacy PD pins (GPIO41/42) are not S31 edge
  // pads (GPIO41 does not exist on the S31). Never start I2C; report the board absent.
  if (false) {
#else
  if (Wire.begin(K1_FE_PD_SDA_PIN, K1_FE_PD_SCL_PIN, 100000)) {
#endif
    for (int attempt = 0; attempt < 3 && !s_board; attempt++) {
      Wire.beginTransmission((uint8_t)K1_FE_STUSB4500_ADDR);
      s_board = (Wire.endTransmission() == 0);
      if (!s_board) {
        delay(10);
      }
    }
  }
  if (!s_board) {
    Wire.end();
    USBSerial.println("[FEBOARD] stusb4500=absent fe_board=0 outputs=passive (LED_ENABLE/POWER_PERMIT/heartbeat "
                      "not driven) jack=ignored source=mic");
    k1_fe_source_poll(millis());
    return;
  }
  (void)pd_read(STUSB_DEVICE_ID, &s_device_id, 1);
  USBSerial.printf("[FEBOARD] stusb4500=present addr=0x%02X device_id=0x%02X fe_board=1\n",
                   (unsigned)K1_FE_STUSB4500_ADDR, (unsigned)s_device_id);
  k1_fe_input(K1_FE_LED_PG_A_PIN);
  k1_fe_input(K1_FE_LED_PG_B_PIN);
  k1_fe_input(K1_FE_INPUT_20V_PG_PIN);
  k1_fe_input(K1_FE_PD_FAULT_N_PIN);
  k1_fe_input(K1_FE_JACK_DET_PIN);
  k1_fe_output_low(K1_FE_LED_ENABLE_PIN);
  k1_fe_output_low(K1_FE_POWER_PERMIT_PIN);
  k1_fe_output_low(K1_FE_HEARTBEAT_PIN);
  s_permit = false;
  s_led_enable = false;

  // Jack state at boot: settle before the first hop so a plugged cable starts on line-in.
  s_jack_raw = s_jack_stable = digitalRead(K1_FE_JACK_DET_PIN) != 0;

  // Boot power: if 20 V is already stable, light the rails now so the intro is visible.
  bool pg_stable = true;
  for (uint32_t i = 0; i < K1_FE_PG_RISE_STABLE_MS / 10u && pg_stable; i++) {
    pg_stable = digitalRead(K1_FE_INPUT_20V_PG_PIN) != 0;
    delay(10);
  }
  const uint32_t t_now = millis();
  if (pg_stable) {
    k1_fe_set_power(true, false);
    delay(K1_FE_PERMIT_TO_LED_MS);
    k1_fe_set_power(true, true);
    s_pg_high_since = t_now ? t_now : 1;
    s_permit_at = t_now;
    s_led_enable_at = millis();
    s_led_pg_reported = false;
    USBSerial.println("[FEPWR] input=20V permit=1 led_enable=1");
  }
  k1_fe_power_poll(millis());
  k1_fe_source_poll(millis());
  k1_fe_pd_status();
#endif  // K1_FE_BOARD_GX
}

void k1_fe_board_poll(uint32_t t_now_ms) {
  if (s_board) {
#ifdef K1_FE_BOARD_GX
    k1_fe_gx_power_status_poll(t_now_ms);
#ifdef K1_PLATFORM_S31
    k1_fe_s31_controls_poll(false);
#endif
#else
    k1_fe_power_poll(t_now_ms);
#endif
  }
  k1_fe_source_poll(t_now_ms);
}

void k1_fe_heartbeat_tick(int64_t now_us) {
  static int64_t last_us = 0;
  static int level = 0;
  if (!s_board) {
    return;
  }
#ifdef K1_PLATFORM_S31
  if (K1_FE_HEARTBEAT_PIN < 0) return;  // Gx2 has no HEARTBEAT net
#endif
  if (now_us - last_us >= K1_FE_HEARTBEAT_HALF_US) {
    last_us = now_us;
    level ^= 1;
    gpio_set_level((gpio_num_t)K1_FE_HEARTBEAT_PIN, level);
  }
}

bool k1_fe_audio_line_hop_begin(bool hold_mic) {
  if (hold_mic && s_line_selected) {
    if (!s_cal_hold_reported) {
      USBSerial.println("[FEAUD] noise calibration running: holding the mic until it finishes");
      s_cal_hold_reported = true;
    }
    s_line_active = false;
    return false;
  }
  s_cal_hold_reported = false;
  s_line_active = s_line_selected;
  return s_line_active;
}

bool k1_fe_audio_line_active() { return s_line_active; }

float k1_fe_line_env_floor = K1_FE_LINE_ENV_FLOOR_DEFAULT;
bool k1_fe_line_hpf = (K1_FE_LINE_HPF_DEFAULT != 0);
bool k1_fe_line_abs_floor = (K1_FE_LINE_ABS_FLOOR_DEFAULT != 0);
// Defaults = the AFE2-S7 settings tested on the G02 board, 5 Dec 2026 (render traces, three tracks x
// 0/-10/-20 dB: docs/forensics/runtime-evidence/20261205-line-in-afe2-s7/). :line_cfg=<key>,0 restores the old line path.
bool k1_fe_line_fullres = (K1_FE_LINE_S7_DEFAULT != 0);
bool k1_fe_line_afe = (K1_FE_LINE_S7_DEFAULT != 0);
bool k1_fe_line_meter_sil = (K1_FE_LINE_S7_DEFAULT != 0);
bool k1_fe_line_tel = false;
// Tension (2) by default with the S7 front end: Captain's pick 5 Dec 2026 ("Flip it, all waveform modes"),
// G02 render traces (evidence README: tens_tel; Loreen 0 / -20 dB: section r +0.84 / +0.79, breakdown held at the edges,
// the return released toward the middle).
uint8_t k1_fe_line_level = (K1_FE_LINE_S7_DEFAULT != 0) ? 2 : 0;
float k1_fe_line_nf = (K1_FE_LINE_S7_DEFAULT != 0) ? 0.5f : 0.0f;

static void k1_fe_line_cfg_status() {
  USBSerial.printf("[FELINECFG] fullres=%d afe=%d sil=%d tel=%d level=%d amin=%.1f sil_in=%.1f sil_out=%.1f k=%.4f "
                   "nf=%.2f (levels: counts rms at unity trim, nf canonical counts; RAM only, reboot returns the build defaults)\n",
                   k1_fe_line_fullres ? 1 : 0, k1_fe_line_afe ? 1 : 0, k1_fe_line_meter_sil ? 1 : 0,
                   k1_fe_line_tel ? 1 : 0, (int)k1_fe_line_level, (double)sqrtf(k1_afe2_line_anchor_min),
                   (double)sqrtf(k1_afe2_line_sil_enter), (double)sqrtf(k1_afe2_line_sil_exit),
                   (double)k1_afe2_line_spec_k, (double)k1_fe_line_nf);
}

static void k1_fe_status() {
#ifdef K1_FE_BOARD_GX
  USBSerial.printf("[FESTATUS] profile=Gx fe_board=%d i2c_ready=%d vbus_protected_pg=%d "
                   "power_permit=%d source=%s led_budget_est_ma=%u "
                   "cc1_mv=%u cc2_mv=%u oe_a=external_pullup oe_b=external_pullup adc_shdnz=%d\n",
                   s_board ? 1 : 0, s_i2c_ready ? 1 : 0,
                   s_board ? digitalRead(K1_FE_VBUS_PG_PIN) : -1,
                   s_gx_power.permit, k1_fe_gx_source_name(s_gx_power.observed),
                   (unsigned)s_gx_power.led_budget_ma,
                   (unsigned)s_gx_cc1_mv, (unsigned)s_gx_cc2_mv,
                   s_board ? digitalRead(K1_FE_ADC_SHDNZ_PIN) : -1);
#ifdef K1_PLATFORM_S31
  USBSerial.printf("[FESTATUS] s31 oe_a_driven=%d oe_b_driven=%d (1 = LED edge enabled)\n",
                   s_s31_oe_a, s_s31_oe_b);
  if (s_board) k1_fe_s31_controls_poll(true);
#endif
#else
  USBSerial.printf("[FESTATUS] fe_board=%d stusb4500=%s permit=%d led_enable=%d input_20v_pg=%d "
                   "led_pg_a=%d led_pg_b=%d pd_fault_n=%d\n",
                   s_board ? 1 : 0, s_board ? "present" : "absent", s_permit ? 1 : 0, s_led_enable ? 1 : 0,
                   s_board ? digitalRead(K1_FE_INPUT_20V_PG_PIN) : -1,
                   s_board ? digitalRead(K1_FE_LED_PG_A_PIN) : -1,
                   s_board ? digitalRead(K1_FE_LED_PG_B_PIN) : -1,
                   s_board ? digitalRead(K1_FE_PD_FAULT_N_PIN) : -1);
#endif
  USBSerial.printf("[FESTATUS] source=%s override=%s jack=%s pcm1808_gate=%s line_floor=%.2f line_hpf=%d "
                   "line_abs_floor=%d\n",
                   s_line_active ? "line" : "mic",
                   s_override == K1_FE_SRC_LINE ? "line" : s_override == K1_FE_SRC_MIC ? "mic" : "auto",
                   s_board ? (s_jack_stable ? "in" : "out") : "n/a",
                   k1_pcm1808_clock_gate_pass() ? "PASS" : "FAIL", (double)k1_fe_line_env_floor,
                   k1_fe_line_hpf ? 1 : 0, k1_fe_line_abs_floor ? 1 : 0);
  k1_fe_line_cfg_status();
#ifndef K1_FE_BOARD_GX
  if (s_latched_off) {
    USBSerial.println("[FESTATUS] power=LATCHED_OFF (20 V input unstable; replug to retry)");
  }
#endif
  if (k1_pcm1808_clock_gate_pass()) {
    k1_pcm1808_print_telemetry();  // line-in stats since the last print (on demand only)
  }
}

bool k1_fe_board_dispatch(const char *command_type, char *command_data) {
#ifdef K1_FE_S31_WS2812_V1
  if (k1fc::dispatch(command_type, command_data)) return true;
#endif
  if (strcmp(command_type, "fe_status") == 0) {
    k1_fe_status();
    return true;
  }
#ifdef K1_FE_BOARD_GX
  if (strcmp(command_type, "pd_status") == 0 || strcmp(command_type, "pd_nvm_write") == 0) {
    USBSerial.println("[FEPD] unavailable: K1-FE-Gx has no STUSB4500; protected VBUS is 5 V");
    return true;
  }
#else
  if (strcmp(command_type, "pd_status") == 0) {
    k1_fe_pd_status();
    return true;
  }
  if (strcmp(command_type, "pd_nvm_write") == 0) {
    if (command_data[0] != 0 && strcmp(command_data, "golden") != 0) {
      USBSerial.println("[PDNVM] usage: pd_nvm_write  |  pd_nvm_write=golden (recovery)");
      return true;
    }
    k1_fe_pd_nvm_write(strcmp(command_data, "golden") == 0);
    return true;
  }
#endif
  if (strcmp(command_type, "line_floor") == 0) {
    char *end = nullptr;
    const long pct = strtol(command_data, &end, 10);
    if (end == command_data || *end != 0 || pct < 0 || pct > 95) {
      USBSerial.println("[FELINE] usage: line_floor=<0..95> (percent of the 2 s line peak follower; 0 = no floor)");
      return true;
    }
    k1_fe_line_env_floor = (float)pct / 100.0f;
    USBSerial.printf("[FELINE] line_floor=%.2f (RAM only; reboot returns %.2f)\n",
                     (double)k1_fe_line_env_floor, (double)K1_FE_LINE_ENV_FLOOR_DEFAULT);
    return true;
  }
  if (strcmp(command_type, "line_hpf") == 0 || strcmp(command_type, "line_abs_floor") == 0) {
    const bool hpf = command_type[5] == 'h';
    if ((command_data[0] != '0' && command_data[0] != '1') || command_data[1] != 0) {
      USBSerial.printf("[FELINE] usage: %s=0|1\n", command_type);
      return true;
    }
    (hpf ? k1_fe_line_hpf : k1_fe_line_abs_floor) = command_data[0] == '1';
    USBSerial.printf("[FELINE] %s=%d (RAM only; reboot returns %d)\n", command_type,
                     (hpf ? k1_fe_line_hpf : k1_fe_line_abs_floor) ? 1 : 0,
                     hpf ? K1_FE_LINE_HPF_DEFAULT : K1_FE_LINE_ABS_FLOOR_DEFAULT);
    return true;
  }
  if (strcmp(command_type, "line_cfg") == 0) {
    char key[12] = {0};
    const char *comma = strchr(command_data, ',');
    const size_t klen = comma ? (size_t)(comma - command_data) : strlen(command_data);
    if (klen == 0 || klen >= sizeof(key)) {
      USBSerial.println("[FELINECFG] usage: line_cfg=status | fullres,0|1 | afe,0|1 | sil,0|1 | tel,0|1 | level,0|1|2 | "
                        "amin,<rms> | sil_in,<rms> | sil_out,<rms> | k,<value> | nf,<counts>");
      return true;
    }
    memcpy(key, command_data, klen);
    if (strcmp(key, "status") == 0) {
      k1_fe_line_cfg_status();
      return true;
    }
    char *end = nullptr;
    const float v = comma ? strtof(comma + 1, &end) : 0.0f;
    if (!comma || end == comma + 1 || *end != 0 || !(v >= 0.0f) || v > 32767.0f) {
      USBSerial.printf("[FELINECFG] bad value for %s\n", key);
      return true;
    }
    bool *flag = strcmp(key, "fullres") == 0 ? &k1_fe_line_fullres
               : strcmp(key, "afe") == 0     ? &k1_fe_line_afe
               : strcmp(key, "sil") == 0     ? &k1_fe_line_meter_sil
               : strcmp(key, "tel") == 0     ? &k1_fe_line_tel
                                             : nullptr;
    if (strcmp(key, "level") == 0) {
      if (v != 0.0f && v != 1.0f && v != 2.0f) {
        USBSerial.println("[FELINECFG] level takes 0, 1 or 2");
        return true;
      }
      k1_fe_line_level = (uint8_t)v;
    } else if (flag != nullptr) {
      if (v != 0.0f && v != 1.0f) {
        USBSerial.printf("[FELINECFG] %s takes 0 or 1\n", key);
        return true;
      }
      *flag = (v == 1.0f);
    } else if (strcmp(key, "amin") == 0 && v > 0.0f) {
      k1_afe2_line_anchor_min = v * v;
    } else if (strcmp(key, "sil_in") == 0 && v > 0.0f) {
      k1_afe2_line_sil_enter = v * v;
    } else if (strcmp(key, "sil_out") == 0 && v > 0.0f) {
      k1_afe2_line_sil_exit = v * v;
    } else if (strcmp(key, "nf") == 0) {
      k1_fe_line_nf = v;
    } else if (strcmp(key, "k") == 0 && v > 0.0f) {
      k1_afe2_line_spec_k = v;
    } else {
      USBSerial.printf("[FELINECFG] unknown key or zero value: %s\n", key);
      return true;
    }
    k1_fe_line_cfg_status();
    return true;
  }
  if (strcmp(command_type, "audio_src") == 0) {
    if (strcmp(command_data, "auto") == 0) {
      s_override = K1_FE_SRC_AUTO;
    } else if (strcmp(command_data, "mic") == 0) {
      s_override = K1_FE_SRC_MIC;
    } else if (strcmp(command_data, "line") == 0) {
      s_override = K1_FE_SRC_LINE;
    } else {
      USBSerial.println("[FEAUD] usage: audio_src=auto|mic|line");
      return true;
    }
    USBSerial.printf("[FEAUD] override=%s (RAM only; reboot returns to auto)\n", command_data);
    k1_fe_source_poll(millis());
    return true;
  }
#if defined(K1_PLATFORM_S31) && defined(K1_FE_BOARD_GX)
  if (strcmp(command_type, "fe_oe") == 0) {
    // Bench check of the two LED level-shifter enables (RAM only; boot drives both high).
    const bool on = command_data[1] == '1';
    if ((command_data[0] != 'a' && command_data[0] != 'b') || (command_data[1] != '0' && !on) ||
        command_data[2] != 0) {
      USBSerial.println("[FEOE] usage: fe_oe=a1|a0|b1|b0 (a = north/primary, b = south/secondary)");
      return true;
    }
    const bool a = command_data[0] == 'a';
    gpio_set_level((gpio_num_t)(a ? K1_FE_LED_OE_A_PIN : K1_FE_LED_OE_B_PIN), on ? 1 : 0);
    (a ? s_s31_oe_a : s_s31_oe_b) = on ? 1 : 0;
    USBSerial.printf("[FEOE] oe_a=%d oe_b=%d (RAM only; reboot drives both high)\n", s_s31_oe_a, s_s31_oe_b);
    return true;
  }
#endif
  return false;
}

#endif  // K1_FE_BOARD_V1
