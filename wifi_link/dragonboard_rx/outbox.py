"""Durable spool for verified readings awaiting Hub ingest.

Why this exists
---------------
``security.aead.FrameVerifier`` advances the per-soldier replay state the
moment a frame authenticates.  If the following Hub ``POST /ingest`` fails,
the reading can never be re-verified: a node retry looks like an *authentic
replay* and is ACKed without dispatch.  The reading would be lost.

The outbox closes that gap.  Every fresh frame is persisted here **before**
the accumulator commits replay state or acknowledges it, and a background
flusher retries delivery until the Hub accepts it.  The Hub deduplicates on
``(soldier_id, seq_num)``, so at-least-once retries are stored exactly once.
(Delivery to MQTT subscribers is still at-least-once: QoS 1 can repeat.)

Durability
----------
``synchronous=FULL`` (not NORMAL like the hub store) because the outbox is the
only copy of a reading between ACK and Hub storage: losing the last committed
row would lose telemetry the node believes was delivered.  WAL keeps the
flusher and the MQTT callback from blocking each other.

Ordering
--------
The accumulator authenticates a frame without advancing replay state, writes
it here, then commits ``last_seq`` and ACKs.  A crash before the spool write
leaves the sequence unadvanced, so the node retry is accepted again (the
insert is idempotent and the Hub deduplicates).  A crash after the spool write
loses nothing: the row is on disk and the flusher delivers it.

Dead letters
------------
A permanent Hub rejection of the reading itself (HTTP 400/413/422) moves the
row to ``outbox_dead`` with the reason instead of blocking every reading behind
it in the FIFO.  Dead rows stay on disk for inspection and manual recovery.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger("wifi.outbox")

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS outbox (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    soldier_id  INTEGER NOT NULL,
    seq_num     INTEGER NOT NULL,
    payload     TEXT    NOT NULL,          -- the verified reading as JSON
    created_at  REAL    NOT NULL,
    attempts    INTEGER NOT NULL DEFAULT 0,
    last_error  TEXT,
    UNIQUE (soldier_id, seq_num)
);

-- FIFO drain for the flusher.
CREATE INDEX IF NOT EXISTS idx_outbox_fifo ON outbox (id);

-- Permanently rejected readings (Hub 4xx on the reading itself).  Kept for
-- inspection instead of blocking the FIFO behind them forever.
CREATE TABLE IF NOT EXISTS outbox_dead (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    original_id  INTEGER NOT NULL,
    soldier_id   INTEGER NOT NULL,
    seq_num      INTEGER NOT NULL,
    payload      TEXT    NOT NULL,
    created_at   REAL    NOT NULL,
    attempts     INTEGER NOT NULL,
    reason       TEXT,
    failed_at    REAL    NOT NULL
);
"""


class Outbox:
    """SQLite-backed FIFO of verified-but-undelivered readings."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self._db_path = db_path
        self._lock = threading.Lock()
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            db_path, timeout=5.0, check_same_thread=False
        )
        self._conn.row_factory = sqlite3.Row
        if db_path != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL")
        # FULL: an ACK must never outlive the only copy of its reading.
        self._conn.execute("PRAGMA synchronous = FULL")
        self._conn.execute("PRAGMA busy_timeout = 5000")
        self._conn.executescript(_SCHEMA_SQL)
        self._conn.commit()

    @property
    def durable(self) -> bool:
        """True when the spool survives a process restart."""
        return self._db_path != ":memory:"

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    # -- producer ------------------------------------------------------------
    def put(self, data: dict[str, Any]) -> bool:
        """Persist one verified reading.  Returns False if already spooled.

        ``data`` comes from ``FrameVerifier.verify_for_ack`` and therefore
        always carries ``soldier_id`` and ``seq_num``; those two keys are the
        idempotency key shared with the Hub.
        """
        soldier_id = int(data["soldier_id"])
        seq_num = int(data["seq_num"])
        payload = json.dumps(data, separators=(",", ":"), sort_keys=True)
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT OR IGNORE INTO outbox
                    (soldier_id, seq_num, payload, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (soldier_id, seq_num, payload, time.time()),
            )
            self._conn.commit()
            return cur.rowcount > 0

    # -- consumer ------------------------------------------------------------
    def fetch(self, limit: int) -> list[tuple[int, dict[str, Any]]]:
        """Oldest spooled readings first, so the Hub sees them in order."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, payload FROM outbox ORDER BY id ASC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        result: list[tuple[int, dict[str, Any]]] = []
        for row in rows:
            try:
                result.append((int(row["id"]), json.loads(row["payload"])))
            except (TypeError, ValueError):
                # Corrupt row: drop it rather than wedging the queue forever.
                log.error("discarding unreadable outbox row id=%s", row["id"])
                self.remove(int(row["id"]))
        return result

    def remove(self, row_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM outbox WHERE id = ?", (row_id,))
            self._conn.commit()

    def mark_attempt(self, row_id: int, error: Optional[str] = None) -> None:
        """Record a failed delivery attempt for observability."""
        with self._lock:
            self._conn.execute(
                "UPDATE outbox SET attempts = attempts + 1, last_error = ? "
                "WHERE id = ?",
                ((error or "")[:200], row_id),
            )
            self._conn.commit()

    def dead_letter(self, row_id: int, reason: str) -> bool:
        """Move a permanently rejected reading into ``outbox_dead``.

        Atomic move (insert + delete in one transaction): the row never
        disappears silently and is never retried, so it cannot block later
        readings.  Returns False if the row was already gone.
        """
        with self._lock:
            row = self._conn.execute(
                "SELECT soldier_id, seq_num, payload, created_at, attempts "
                "FROM outbox WHERE id = ?",
                (row_id,),
            ).fetchone()
            if row is None:
                return False
            self._conn.execute(
                """
                INSERT INTO outbox_dead
                    (original_id, soldier_id, seq_num, payload, created_at,
                     attempts, reason, failed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (row_id, row["soldier_id"], row["seq_num"], row["payload"],
                 row["created_at"], int(row["attempts"]) + 1,
                 (reason or "")[:500], time.time()),
            )
            self._conn.execute("DELETE FROM outbox WHERE id = ?", (row_id,))
            self._conn.commit()
        return True

    def count_dead(self) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM outbox_dead"
            ).fetchone()
        return int(row["n"])

    def stats(self) -> dict[str, Any]:
        """Queue depth, age of the oldest queued row, and dead-letter count."""
        now = time.time()
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n, MIN(created_at) AS oldest FROM outbox"
            ).fetchone()
            dead = self._conn.execute(
                "SELECT COUNT(*) AS n FROM outbox_dead"
            ).fetchone()
        oldest = row["oldest"]
        return {
            "queued": int(row["n"]),
            "oldest_age_s": (now - float(oldest)) if oldest is not None else 0.0,
            "dead": int(dead["n"]),
        }

    def count(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS n FROM outbox").fetchone()
        return int(row["n"])

    def peek_errors(self, limit: int = 5) -> list[dict[str, Any]]:
        """Most recently failed rows (diagnostics for the bench/runbook)."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, soldier_id, seq_num, attempts, last_error
                FROM outbox WHERE attempts > 0
                ORDER BY id DESC LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
        return [dict(row) for row in rows]
