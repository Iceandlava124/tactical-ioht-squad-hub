// -----------------------------------------------------------------------------
// comms_adapter.cpp — Integration hook implementation
// -----------------------------------------------------------------------------
// Bridges payload.h -> AES-128-GCM -> the shared Wi-Fi/MQTT link layer.
//
// Contract:
//   1. payload is exactly 10 bytes, in src/payload.h LE layout.
//   2. sequence_next(soldier_id) returns a persistent 32-bit counter.
//   3. encrypt_frame() builds the 32-byte frame: 6-byte header, 10-byte CT,
//      16-byte GCM tag.
//   4. send_encrypted_packet() retains link framing and ACK responsibility.
// -----------------------------------------------------------------------------

#include <stdint.h>
#include <stddef.h>

#include "payload.h"
#include "sequence_counter.h"
#include "../lora_aead.h"

extern bool send_encrypted_packet(const uint8_t* buf, size_t len, bool is_priority);

void encrypt_and_send(uint16_t soldier_id, const uint8_t* payload, size_t len,
                      bool is_priority) {
    if (payload == nullptr || len != LORA_PLAINTEXT_LEN) {
        return;
    }

    uint32_t seq = sequence_next(soldier_id);
    uint8_t frame[LORA_FRAME_LEN];

    if (encrypt_frame(soldier_id, seq, payload, frame) != 0) {
        return;
    }

    send_encrypted_packet(frame, sizeof(frame), is_priority);
}
