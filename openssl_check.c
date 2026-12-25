/* Independent OpenSSL EVP cross-check of the AES-128-GCM frame vector.
 * Compile: gcc -O2 openssl_check.c -o openssl_check -lcrypto
 */
#include <openssl/evp.h>
#include <stdio.h>
#include <string.h>

int main(void) {
    unsigned char key[16] = {0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15};
    unsigned char iv[12]  = {0x34,0x12,0x01,0x00,0,0,0,0,0,0,0,0};
    unsigned char aad[6]  = {0x34,0x12,0x01,0x00,0x00,0x00};
    unsigned char pt[10]  = {0x34,0x12,0x00,0xf1,0x53,0x65,0x48,0x62,0x57,0x00};
    unsigned char ct[16], tag[16];
    EVP_CIPHER_CTX *ctx = EVP_CIPHER_CTX_new();
    int len = 0, total = 0;

    EVP_EncryptInit_ex(ctx, EVP_aes_128_gcm(), NULL, NULL, NULL);
    EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_SET_IVLEN, 12, NULL);
    EVP_EncryptInit_ex(ctx, NULL, NULL, key, iv);
    EVP_EncryptUpdate(ctx, NULL, &len, aad, 6);
    EVP_EncryptUpdate(ctx, ct, &len, pt, 10);
    total = len;
    EVP_EncryptFinal_ex(ctx, ct + total, &len);
    total += len;
    EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_GET_TAG, 16, tag);
    EVP_CIPHER_CTX_free(ctx);

    printf("ct=");
    for (int i = 0; i < 10; i++) printf("%02x", ct[i]);
    printf("\ntag=");
    for (int i = 0; i < 16; i++) printf("%02x", tag[i]);
    printf("\n");
    return 0;
}
