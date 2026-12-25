#!/usr/bin/env python3
"""
Known-answer test vectors for cross-checking the ESP32/mbedtls implementation.

Each frame below is a golden reference produced by Python/pycryptodome and
independently verified against OpenSSL EVP (openssl_check.c) with AES-128-GCM,
a 12-byte deterministic nonce, and a 6-byte AAD header. The firmware's
lora_encrypt_frame() (historical C name) must produce byte-identical output
for the same inputs.

PSK = 000102030405060708090a0b0c0d0e0f
Vitals payload layout = src/payload.h TelemetryPayload (10 bytes LE).
"""
from __future__ import annotations

import unittest

from security.test_helpers import encrypt_frame, vitals_payload, PSK
from security.aead import FrameVerifier

VECTORS = [
    # (soldier_id, seq_num, vitals tuple, expected 32-byte frame hex)
    (0x1234, 1, (0x1234, 1_700_000_000, 72, 98, 87, 0),
     "341201000000830b6d65e5d1bb7d7bc2eefe2e3690935be4c4fa54d8f5551823"),
    (0x0001, 2, (0x0001, 1_700_000_001, 80, 96, 50, 1),
     "010002000000164d63f2f51f0ea46a7502bb924b503f15b3fe713097b549032e"),
    (0xFFFF, 0x01020304, (0xFFFF, 0xDEADBEEF, 199, 91, 7, 2),
     "ffff0403020136b858a0326504c06d7c89582fb385f75e06e738bc2db8dd4c20"),
]


class VectorTests(unittest.TestCase):
    def test_encoder_matches_golden_frames(self) -> None:
        for sid, seq, vitals, expected in VECTORS:
            with self.subTest(soldier_id=sid, seq=seq):
                frame = encrypt_frame(sid, seq, vitals_payload(*vitals), PSK)
                self.assertEqual(frame.hex(), expected)

    def test_decoder_accepts_golden_frames(self) -> None:
        with FrameVerifier(psk=PSK, state_db=":memory:") as v:
            for sid, seq, vitals, expected in VECTORS:
                with self.subTest(soldier_id=sid, seq=seq):
                    out = v.verify_and_decrypt(bytes.fromhex(expected))
                    self.assertIsNotNone(out)
                    psid, ts, hr, spo2, batt, alert = vitals
                    self.assertEqual(out["soldier_id"], psid)
                    self.assertEqual(out["seq_num"], seq)
                    self.assertEqual(out["timestamp"], ts)
                    self.assertEqual(out["hr_bpm"], hr)
                    self.assertEqual(out["spo2_pct"], spo2)
                    self.assertEqual(out["battery_pct"], batt)
                    self.assertEqual(out["alert_flag"], alert)  # 0/1/2 preserved


if __name__ == "__main__":
    unittest.main(verbosity=2)
