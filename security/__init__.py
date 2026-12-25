"""Layer 2 — AES-128-GCM security for telemetry frames.

Public API:
    FrameVerifier, ReplayError, configure, verify_and_decrypt,
    build_nonce, build_aad
    encrypt_frame, vitals_payload, PSK      (test/encoder helpers)

The wire frame is 32 bytes: [0..1] soldier_id, [2..5] seq_num,
[6..15] ciphertext, [16..31] GCM tag. Nonce = soldier_id || seq_num || 0*6;
AAD = the 6-byte cleartext header. The 10-byte plaintext matches
src/payload.h (struct "<HI4B": soldier_id, timestamp, hr, spo2, battery, alert).

Root-level modules ``verifier``, ``test_verifier``, ``test_vectors`` and
``gen_vectors`` are kept as thin compatibility shims so existing commands
(e.g. ``python -m unittest test_verifier test_vectors``) keep working.
"""
from .aead import (
    FrameVerifier,
    ReplayError,
    build_nonce,
    build_aad,
    configure,
    verify_and_decrypt,
    FRAME_LEN,
    PLAINTEXT_LEN,
    TAG_LEN,
    NONCE_LEN,
    AAD_LEN,
    KEY_LEN,
    OFF_SOLDIER_ID,
    OFF_SEQ_NUM,
    OFF_CIPHERTEXT,
    OFF_TAG,
)
from .test_helpers import encrypt_frame, vitals_payload, PSK

__all__ = [
    "FrameVerifier", "ReplayError", "build_nonce", "build_aad",
    "configure", "verify_and_decrypt", "encrypt_frame", "vitals_payload", "PSK",
    "FRAME_LEN", "PLAINTEXT_LEN", "TAG_LEN", "NONCE_LEN", "AAD_LEN", "KEY_LEN",
    "OFF_SOLDIER_ID", "OFF_SEQ_NUM", "OFF_CIPHERTEXT", "OFF_TAG",
]
