#pragma once
// -----------------------------------------------------------------------------
// payload.h — Shared 10-byte, packed, little-endian telemetry payload
// -----------------------------------------------------------------------------
// Wire layout (.offset = byte index):
//   [0..1] uint16_t soldier_id   (LE)
//   [2..5] uint32_t timestamp    (LE, uptime seconds)
//   [6]    uint8_t  hr_bpm
//   [7]    uint8_t  spo2_pct
//   [8]    uint8_t  battery_pct
//   [9]    uint8_t  alert_flag   (0=NORMAL, 1=WARNING, 2=CRITICAL)
// -----------------------------------------------------------------------------

#include <stdint.h>
#include <stddef.h>

// Alert levels carried in alert_flag.
enum AlertFlag : uint8_t {
    ALERT_NORMAL   = 0,
    ALERT_WARNING  = 1,
    ALERT_CRITICAL = 2,
};

#pragma pack(push, 1)
struct TelemetryPayload {
    uint16_t soldier_id;   // offset 0
    uint32_t timestamp;    // offset 2 (uptime, seconds)
    uint8_t  hr_bpm;       // offset 6
    uint8_t  spo2_pct;     // offset 7
    uint8_t  battery_pct;  // offset 8
    uint8_t  alert_flag;   // offset 9
};
#pragma pack(pop)

static_assert(sizeof(TelemetryPayload) == 10, "TelemetryPayload must be 10 bytes");
static_assert(offsetof(TelemetryPayload, soldier_id)  == 0, "soldier_id offset");
static_assert(offsetof(TelemetryPayload, timestamp)   == 2, "timestamp offset");
static_assert(offsetof(TelemetryPayload, hr_bpm)      == 6, "hr_bpm offset");
static_assert(offsetof(TelemetryPayload, spo2_pct)    == 7, "spo2_pct offset");
static_assert(offsetof(TelemetryPayload, battery_pct) == 8, "battery_pct offset");
static_assert(offsetof(TelemetryPayload, alert_flag)  == 9, "alert_flag offset");

// ESP32 (Xtensa) is little-endian, so in-memory fields are already LE. The
// function below makes the intent explicit and keeps the code portable.
// It serialises a TelemetryPayload into `out` (which must hold >= 10 bytes).
void payload_serialize_le(const TelemetryPayload& src, uint8_t* out, size_t len);

// Integration hook implemented by the comms/security module (Wi-Fi/MQTT).
// `is_priority` == true forces an immediate, low-latency transmission.
void encrypt_and_send(uint16_t soldier_id, const uint8_t* payload, size_t len,
                      bool is_priority);
