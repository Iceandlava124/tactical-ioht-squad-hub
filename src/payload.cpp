#include "payload.h"

void payload_serialize_le(const TelemetryPayload& src, uint8_t* out, size_t len) {
    if (out == nullptr || len < sizeof(TelemetryPayload)) {
        return;
    }
    // Struct is packed and the ESP32 is little-endian; copying bytes directly
    // yields the required LE layout. Multi-byte fields are written explicitly
    // below so the endianness contract is unambiguous even if ported.
    out[0] = static_cast<uint8_t>(src.soldier_id & 0xFF);
    out[1] = static_cast<uint8_t>((src.soldier_id >> 8) & 0xFF);
    out[2] = static_cast<uint8_t>(src.timestamp & 0xFF);
    out[3] = static_cast<uint8_t>((src.timestamp >> 8) & 0xFF);
    out[4] = static_cast<uint8_t>((src.timestamp >> 16) & 0xFF);
    out[5] = static_cast<uint8_t>((src.timestamp >> 24) & 0xFF);
    out[6] = src.hr_bpm;
    out[7] = src.spo2_pct;
    out[8] = src.battery_pct;
    out[9] = src.alert_flag;
}
