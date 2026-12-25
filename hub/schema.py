"""SQLite schema and connection management.

Design notes (DragonBoard 410c / 1 GB RAM constraints):

* WAL mode is enabled so the ingestion socket and the publish worker never
  block one another.  Readers see a consistent snapshot while the writer appends.
* ``synchronous=NORMAL`` in WAL is durable enough for telemetry (a power loss
  costs at most the last transaction) and avoids one fsync per row.
* ``synced INTEGER DEFAULT 0`` is the store-and-forward flag.  It is flipped to
  1 only from the MQTT ``on_publish`` callback, after the broker ACKs QoS 1.
* A covering index on ``(synced, id)`` makes the "oldest unsynced rows" query a
  cheap ordered index scan even with a large offline backlog.
* A bounded retention step keeps the database from growing without limit if the
  broker is gone for hours/days.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA busy_timeout = 5000;
PRAGMA temp_store = MEMORY;
PRAGMA cache_size = -2048;          -- 2 MB page cache, plenty for this workload

CREATE TABLE IF NOT EXISTS readings (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    soldier_id      INTEGER NOT NULL,
    seq_num         INTEGER,             -- AEAD sequence; idempotency key
    timestamp       INTEGER NOT NULL,   -- epoch seconds from the node
    hr_bpm          REAL    NOT NULL,
    spo2_pct        REAL    NOT NULL,
    battery_pct     REAL    NOT NULL,
    node_alert_flag INTEGER NOT NULL DEFAULT 0,
    rssi            REAL,
    snr             REAL,
    severity        TEXT    NOT NULL,   -- NORMAL | WARNING | CRITICAL
    received_at     INTEGER NOT NULL DEFAULT (strftime('%s','now')),
    synced          INTEGER NOT NULL DEFAULT 0,
    publish_attempts INTEGER NOT NULL DEFAULT 0
);

-- Ordered scan for the forwarder; partial index keeps it tiny once caught up.
CREATE INDEX IF NOT EXISTS idx_readings_unsynced
    ON readings (synced, id) WHERE synced = 0;

CREATE INDEX IF NOT EXISTS idx_readings_soldier_time
    ON readings (soldier_id, timestamp);
"""


# Added after the first release: older databases need an ALTER TABLE before the
# unique index can be created, so both live in _migrate() rather than in
# SCHEMA_SQL (executescript would fail on the missing column).
_MIGRATE_SEQ_NUM = """
ALTER TABLE readings ADD COLUMN seq_num INTEGER;
"""

_MIGRATE_SEQ_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS idx_readings_soldier_seq
    ON readings (soldier_id, seq_num) WHERE seq_num IS NOT NULL;
"""


def connect(db_path: str) -> sqlite3.Connection:
    """Open a connection tuned for a small ARM64 board.

    ``check_same_thread=False`` lets a single shared connection be used by the
    ingestion thread and the worker thread, guarded by a threading.Lock in the
    Store class.  WAL allows concurrent readers regardless.
    """
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=5.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def initialize(db_path: str) -> None:
    """Create schema, migrate older databases, and set WAL mode once."""
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        _migrate(conn)
        conn.commit()
    finally:
        conn.close()


def _migrate(conn: sqlite3.Connection) -> None:
    """Idempotent upgrades for databases created by earlier releases."""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(readings)")}
    if "seq_num" not in columns:
        conn.executescript(_MIGRATE_SEQ_NUM)
    conn.executescript(_MIGRATE_SEQ_INDEX)
