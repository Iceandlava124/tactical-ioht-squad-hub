"""Dependency-free smoke test: validation, rules, store, JSON shape.

Run:  python tests/smoke_test.py
No MQTT broker required -- build_payload is tested directly.
"""
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hub.config import Config, Thresholds
from hub.mqtt_worker import build_payload
from hub.rules import evaluate, CRITICAL, WARNING, NORMAL
from hub.schema import initialize
from hub.store import Store
from hub.validation import validate, ValidationError

t = Thresholds()


def r(**kw):
    base = dict(soldier_id=1, timestamp=12345, hr_bpm=82, spo2_pct=98,
                battery_pct=87, alert_flag=0, rssi=-68, snr=9.5)
    base.update(kw)
    return validate(base)


# Validation
assert r().soldier_id == 1
assert r(seq_num=7).seq_num == 7
for bad in (dict(hr_bpm=400), dict(spo2_pct=-1), dict(alert_flag=3),
            dict(soldier_id=0), dict(seq_num=-1), dict(seq_num=2 ** 32),
            dict(seq_num="nope")):
    try:
        r(**bad)
        raise AssertionError(f"expected rejection for {bad}")
    except ValidationError:
        pass

# Rules
assert evaluate(r(), t) == NORMAL
assert evaluate(r(hr_bpm=40), t) == CRITICAL
assert evaluate(r(hr_bpm=170), t) == CRITICAL
assert evaluate(r(spo2_pct=91), t) == CRITICAL
assert evaluate(r(alert_flag=2), t) == CRITICAL
assert evaluate(r(alert_flag=1), t) == WARNING
assert evaluate(r(hr_bpm=120), t) == WARNING
assert evaluate(r(spo2_pct=93), t) == WARNING
assert evaluate(r(battery_pct=10), t) == WARNING

# Store + ordered fetch + sync flag
db = tempfile.mktemp(suffix=".db")
initialize(db)
store = Store(db, t)
id1 = store.insert(r(timestamp=100))
id2 = store.insert(r(timestamp=200, hr_bpm=120))
rows = store.fetch_unsynced(10)
assert [x["id"] for x in rows] == [id1, id2]
assert rows[0]["severity"] == NORMAL and rows[1]["severity"] == WARNING
store.mark_synced(id1)
assert [x["id"] for x in store.fetch_unsynced(10)] == [id2]

# Idempotent ingest: an outbox retry must not duplicate the row.
dup = r(timestamp=300, seq_num=42)
assert store.insert(dup) == store.insert(dup)
assert len([x for x in store.fetch_unsynced(10) if x["timestamp"] == 300]) == 1

# JSON payload shape
body = build_payload(rows[1], is_buffered=True)
assert '"is_buffered":true' in body
assert '"severity":"WARNING"' in body
assert '"node_alert_flag":0' in body and '"rssi":-68' in body
store.close()
os.remove(db)

# Migration: a pre-seq_num database is upgraded in place.
legacy = tempfile.mktemp(suffix=".db")
conn = sqlite3.connect(legacy)
conn.executescript(
    """
    CREATE TABLE readings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        soldier_id INTEGER NOT NULL,
        timestamp INTEGER NOT NULL,
        hr_bpm REAL NOT NULL,
        spo2_pct REAL NOT NULL,
        battery_pct REAL NOT NULL,
        node_alert_flag INTEGER NOT NULL DEFAULT 0,
        rssi REAL,
        snr REAL,
        severity TEXT NOT NULL,
        received_at INTEGER NOT NULL DEFAULT 0,
        synced INTEGER NOT NULL DEFAULT 0,
        publish_attempts INTEGER NOT NULL DEFAULT 0
    );
    """
)
conn.commit()
conn.close()
initialize(legacy)
store2 = Store(legacy, t)
legacy_id = store2.insert(r(timestamp=1, seq_num=1))
assert legacy_id > 0
assert store2.insert(r(timestamp=1, seq_num=1)) == legacy_id  # idempotent
store2.close()
os.remove(legacy)

print("ALL SMOKE TESTS PASSED")
