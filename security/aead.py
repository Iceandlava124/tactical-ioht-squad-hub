#!/usr/bin/env python3
"""
aead.py - AEAD telemetry frame verifier
Target: Qualcomm DragonBoard 410c (ARM64 Debian/Ubuntu, 1 GB RAM)

Verifies and decrypts 32-byte AES-128-GCM frames produced by the shared C
implementation in lora_aead.c (historical filename; the crypto is
transport-independent):
  [0..1]   soldier_id   uint16 LE  (cleartext AAD)
  [2..5]   seq_num      uint32 LE  (cleartext AAD, monotonic counter)
  [6..15]  ciphertext   10 bytes
  [16..31] gcm_tag      16 bytes

Security properties:
  * AES-128-GCM authentication: a single tampered byte (header, ciphertext,
    or tag) fails verification.
  * Deterministic nonce reconstruction: soldier_id(2 LE) || seq_num(4 LE) ||
    6 zero bytes, matching the sender.
  * Replay protection: persistent last_seq per soldier_id in SQLite. Any frame
    with seq_num <= last_seq is rejected. State survives hub reboots.

Low footprint: uses the `cryptography` library (preferred) or `pycryptodome`
(fallback). Both are available as ARM64 wheels on Debian/Ubuntu; no Rust
build required at install time. SQLite is in the Python standard library.

Typical hub usage:
    v = FrameVerifier(psk=PSK, state_db="telemetry_state.sqlite3")
    data = v.verify_and_decrypt(frame_bytes)
    if data is None: ...  # reject: auth failed, replay, or malformed

The standalone `verify_and_decrypt(frame_bytes)` function uses a module-level
default verifier; call `configure(psk, state_db)` once first (or set the legacy
environment variable names LORA_PSK_HEX / LORA_STATE_DB).
"""
from __future__ import annotations

import logging
import os
import sqlite3
import struct
import threading
from typing import Optional, Dict, Any

log = logging.getLogger("security.aead")

__all__ = [
    "FrameVerifier", "ReplayError", "build_nonce", "build_aad",
    "configure", "verify_and_decrypt", "verify_for_ack",
    "FRAME_LEN", "PLAINTEXT_LEN", "TAG_LEN", "NONCE_LEN", "AAD_LEN", "KEY_LEN",
    "OFF_SOLDIER_ID", "OFF_SEQ_NUM", "OFF_CIPHERTEXT", "OFF_TAG",
    "_BACKEND", "_PYCRYPTODOME",
]

# ---------------------------------------------------------------------------
# Crypto backend (auto-detect; prefer `cryptography`, fall back to pycryptodome)
# ---------------------------------------------------------------------------
try:
    from cryptography.exceptions import InvalidTag as _InvalidTag  # type: ignore
except ImportError:  # pragma: no cover
    _InvalidTag = None
try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # type: ignore
    _BACKEND = "cryptography"
except ImportError:  # pragma: no cover - exercised only when crypto absent
    AESGCM = None  # type: ignore
    _BACKEND = "none"

try:
    from Crypto.Cipher import AES as _PyCryptoAES  # type: ignore
    _PYCRYPTODOME = True
except ImportError:  # pragma: no cover
    _PyCryptoAES = None  # type: ignore
    _PYCRYPTODOME = False


FRAME_LEN = 32
PLAINTEXT_LEN = 10
TAG_LEN = 16
NONCE_LEN = 12
AAD_LEN = 6
KEY_LEN = 16

OFF_SOLDIER_ID = 0
OFF_SEQ_NUM = 2
OFF_CIPHERTEXT = 6
OFF_TAG = 16

# Matches src/payload.h TelemetryPayload exactly:
#   soldier_id(2 LE), timestamp(4 LE), hr, spo2, battery, alert
_VITALS_STRUCT = struct.Struct("<HI4B")
assert _VITALS_STRUCT.size == PLAINTEXT_LEN


def build_nonce(soldier_id: int, seq_num: int) -> bytes:
    """Deterministic 12-byte nonce: soldier_id(2 LE) || seq_num(4 LE) || 0*6."""
    header = struct.pack("<HI", soldier_id & 0xFFFF, seq_num & 0xFFFFFFFF)
    assert len(header) == AAD_LEN
    return header + b"\x00" * (NONCE_LEN - AAD_LEN)


def build_aad(soldier_id: int, seq_num: int) -> bytes:
    """AAD = the cleartext 6-byte header, so it cannot be modified undetected."""
    return struct.pack("<HI", soldier_id & 0xFFFF, seq_num & 0xFFFFFFFF)


class ReplayError(Exception):
    """Raised internally when a frame's seq_num is stale."""


class FrameVerifier:
    """Verify/decrypt frames with persistent per-node replay state."""

    def __init__(self, psk: bytes, state_db: Optional[str] = None):
        if not isinstance(psk, (bytes, bytearray)) or len(psk) != KEY_LEN:
            raise ValueError(f"psk must be exactly {KEY_LEN} bytes")
        self._psk = bytes(psk)
        self._db_path = state_db or ":memory:"
        self._lock = threading.RLock()
        if _BACKEND == "none" and not _PYCRYPTODOME:
            raise RuntimeError(
                "No crypto backend available: install 'cryptography' or 'pycryptodome'"
            )
        # One long-lived connection: required for ":memory:" to persist across
        # calls, and cheaper than reconnecting on every frame (1 GB RAM hub).
        self._conn = self._connect()
        self._init_db()

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def __enter__(self) -> "FrameVerifier":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    # -- replay state -------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, check_same_thread=False)
        # WAL gives durable, concurrent-safe writes on the hub (no-op for :memory:).
        if self._db_path != ":memory:":
            try:
                conn.execute("PRAGMA journal_mode=WAL")
            except sqlite3.DatabaseError:
                pass
        return conn

    def _init_db(self) -> None:
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS node_state (
                    soldier_id INTEGER PRIMARY KEY,
                    last_seq   INTEGER NOT NULL
                )
                """
            )
            self._conn.commit()

    def _check_and_advance(self, soldier_id: int, seq_num: int) -> None:
        """Atomically reject seq_num <= last_seq, otherwise persist the new value.

        Called only AFTER GCM verification succeeds, so an attacker cannot
        poison state with forged frames.
        """
        if not self.commit_seq(soldier_id, seq_num):
            raise ReplayError(
                f"soldier {soldier_id}: seq {seq_num} <= last_seq "
                f"{self.get_last_seq(soldier_id)}"
            )

    def commit_seq(self, soldier_id: int, seq_num: int) -> bool:
        """Persist ``last_seq = seq_num`` only if it is newer than stored.

        The accumulator calls this **after** the reading is durably spooled.
        A crash before the spool leaves the sequence unadvanced, so a node
        retry is accepted as fresh (outbox and Hub deduplicate on
        ``(soldier_id, seq_num)``). A crash after the spool loses nothing
        because the reading is already on disk. Returns False when ``seq_num``
        is not newer than the recorded value.
        """
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                row = self._conn.execute(
                    "SELECT last_seq FROM node_state WHERE soldier_id = ?",
                    (soldier_id,),
                ).fetchone()
                last = row[0] if row is not None else None
                if last is not None and seq_num <= last:
                    self._conn.rollback()
                    return False
                self._conn.execute(
                    """
                    INSERT INTO node_state (soldier_id, last_seq) VALUES (?, ?)
                    ON CONFLICT(soldier_id) DO UPDATE SET last_seq = excluded.last_seq
                    """,
                    (soldier_id, seq_num),
                )
                self._conn.commit()
                return True
            except Exception:
                self._conn.rollback()
                raise

    def is_replay(self, soldier_id: int, seq_num: int) -> bool:
        """Read-only replay check; does not advance persisted state."""
        last = self.get_last_seq(soldier_id)
        return last is not None and seq_num <= last

    def get_last_seq(self, soldier_id: int) -> Optional[int]:
        with self._lock:
            row = self._conn.execute(
                "SELECT last_seq FROM node_state WHERE soldier_id = ?", (soldier_id,)
            ).fetchone()
        return None if row is None else int(row[0])

    # -- AEAD ---------------------------------------------------------------
    def _decrypt(self, nonce: bytes, aad: bytes, ciphertext: bytes, tag: bytes) -> bytes:
        if _BACKEND == "cryptography":
            return AESGCM(self._psk).decrypt(nonce, ciphertext + tag, aad)
        # pycryptodome fallback
        cipher = _PyCryptoAES.new(self._psk, _PyCryptoAES.MODE_GCM, nonce=nonce)
        cipher.update(aad)
        return cipher.decrypt_and_verify(ciphertext, tag)

    def verify_for_ack(self, frame_bytes: bytes, *,
                       advance: bool = True) -> tuple[bool, Optional[Dict[str, Any]]]:
        """Authenticate a frame and classify replay separately for link ACKing.

        Returns (accepted, data) where:
          * accepted=True, data=None  -> authentic replay: ACK only, do not dispatch
          * accepted=True, data=dict  -> new authenticated frame: ACK + dispatch
          * accepted=False, data=None  -> tamper/auth/malformed: do not ACK

        Replay state is never advanced by replayed frames. With
        ``advance=False`` the replay check is read-only: the caller must call
        :meth:`commit_seq` after durably persisting the reading (the
        accumulator orders it spool -> commit -> ACK so a crash cannot lose a
        frame that was already marked as seen).
        """
        try:
            frame = bytes(frame_bytes)
            if len(frame) != FRAME_LEN:
                return False, None

            soldier_id, seq_num = struct.unpack_from("<HI", frame, OFF_SOLDIER_ID)
            ciphertext = frame[OFF_CIPHERTEXT:OFF_CIPHERTEXT + PLAINTEXT_LEN]
            tag = frame[OFF_TAG:OFF_TAG + TAG_LEN]
            nonce = build_nonce(soldier_id, seq_num)
            aad = build_aad(soldier_id, seq_num)

            plaintext = self._decrypt(nonce, aad, ciphertext, tag)
            if len(plaintext) != PLAINTEXT_LEN:
                return False, None

            pt_soldier_id, timestamp, hr, spo2, battery, alert = _VITALS_STRUCT.unpack(plaintext)
            if pt_soldier_id != soldier_id:
                log.debug("soldier id mismatch: header=%d payload=%d",
                          soldier_id, pt_soldier_id)
                return False, None

            if advance:
                try:
                    self._check_and_advance(soldier_id, seq_num)
                except ReplayError:
                    return True, None
            elif self.is_replay(soldier_id, seq_num):
                return True, None

            return True, {
                "soldier_id": int(soldier_id),
                "seq_num": int(seq_num),
                "timestamp": int(timestamp),
                "hr_bpm": int(hr),
                "spo2_pct": int(spo2),
                "battery_pct": int(battery),
                "alert_flag": int(alert),
            }
        except (ValueError, struct.error, ReplayError, sqlite3.Error) as exc:
            # ValueError covers a GCM tag mismatch on older `cryptography`;
            # newer releases raise cryptography.exceptions.InvalidTag directly.
            log.debug("frame rejected (%s): %s", type(exc).__name__, exc)
            return False, None
        except Exception as exc:
            if _InvalidTag is not None and isinstance(exc, _InvalidTag):
                log.debug("frame rejected (InvalidTag)")
                return False, None
            raise

    def verify_and_decrypt(self, frame_bytes: bytes) -> Optional[Dict[str, Any]]:
        """
        Verify authenticity, decrypt, check replay, and unpack telemetry.

        Returns a dict with soldier_id, seq_num, timestamp, hr_bpm, spo2_pct,
        battery_pct, alert_flag on success; None if the frame is malformed,
        fails GCM authentication, or is a replay.
        """
        accepted, data = self.verify_for_ack(frame_bytes)
        # Preserve the existing API: replay and tamper both return None.
        # Link ACKing uses verify_for_ack(), which distinguishes replay so it
        # can ACK without dispatching or advancing replay state.
        return data if accepted else None


# ---------------------------------------------------------------------------
# Module-level convenience API
# ---------------------------------------------------------------------------
_default_verifier: Optional[FrameVerifier] = None


def configure(psk: Optional[bytes] = None, state_db: Optional[str] = None) -> None:
    """Configure the module-level verifier. Environment variables are fallbacks."""
    global _default_verifier
    if psk is None:
        hex_key = os.environ.get("LORA_PSK_HEX", "")
        if not hex_key:
            raise ValueError("Provide psk or set LORA_PSK_HEX")
        psk = bytes.fromhex(hex_key)
    db = state_db or os.environ.get("LORA_STATE_DB", "telemetry_state.sqlite3")
    _default_verifier = FrameVerifier(psk, db)


def verify_and_decrypt(frame_bytes: bytes) -> Optional[Dict[str, Any]]:
    """Module-level wrapper using the configured default verifier."""
    if _default_verifier is None:
        configure()
    return _default_verifier.verify_and_decrypt(frame_bytes)  # type: ignore[union-attr]
