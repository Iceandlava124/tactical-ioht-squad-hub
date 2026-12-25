/*
 * lora_aead.h - Lightweight authenticated encryption for telemetry frames
 *
 * Historical filename: Layer 3 is now Wi-Fi/MQTT, but the 32-byte AEAD frame
 * and these symbols remain the shared Layer 2 contract.
 * Target: ESP32 soldier node (ESP-IDF, mbedtls)
 *
 * Wire frame (32 bytes, all integer fields little-endian):
 *   [0..1]   soldier_id   uint16 LE   (cleartext, covered by AAD)
 *   [2..5]   seq_num      uint32 LE   (cleartext, covered by AAD)
 *   [6..15]  ciphertext   10 bytes    (AES-128-GCM encrypted vitals)
 *   [16..31] gcm_tag      16 bytes    (AES-128-GCM authentication tag)
 *
 * Nonce (12 bytes, deterministic, constructed from the cleartext header):
 *   [0..1] soldier_id (LE) | [2..5] seq_num (LE) | [6..11] six zero bytes
 *
 * AAD (6 bytes): bytes [0..5] of the frame (soldier_id || seq_num). Any change
 * to the header breaks authentication, so the header cannot be spoofed.
 *
 * CRITICAL: the nonce MUST be unique for every (key, plaintext) pair. Because
 * it is derived from soldier_id + seq_num, the caller MUST increment seq_num
 * for every transmission and MUST NEVER reuse a seq_num with the same PSK.
 * Reusing a nonce with GCM leaks the XOR of the two plaintexts and enables
 * tag forgery. Rotate the PSK if the counter ever risks exhaustion.
 *
 * Vitals plaintext (10 bytes) — identical to src/payload.h TelemetryPayload,
 * so payload_serialize_le() output can be passed straight to encrypt_frame():
 *   [0..1] soldier_id   uint16 LE
 *   [2..5] timestamp    uint32 LE (uptime seconds)
 *   [6]    hr_bpm       uint8
 *   [7]    spo2_pct     uint8
 *   [8]    battery_pct  uint8
 *   [9]    alert_flag   uint8 (0=NORMAL, 1=WARNING, 2=CRITICAL)
 */
#ifndef LORA_AEAD_H
#define LORA_AEAD_H

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

#define LORA_FRAME_LEN       (32u)
#define LORA_PLAINTEXT_LEN   (10u)
#define LORA_TAG_LEN         (16u)
#define LORA_NONCE_LEN       (12u)
#define LORA_AAD_LEN         (6u)
#define LORA_KEY_LEN         (16u)

/* Offsets into the 32-byte frame. */
#define LORA_OFF_SOLDIER_ID  (0u)
#define LORA_OFF_SEQ_NUM     (2u)
#define LORA_OFF_CIPHERTEXT  (6u)
#define LORA_OFF_TAG         (16u)

/**
 * Encrypt a 10-byte vitals payload into a 32-byte wire frame.
 *
 * @param soldier_id   Node identifier (0..65535); must match plaintext[0..1].
 * @param seq_num      Monotonic counter; must be unique per (key, soldier_id).
 * @param plaintext    10-byte vitals payload (TelemetryPayload LE layout).
 * @param key          16-byte pre-shared AES-128 key.
 * @param out_frame    32-byte output buffer; receives the complete frame.
 *
 * @return 0 on success, negative mbedtls error code on failure.
 */
int lora_encrypt_frame(uint16_t soldier_id,
                       uint32_t seq_num,
                       const uint8_t plaintext[LORA_PLAINTEXT_LEN],
                       const uint8_t key[LORA_KEY_LEN],
                       uint8_t out_frame[LORA_FRAME_LEN]);

/* Convenience wrapper using the globally configured PSK (see lora_aead_set_key). */
int encrypt_frame(uint16_t soldier_id,
                  uint32_t seq_num,
                  const uint8_t plaintext[LORA_PLAINTEXT_LEN],
                  uint8_t out_frame[LORA_FRAME_LEN]);

/**
 * Set the process-wide pre-shared key (call once at boot). Copies the key.
 * @return 0 on success, -1 if key is NULL.
 */
int lora_aead_set_key(const uint8_t key[LORA_KEY_LEN]);

#ifdef __cplusplus
}
#endif

#endif /* LORA_AEAD_H */
