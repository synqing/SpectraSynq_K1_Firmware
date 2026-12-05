// SPDX-License-Identifier: Apache-2.0
// Copyright 2025-2026 SpectraSynq
//
// k1_fe_dashboard_fe.h - firmware binding of the Tab5 Dashboard v1 receiver (G02 FE image
// k1_fe_s31_ws2812_enc8, -DK1_FE_DASHBOARD_V1). Protocol logic: k1_fe_dashboard_v1.h.
//
// Threads: the NimBLE host task calls k1_fe_dash_on_notify(); the radio task (ble_remoted, core 0, idle priority)
// calls link_up/link_down and k1_fe_dash_tx_drain(); the Arduino main loop calls
// k1_fe_dash_poll(), which owns the session and every FE read and write (the same context as the
// G02 physical controls). Work carries the link generation; stale work is dropped.
//
// WARNING (merged 6 Dec 2026 on the Captain's order, with known BLE issues): the Tab5's reply to a
// K1 write goes missing about 4 times per 30 min; the K1 drops and re-forms the link in 3-10 s and
// a knob turn made in that gap is lost. The cause is not established. Read
// docs/forensics/runtime-evidence/20261205-g02-ble-midi-receiver/KNOWN-BLE-ISSUES.md before
// relying on the Tab5 link or changing this receiver.
#pragma once

#include <stddef.h>
#include <stdint.h>

// setup(): checks the FE build's mode catalogue, palette count and ladders against the contract.
// false = this build cannot serve Dashboard v1; the caller must not start the radio.
bool k1_fe_dash_init();

// Radio side.
void k1_fe_dash_link_up(uint32_t generation, bool offer_effects, bool offer_performance = false);  // admitted + subscribed; offer = Effects identity
void k1_fe_dash_link_down(uint32_t generation);  // disconnect / connect failure
void k1_fe_dash_on_notify(const uint8_t* data, size_t len, uint32_t generation);
typedef bool (*K1FeDashWriteFn)(void* ctx, const uint8_t* bytes, size_t len);
// Writes queued records for `generation` in order, one ATT write each. Returns records written.
unsigned k1_fe_dash_tx_drain(uint32_t generation, K1FeDashWriteFn write, void* ctx);

// The radio worker's wake-up (called from the main loop after records are queued).
void k1_fe_dash_set_wake(void (*wake)());

// Main loop.
void k1_fe_dash_poll(uint32_t now_ms);
void k1_fe_dash_loop_reset();  // :deck_proof=loop_reset

// Serial (:dial_status): DASH_STATUS / DASH_COUNTERS lines.
void k1_fe_dash_status();
