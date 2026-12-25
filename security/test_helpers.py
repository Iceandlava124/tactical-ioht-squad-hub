#!/usr/bin/env python3
"""
Unit tests for the telemetry verifier.

Covers the required properties:
  1. Valid frame decrypts to the exact packed vitals.
  2. A single tampered byte (header, ciphertext, and tag cases) is rejected.
  3. Replay attacks (seq_num <= last_seq) are rejected, and state survives a
     verifier rebuild (hub reboot simulation) via the SQLite state file.

The frame encoder below mirrors lora_aead.c byte-for-byte; running these tests
validates the Python side independently of the ESP32 toolchain.

Run:  python -m unittest -v test_verifier
"""
from __future__ import annotations

import os
import struct
import tempfile
import unittest
import uuid

from security.aead import (
    FrameVerifier,
    build_aad,
    build_nonce,
    _BACKEND,
    _PYCRYPTODOME,
    FRAME_LEN,
    OFF_SOLDIER_ID,
    OFF_SEQ_NUM,
    OFF_CIPHERTEXT,
    OFF_TAG,
    PLAINTEXT_LEN,
    TAG_LEN,
)

PSK = bytes(range(16))  # 000102...0f; in production provision securely.


def vitals_payload(soldier_id: int, timestamp: int, hr: int, spo2: int,
                   battery: int, alert: int) -> bytes:
    """Mirror src/payload.cpp payload_serialize_le()."""
    return struct.pack("<HI4B", soldier_id, timestamp, hr, spo2, battery, alert)


def encrypt_frame(soldier_id: int, seq_num: int, plaintext: bytes, psk: bytes) -> bytes:
    """Python mirror of lora_encrypt_frame() in lora_aead.c."""
    assert len(plaintext) == PLAINTEXT_LEN
    header = struct.pack("<HI", soldier_id & 0xFFFF, seq_num & 0xFFFFFFFF)
    nonce = build_nonce(soldier_id, seq_num)
    aad = build_aad(soldier_id, seq_num)
    if _BACKEND == "cryptography":
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        sealed = AESGCM(psk).encrypt(nonce, plaintext, aad)
        ciphertext, tag = sealed[:-TAG_LEN], sealed[-TAG_LEN:]
    elif _PYCRYPTODOME:
        from Crypto.Cipher import AES

        cipher = AES.new(psk, AES.MODE_GCM, nonce=nonce)
        cipher.update(aad)
        ciphertext, tag = cipher.encrypt_and_digest(plaintext)
    else:  # pragma: no cover
        raise RuntimeError("No crypto backend available")
    return header + ciphertext + tag


class VerifierTests(unittest.TestCase):
    def setUp(self) -> None:
        # Unique on-disk state file per test so replay state is isolated.
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, f"state_{uuid.uuid4().hex}.sqlite3")
        self._verifiers = []
        self.v = self.make_verifier()

    def make_verifier(self, psk: bytes = PSK, db: str = None) -> FrameVerifier:
        v = FrameVerifier(psk=psk, state_db=db if db is not None else self.db_path)
        self._verifiers.append(v)
        return v

    def tearDown(self) -> None:
        for v in self._verifiers:
            v.close()
        self.tmpdir.cleanup()

    # 1. Valid decryption ---------------------------------------------------
    def test_valid_decryption(self) -> None:
        payload = vitals_payload(0x1234, 1_700_000_000, 72, 98, 87, 0)
        frame = encrypt_frame(0x1234, 1, payload, PSK)
        self.assertEqual(len(frame), FRAME_LEN)

        result = self.v.verify_and_decrypt(frame)
        self.assertIsNotNone(result)
        self.assertEqual(result["soldier_id"], 0x1234)
        self.assertEqual(result["seq_num"], 1)
        self.assertEqual(result["timestamp"], 1_700_000_000)
        self.assertEqual(result["hr_bpm"], 72)
        self.assertEqual(result["spo2_pct"], 98)
        self.assertEqual(result["battery_pct"], 87)
        self.assertEqual(result["alert_flag"], 0)  # NORMAL

    def test_critical_alert_flag_preserved(self) -> None:
        # src/payload.h defines 0=NORMAL, 1=WARNING, 2=CRITICAL. The verifier
        # must return the raw int, not a bool that would collapse 2 to True.
        for level in (0, 1, 2):
            with self.subTest(level=level):
                p = vitals_payload(13, 1_700_000_020, 120, 90, 20, level)
                frame = encrypt_frame(13, 60 + level, p, PSK)
                out = self.v.verify_and_decrypt(frame)
                self.assertIsNotNone(out)
                self.assertEqual(out["alert_flag"], level)
                self.assertIsInstance(out["alert_flag"], int)

    # 2. Tamper rejection ---------------------------------------------------
    def test_tampered_header_byte_rejected(self) -> None:
        payload = vitals_payload(7, 1_700_000_001, 80, 96, 50, 1)
        frame = bytearray(encrypt_frame(7, 10, payload, PSK))
        frame[OFF_SOLDIER_ID] ^= 0x01  # flip a bit in soldier_id (AAD)
        self.assertIsNone(self.v.verify_and_decrypt(bytes(frame)))

    def test_tampered_seq_byte_rejected(self) -> None:
        payload = vitals_payload(8, 1_700_000_002, 81, 95, 49, 0)
        frame = bytearray(encrypt_frame(8, 20, payload, PSK))
        frame[OFF_SEQ_NUM + 2] ^= 0x02  # flip a bit in seq_num (AAD)
        self.assertIsNone(self.v.verify_and_decrypt(bytes(frame)))

    def test_tampered_ciphertext_byte_rejected(self) -> None:
        payload = vitals_payload(9, 1_700_000_003, 82, 94, 48, 1)
        frame = bytearray(encrypt_frame(9, 30, payload, PSK))
        frame[OFF_CIPHERTEXT + 3] ^= 0x80  # flip a bit in ciphertext
        self.assertIsNone(self.v.verify_and_decrypt(bytes(frame)))

    def test_tampered_tag_byte_rejected(self) -> None:
        payload = vitals_payload(10, 1_700_000_004, 83, 93, 47, 0)
        frame = bytearray(encrypt_frame(10, 40, payload, PSK))
        frame[OFF_TAG + 15] ^= 0x40  # flip a bit in the GCM tag
        self.assertIsNone(self.v.verify_and_decrypt(bytes(frame)))

    def test_wrong_key_rejected(self) -> None:
        other = self.make_verifier(psk=bytes(reversed(PSK)), db=":memory:")
        payload = vitals_payload(11, 1_700_000_005, 84, 92, 46, 0)
        frame = encrypt_frame(11, 50, payload, PSK)
        self.assertIsNone(other.verify_and_decrypt(frame))

    def test_malformed_length_rejected(self) -> None:
        self.assertIsNone(self.v.verify_and_decrypt(b"\x00" * (FRAME_LEN - 1)))
        self.assertIsNone(self.v.verify_and_decrypt(b"\x00" * (FRAME_LEN + 1)))

    # 3. Replay rejection ---------------------------------------------------
    def test_replay_rejected(self) -> None:
        payload1 = vitals_payload(42, 1_700_000_010, 70, 97, 60, 0)
        payload2 = vitals_payload(42, 1_700_000_011, 71, 97, 59, 0)
        f1 = encrypt_frame(42, 100, payload1, PSK)
        f2 = encrypt_frame(42, 101, payload2, PSK)

        self.assertIsNotNone(self.v.verify_and_decrypt(f1))
        self.assertIsNotNone(self.v.verify_and_decrypt(f2))
        # Replay of an already-accepted frame, and an even older seq.
        self.assertIsNone(self.v.verify_and_decrypt(f1))
        # Link ACK path: authentic replay is ACKable but not dispatched.
        ackable, replay_data = self.v.verify_for_ack(f1)
        self.assertTrue(ackable)
        self.assertIsNone(replay_data)
        old = encrypt_frame(42, 99, vitals_payload(42, 1, 1, 1, 1, 0), PSK)
        self.assertIsNone(self.v.verify_and_decrypt(old))
        self.assertEqual(self.v.get_last_seq(42), 101)

    def test_per_soldier_state_is_independent(self) -> None:
        p1 = vitals_payload(1, 1_700_000_012, 75, 96, 55, 0)
        p2 = vitals_payload(2, 1_700_000_012, 75, 96, 55, 0)
        self.assertIsNotNone(self.v.verify_and_decrypt(encrypt_frame(1, 5, p1, PSK)))
        # Same seq from a different soldier must be accepted (state is per-node).
        self.assertIsNotNone(self.v.verify_and_decrypt(encrypt_frame(2, 5, p2, PSK)))

    def test_replay_state_survives_reboot(self) -> None:
        p = vitals_payload(77, 1_700_000_013, 76, 96, 54, 0)
        accepted = encrypt_frame(77, 200, p, PSK)
        self.assertIsNotNone(self.v.verify_and_decrypt(accepted))

        # Simulate hub reboot: drop the in-memory verifier, build a new one
        # pointed at the SAME SQLite state file.
        rebooted = self.make_verifier(db=self.db_path)
        self.assertEqual(rebooted.get_last_seq(77), 200)
        self.assertIsNone(rebooted.verify_and_decrypt(accepted))  # replay after reboot
        newer = encrypt_frame(77, 201, p, PSK)
        self.assertIsNotNone(rebooted.verify_and_decrypt(newer))

    def test_forged_frame_does_not_poison_state(self) -> None:
        # A tampered frame with a high seq must not advance last_seq.
        forged = bytearray(encrypt_frame(88, 900, vitals_payload(88, 1, 1, 1, 1, 0), PSK))
        forged[OFF_CIPHERTEXT] ^= 0xFF
        self.assertIsNone(self.v.verify_and_decrypt(bytes(forged)))
        self.assertIsNone(self.v.get_last_seq(88))


if __name__ == "__main__":
    unittest.main(verbosity=2)
