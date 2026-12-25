"""Ingestion endpoint integration test (real HTTP server, no broker needed)."""
import json
import os
import sys
import tempfile
import threading
import urllib.request
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hub.config import Config, Thresholds
from hub import schema
from hub.ingest import make_server
from hub.store import Store

db = tempfile.mktemp(suffix=".db")
schema.initialize(db)
store = Store(db, Thresholds())
cfg = Config(db_path=db, ingest_bind="127.0.0.1", ingest_port=0)
srv = make_server(cfg, store)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

base = f"http://127.0.0.1:{port}"

def post(path, body, headers=None):
    data = json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data,
                                 headers=headers or {}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=2) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())

good = dict(soldier_id=7, timestamp=12345, hr_bpm=82, spo2_pct=98,
            battery_pct=87, alert_flag=0, rssi=-68, snr=9.5)
status, body = post("/ingest", good)
assert status == 200 and body["status"] == "accepted", (status, body)

status, body = post("/ingest", dict(good, spo2_pct=200))
assert status == 422 and body["status"] == "rejected", (status, body)

status, body = post("/ingest", dict(good), headers={"X-Auth-Token": "any"})
assert status == 200  # no token configured -> header ignored

# Outbox retries are idempotent: the same (soldier_id, seq_num) is accepted
# twice but stored once.
seqd = dict(good, timestamp=22222, seq_num=99)
s1, b1 = post("/ingest", seqd)
s2, b2 = post("/ingest", seqd)
assert s1 == 200 and s2 == 200, (s1, b1, s2, b2)
assert b1["id"] == b2["id"], (b1, b2)
assert store.count_unsynced() == 3, store.count_unsynced()

with urllib.request.urlopen(base + "/health", timeout=2) as r:
    health = json.loads(r.read())
assert health["status"] == "ok" and health["backlog"] >= 1, health

srv.shutdown()
srv.server_close()
store.close()
os.remove(db)
print("ALL INGESTION TESTS PASSED")
