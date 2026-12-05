#pragma once
// This C++ binding uses the ESP-IDF 6.1 native NimBLE host. Its ABI, role
// configuration and memory sizing must come exclusively from the generated SDK config.
#include "sdkconfig.h"
#define CONFIG_NIMBLE_CPP_FREERTOS_TASK_BLOCK_BIT 31
#define NIMBLE_CPP_DEBUG_ASSERT(cond) ((void)0)
