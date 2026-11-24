// k1_flash_guard.cpp — device side of k1_flash_guard.h (24 Nov 2026, deep analysis N1).
#include "k1_flash_guard.h"

#if defined(ESP_PLATFORM)
#include "globals.h"  // lock_leds() / unlock_leds()

void k1_flash_write_begin() { lock_leds(); }
void k1_flash_write_end() { unlock_leds(); }
#endif
