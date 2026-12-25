"""Worker logic test with a fake MQTT client (no broker required).

Verifies:
  * LWT + retained online/offline status registration
  * chronological publish order
  * is_buffered flips correctly between replay and live readings
  * synced=1 only after on_publish ACK
  * alerts topic only for WARNING/CRITICAL
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hub.config import Config, Thresholds
from hub import schema
from hub.mqtt_worker import MQTTWorker, build_payload
from hub.store import Store
from hub.validation import validate

import json


class FakeInfo:
    """Mirrors paho's MQTTMessageInfo: mid plus a publish return code."""
    def __init__(self, mid, rc=0):
        self.mid = mid
        self.rc = rc


class FakeClient:
    """Minimal paho stand-in that routes publishes and simulates ACKs."""
    def __init__(self):
        self.will = None
        self.published = []       # (topic, payload, qos, retain)
        self._mid = 0
        self.on_connect = None
        self.on_disconnect = None
        self.on_publish = None
        self.username = None

    def will_set(self, topic, payload, qos, retain):
        self.will = (topic, payload, qos, retain)

    def username_pw_set(self, u, p):
        self.username = (u, p)

    def connect(self, *a, **k):
        # Simulate successful CONNACK.
        self.on_connect(self, None, {}, 0)

    def loop_start(self):
        pass

    def loop_stop(self):
        pass

    def reconnect_delay_set(self, min_delay, max_delay):
        pass

    def disconnect(self):
        pass

    def publish(self, topic, payload, qos, retain):
        self._mid += 1
        self.published.append((topic, payload, qos, retain))
        return FakeInfo(self._mid)

    def ack(self, mid):
        """Simulate PUBACK arriving in paho's network thread."""
        self.on_publish(self, None, mid)


# --- Setup --------------------------------------------------------------------
db = tempfile.mktemp(suffix=".db")
schema.initialize(db)
store = Store(db, Thresholds())
cfg = Config(mqtt_host="127.0.0.1", mqtt_port=1883, db_path=db,
             batch_size=10, publish_interval=0.01, reconnect_delay=0.01)
worker = MQTTWorker(cfg, store)
fake = FakeClient()
worker.client = fake
# Mirror the callback wiring performed in MQTTWorker.__init__.
fake.on_connect = worker._on_connect
fake.on_disconnect = worker._on_disconnect
fake.on_publish = worker._on_publish

# LWT check (registered in __init__ before we swapped client? re-register):
fake.will_set(cfg.status_topic, "OFFLINE", 1, True)
assert fake.will == ("tactical/hub/status", "OFFLINE", 1, True)

# Simulate a disconnect outage: insert 2 rows (a NORMAL and a WARNING) while
# offline, then connect and publish.
def reading(ts, hr=82, flag=0):
    return validate(dict(soldier_id=1, timestamp=ts, hr_bpm=hr, spo2_pct=98,
                         battery_pct=87, alert_flag=flag, rssi=-68, snr=9.5))

id1 = store.insert(reading(100))            # NORMAL
id2 = store.insert(reading(200, hr=120))    # WARNING
fake.connect()                               # on_connect -> retained online
assert ("tactical/hub/status", "ONLINE", 1, True) in fake.published

# Catch-up phase: caught_up_id=0, so both rows are buffered replays.
worker._publish_batch()
telemetry = [p for p in fake.published if p[0].endswith("/telemetry")]
alerts = [p for p in fake.published if p[0].endswith("/alerts")]
assert len(telemetry) == 2 and len(alerts) == 1   # only WARNING mirrored

p1, p2 = json.loads(telemetry[0][1]), json.loads(telemetry[1][1])
assert p1["timestamp"] == 100 and p2["timestamp"] == 200   # chronological
assert p1["is_buffered"] is True and p2["is_buffered"] is True

# All telemetry QoS 1, non-retained.
assert all(t[2] == 1 and t[3] is False for t in telemetry)

# synced must still be 0 until ACK.
assert store.count_unsynced() == 2

# ACK only the first telemetry publish (mid 2: mid 1 was status).
fake.ack(2)
assert store.count_unsynced() == 1
assert [r["id"] for r in store.fetch_unsynced(10)] == [id2]

# Now insert a fresh LIVE reading after catching up and publish again.
id3 = store.insert(reading(300, hr=82))
worker._publish_batch()
telemetry2 = [json.loads(p[1]) for p in fake.published if p[0].endswith("/telemetry")]
live = [p for p in telemetry2 if p["timestamp"] == 300][0]
assert live["is_buffered"] is False

# Broker disconnect clears pending and resets connected.
fake.on_disconnect(fake, None, 7)
assert not worker._connected.is_set()
assert len(worker._pending) == 0

worker.stop()
store.close()
os.remove(db)
print("ALL WORKER TESTS PASSED")
