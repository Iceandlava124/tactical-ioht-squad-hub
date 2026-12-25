/*
 * lora_aead.c - AES-128-GCM authenticated encryption for telemetry frames
 *
 * The file/function names are historical (Layer 3 is now Wi-Fi/MQTT); the
 * frame format and crypto are transport-independent and unchanged.
 * Target: ESP32 (ESP-IDF) using mbedtls.
 *
 * Lightweight / low-footprint notes:
 *   - No heap allocation: all buffers live on the stack.
 *   - One mbedtls_gcm_context per encryption, setup/free per frame.
 *   - AES-128 only (16-byte key, 16-byte tag), no RSA / ECDH.
 *   - Deterministic 12-byte nonce derived from the cleartext header, so no
 *     RNG is required on the constrained node (but seq_num MUST be unique).
 *
 * Build (ESP-IDF component CMakeLists.txt):
 *   idf_component_register(SRCS "lora_aead.c"
 *                          INCLUDE_DIRS "."
 *                          REQUIRES mbedtls)
 */
#include "lora_aead.h"

#include <string.h>
#include "mbedtls/gcm.h"

/* Process-wide PSK. Provision securely (eFuse / NVS encrypted partition) at boot. */
static uint8_t s_psk[LORA_KEY_LEN];
static int     s_psk_set = 0;

static void put_u16le(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
}

static void put_u32le(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
    p[2] = (uint8_t)((v >> 16) & 0xFFu);
    p[3] = (uint8_t)((v >> 24) & 0xFFu);
}

int lora_aead_set_key(const uint8_t key[LORA_KEY_LEN])
{
    if (key == NULL) {
        return -1;
    }
    memcpy(s_psk, key, LORA_KEY_LEN);
    s_psk_set = 1;
    return 0;
}

int lora_encrypt_frame(uint16_t soldier_id,
                       uint32_t seq_num,
                       const uint8_t plaintext[LORA_PLAINTEXT_LEN],
                       const uint8_t key[LORA_KEY_LEN],
                       uint8_t out_frame[LORA_FRAME_LEN])
{
    mbedtls_gcm_context gcm;
    uint8_t nonce[LORA_NONCE_LEN];
    uint8_t aad[LORA_AAD_LEN];
    int ret;

    if (key == NULL || plaintext == NULL || out_frame == NULL) {
        return -1;
    }

    /* Build the cleartext header (also used as AAD): [0..1]=id, [2..5]=seq. */
    put_u16le(aad + 0, soldier_id);
    put_u32le(aad + 2, seq_num);

    /* Build the deterministic nonce: soldier_id(2) || seq_num(4) || 0*6. */
    memcpy(nonce, aad, LORA_AAD_LEN);           /* nonce[0..5] = header */
    memset(nonce + LORA_AAD_LEN, 0, LORA_NONCE_LEN - LORA_AAD_LEN); /* nonce[6..11] = 0 */

    mbedtls_gcm_init(&gcm);

    ret = mbedtls_gcm_setkey(&gcm, MBEDTLS_CIPHER_ID_AES, key, LORA_KEY_LEN * 8);
    if (ret != 0) {
        goto cleanup;
    }

    ret = mbedtls_gcm_crypt_and_tag(&gcm,
                                    MBEDTLS_GCM_ENCRYPT,
                                    LORA_PLAINTEXT_LEN,
                                    nonce, LORA_NONCE_LEN,
                                    aad, LORA_AAD_LEN,
                                    plaintext,
                                    out_frame + LORA_OFF_CIPHERTEXT,
                                    LORA_TAG_LEN,
                                    out_frame + LORA_OFF_TAG);
    if (ret != 0) {
        goto cleanup;
    }

    /* Copy cleartext header into the frame [0..5]. */
    memcpy(out_frame, aad, LORA_AAD_LEN);

cleanup:
    mbedtls_gcm_free(&gcm);
    /* Wipe sensitive intermediates from the stack. */
    memset(nonce, 0, sizeof(nonce));
    return ret;
}

int encrypt_frame(uint16_t soldier_id,
                  uint32_t seq_num,
                  const uint8_t plaintext[LORA_PLAINTEXT_LEN],
                  uint8_t out_frame[LORA_FRAME_LEN])
{
    if (!s_psk_set) {
        return -1;
    }
    return lora_encrypt_frame(soldier_id, seq_num, plaintext, s_psk, out_frame);
}
