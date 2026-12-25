"""SQLite-backed store with durable store-and-forward bookkeeping.

All access goes through a single connection guarded by a lock.  Writes and
reads are short (indexed), so lock contention between the ingestion thread and
the MQTT worker is negligible.
"""
from __future__ import annotations

import threading
from typing import Any

from . import schema
from .rules import evaluate
from .validation import Reading


class Store:
    def __init__(self, db_path: str, thresholds: Any) -> None:
        self._db_path = db_path
        self._thresholds = thresholds
        self._lock = threading.Lock()
        self._conn = schema.connect(db_path)

    # -- lifecycle -----------------------------------------------------------
    def close(self) -> None:
        with self._lock:
            self._conn.commit()
            self._conn.close()

    # -- ingestion -----------------------------------------------------------
    def insert(self, reading: Reading) -> int:
        """Persist a validated reading and return its row id.

        Severity is computed here so ingestion and replay use the exact same
        rule set.  ``synced`` stays 0 until MQTT confirms delivery.

        Idempotent on ``(soldier_id, seq_num)``: the accumulator outbox retries
        a POST when the response is lost even though the row already committed.
        Returning the existing id keeps retries idempotent in storage instead
        of double-counting vitals (subscribers may still see a duplicate from
        MQTT QoS 1 redelivery).
        """
        severity = evaluate(reading, self._thresholds)
        with self._lock:
            if reading.seq_num is not None:
                existing = self._conn.execute(
                    "SELECT id FROM readings WHERE soldier_id = ? AND seq_num = ?",
                    (reading.soldier_id, reading.seq_num),
                ).fetchone()
                if existing is not None:
                    return int(existing["id"])
            cur = self._conn.execute(
                """
                INSERT INTO readings (
                    soldier_id, seq_num, timestamp, hr_bpm, spo2_pct,
                    battery_pct, node_alert_flag, rssi, snr, severity
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    reading.soldier_id,
                    reading.seq_num,
                    reading.timestamp,
                    reading.hr_bpm,
                    reading.spo2_pct,
                    reading.battery_pct,
                    reading.alert_flag,
                    reading.rssi,
                    reading.snr,
                    severity,
                ),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    # -- forwarding ----------------------------------------------------------
    def fetch_unsynced(self, limit: int) -> list[dict[str, Any]]:
        """Return the oldest unsynced rows in chronological order."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, soldier_id, timestamp, hr_bpm, spo2_pct,
                       battery_pct, node_alert_flag, rssi, snr, severity
                FROM readings
                WHERE synced = 0
                ORDER BY id ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def mark_synced(self, row_id: int) -> None:
        """Flip synced=1 after a broker publish ACK (called from on_publish)."""
        with self._lock:
            self._conn.execute(
                "UPDATE readings SET synced = 1 WHERE id = ?", (row_id,)
            )
            self._conn.commit()

    def mark_attempt(self, row_id: int) -> None:
        """Record a failed publish attempt for observability."""
        with self._lock:
            self._conn.execute(
                "UPDATE readings SET publish_attempts = publish_attempts + 1 "
                "WHERE id = ?",
                (row_id,),
            )
            self._conn.commit()

    def count_unsynced(self) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM readings WHERE synced = 0"
            ).fetchone()
        return int(row["n"])

    def max_id(self) -> int:
        """Highest row id currently stored (used for the replay ceiling)."""
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(id), 0) AS m FROM readings"
            ).fetchone()
        return int(row["m"])

    def trim(self, max_rows: int) -> int:
        """Delete oldest *synced* rows to bound disk use on long outages.

        Unsynced rows are never deleted, so no telemetry is lost.
        """
        with self._lock:
            cur = self._conn.execute(
                """
                DELETE FROM readings
                WHERE synced = 1 AND id IN (
                    SELECT id FROM readings WHERE synced = 1
                    ORDER BY id ASC LIMIT MAX(0, (SELECT COUNT(*) FROM readings) - ?)
                )
                """,
                (max_rows,),
            )
            self._conn.commit()
            return cur.rowcount or 0
