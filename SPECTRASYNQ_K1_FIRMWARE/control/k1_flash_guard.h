#pragma once
// k1_flash_guard.h — park the render task around a LittleFS write (24 Nov 2026, deep analysis N1).
//
// lock_leds()/unlock_leds() live in globals.h, which host-tested sources such as
// control/k1_effect_queue.cpp do not include. This header gives those sources the same guard
// through two out-of-line functions (defined in control/k1_flash_guard.cpp on the device) and turns
// into nothing on the host, where there is no render task and no flash.
//
// Not re-entrant, like lock_leds(): never open a guard while another guard or a
// lock_leds()/unlock_leds() pair is open (the inner unlock would release the outer one).

#if defined(ESP_PLATFORM)
void k1_flash_write_begin();  // lock_leds(): halt the render task and wait for a fresh park
void k1_flash_write_end();    // unlock_leds()
#else
inline void k1_flash_write_begin() {}
inline void k1_flash_write_end() {}
#endif

class K1FlashWriteGuard {
 public:
  K1FlashWriteGuard() { k1_flash_write_begin(); }
  ~K1FlashWriteGuard() { k1_flash_write_end(); }
  K1FlashWriteGuard(const K1FlashWriteGuard&) = delete;
  K1FlashWriteGuard& operator=(const K1FlashWriteGuard&) = delete;
};
