#pragma once

#include <stdint.h>

// Persistent 32-bit AEAD sequence counter abstraction.
// Implemented once in main.cpp/comms_adapter.cpp for ESP-IDF NVS.
uint32_t sequence_next(uint16_t soldier_id);
