#include "sequence_counter.h"

#ifdef ARDUINO_ARCH_ESP32
#include <nvs_flash.h>
#include <nvs.h>
#include <esp_err.h>
#endif

#include <limits.h>
#include <string.h>

namespace {
uint32_t s_sequence = 0;
bool s_initialized = false;

#ifdef ARDUINO_ARCH_ESP32
constexpr const char* kNamespace = "tactical_ioht";
constexpr const char* kKey = "aead_seq";

bool nvs_init_once() {
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        nvs_flash_erase();
        err = nvs_flash_init();
    }
    return err == ESP_OK;
}
#endif

uint32_t load_sequence() {
#ifdef ARDUINO_ARCH_ESP32
    nvs_handle_t handle;
    uint32_t value = 0;
    if (nvs_init_once() && nvs_open(kNamespace, NVS_READWRITE, &handle) == ESP_OK) {
        nvs_get_u32(handle, kKey, &value);
        nvs_close(handle);
    }
    return value;
#else
    return 0;
#endif
}

bool persist_sequence(uint32_t value) {
#ifdef ARDUINO_ARCH_ESP32
    nvs_handle_t handle;
    if (nvs_open(kNamespace, NVS_READWRITE, &handle) != ESP_OK) {
        return false;
    }
    esp_err_t err = nvs_set_u32(handle, kKey, value);
    if (err == ESP_OK) err = nvs_commit(handle);
    nvs_close(handle);
    return err == ESP_OK;
#else
    (void)value;
    return true;
#endif
}
}

uint32_t sequence_next(uint16_t soldier_id) {
    (void)soldier_id;

    if (!s_initialized) {
        s_sequence = load_sequence();
        s_initialized = true;
    }

    // Never reuse a 32-bit sequence/nonce. A node with a full counter must
    // not transmit until the PSK and counter are rotated/reprovisioned.
    if (s_sequence == UINT32_MAX) {
        return UINT32_MAX;
    }

    uint32_t next = s_sequence + 1u;
    if (!persist_sequence(next)) {
        // Fail closed: do not transmit with an unpersisted sequence.
        return UINT32_MAX;
    }
    s_sequence = next;
    return next;
}
