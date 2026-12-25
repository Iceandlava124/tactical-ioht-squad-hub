"""Wi-Fi/MQTT link unit + accumulator tests (no broker or network needed).

Run:  python tests/wifi_link_test.py
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from security.aead import FrameVerifier
from security.test_helpers import encrypt_frame, vitals_payload, PSK
from wifi_link import protocol as P
from wifi_link.dragonboard_rx.accumulator import (
    AccumulatorConfig,
    MqttAccumulator,
    HUB_OK,
    HUB_REJECT,
    HUB_RETRY,
)


class FakeInfo:
    rc = 0


class FakeClient:
    """Minimal MQTT client stand-in that records publishes."""

    def __init__(self):
        self.published = []

    def publish(self, topic, payload, qos=0, retain=False):
        self.published.append((topic, payload, qos, retain))
        return FakeInfo()


def make_frame(seq, hr=82, spo2=98, battery=87, alert=0, soldier_id=1,
               timestamp=1700000000):
    plaintext = vitals_payload(soldier_id, timestamp, hr, spo2, battery, alert)
    return encrypt_frame(soldier_id, seq, plaintext, PSK)


# ---- 40-byte packet + topic helpers ---------------------------------------
frame1 = make_frame(1)
pkt1 = P.build_packet(frame1, 1, True)
assert len(pkt1) == P.PACKET_LEN == 40
assert pkt1[:8] == bytes([P.MAGIC, P.TYPE_DATA]) + (1).to_bytes(4, "little") + b"\x01\x00"
assert P.parse_packet(pkt1) == (P.TYPE_DATA, 1, P.FLAG_PRIORITY, frame1)
assert P.parse_packet(b"") is None
assert P.parse_packet(b"\x00" * P.PACKET_LEN) is None
assert P.parse_packet(pkt1[:-1]) is None

ack1 = P.build_ack(1)
assert len(ack1) == 40
assert P.parse_ack(ack1) == 1
assert P.parse_ack(pkt1) is None
assert P.parse_packet(ack1)[:3] == (P.TYPE_ACK, 1, 0)

assert P.vitals_topic("s2-node-1") == "mdp/s2-node-1/vitals"
assert P.ack_topic("s2-node-1") == "mdp/s2-node-1/ack"
assert P.status_topic("s2-node-1") == "mdp/s2-node-1/status"
assert P.node_from_vitals_topic("mdp/s2-node-1/vitals") == "s2-node-1"
assert P.node_from_vitals_topic("mdp/s2-node-1/ack") is None
assert P.node_from_vitals_topic("mdp//vitals") is None
assert P.node_from_vitals_topic("tactical/soldier/1/telemetry") is None

try:
    P.build_packet(b"short", 1, False)
    raise AssertionError("short frame should raise")
except ValueError:
    pass

# ---- accumulator behaviour ------------------------------------------------
state_db = tempfile.mktemp(suffix=".sqlite3")
verifier = FrameVerifier(psk=PSK, state_db=state_db)
fake = FakeClient()
acc = MqttAccumulator(AccumulatorConfig(ack_enabled=True), verifier, client=fake)

dispatched = []
post_outcome = {"value": HUB_OK}
reject_seq = {"value": None}


def fake_post(data):
    if data.get("seq_num") == reject_seq["value"]:
        return HUB_REJECT, "hub ingest HTTP 422: validation failed"
    if post_outcome["value"] != HUB_OK:
        return post_outcome["value"], "hub unavailable"
    dispatched.append(data)
    return HUB_OK, ""


acc._post_to_hub = fake_post

topic = P.vitals_topic("s2-node-1")

# 1. Fresh priority frame -> dispatch, then ACK on the node's ack topic.
assert acc.handle_message(topic, pkt1) is True
assert len(dispatched) == 1
assert dispatched[0]["hr_bpm"] == 82 and dispatched[0]["seq_num"] == 1
assert fake.published[-1] == ("mdp/s2-node-1/ack", P.build_ack(1), 1, False)

# 2. Replay -> no dispatch, but authentic priority replay gets an ACK.
assert acc.handle_message(topic, pkt1) is False
assert len(dispatched) == 1
assert len(fake.published) == 2
assert fake.published[-1][1] == P.build_ack(1)

# 3. Tampered fresh frame -> rejected: no dispatch, no ACK, state unchanged.
pkt2 = P.build_packet(make_frame(2), 2, True)
bad2 = bytearray(pkt2)
bad2[-1] ^= 0xFF
assert acc.handle_message(topic, bytes(bad2)) is False
assert len(dispatched) == 1
assert len(fake.published) == 2

# The untampered seq=2 frame is still accepted after the forged attempt.
assert acc.handle_message(topic, pkt2) is True
assert len(dispatched) == 2 and dispatched[1]["seq_num"] == 2
assert len(fake.published) == 3

# 4. Non-priority fresh frame -> dispatched, no application ACK.
pkt3 = P.build_packet(make_frame(3), 3, False)
assert acc.handle_message(topic, pkt3) is True
assert len(dispatched) == 3
assert len(fake.published) == 3

# 5. Hub failure -> reading is durably spooled and still ACKed; nothing
#    dispatched yet, and the node is not forced to retransmit.
post_outcome["value"] = HUB_RETRY
pkt4 = P.build_packet(make_frame(4), 4, True)
assert acc.handle_message(topic, pkt4) is True
assert len(dispatched) == 3
assert acc.outbox.count() == 1
assert len(fake.published) == 4
assert fake.published[-1] == ("mdp/s2-node-1/ack", P.build_ack(4), 1, False)

# A node retry while the reading is still queued is an authentic replay:
# ACKed again, but not spooled or dispatched twice.
assert acc.handle_message(topic, pkt4) is False
assert acc.outbox.count() == 1
assert len(dispatched) == 3

# 6. Hub recovery -> the flusher delivers the backlog exactly once.
post_outcome["value"] = HUB_OK
assert acc.flush_outbox() == 1
assert len(dispatched) == 4 and dispatched[3]["seq_num"] == 4
assert acc.outbox.count() == 0
assert acc.flush_outbox() == 0

# 7. Malformed packet / wrong topic -> ignored safely.
assert acc.handle_message(topic, b"\xa5\x02") is False
assert acc.handle_message("mdp/s2-node-1/ack", pkt1) is False
assert acc.handle_message("mdp/s2-node-1/status", b"online") is False

# 8. ACK can be disabled by config.
verifier2 = FrameVerifier(psk=PSK, state_db=":memory:")
fake2 = FakeClient()
acc2 = MqttAccumulator(AccumulatorConfig(ack_enabled=False), verifier2, client=fake2)
acc2._post_to_hub = lambda data: (HUB_OK, "")
pkt5 = P.build_packet(make_frame(5), 5, True)
assert acc2.handle_message(topic, pkt5) is True
assert fake2.published == []
acc2.close()
verifier2.close()

# 9. Spooled readings survive an accumulator restart (Hub outage across boot).
spool_dir = tempfile.mkdtemp()
outbox_path = os.path.join(spool_dir, "outbox.sqlite3")

verifier3 = FrameVerifier(psk=PSK, state_db=":memory:")
acc3 = MqttAccumulator(
    AccumulatorConfig(ack_enabled=False, outbox_db=outbox_path),
    verifier3, client=FakeClient(),
)
acc3._post_to_hub = lambda data: (HUB_RETRY, "down")
pkt6 = P.build_packet(make_frame(6), 6, True)
assert acc3.handle_message(topic, pkt6) is True
assert acc3.outbox.count() == 1
acc3.close()
verifier3.close()

delivered = []
verifier4 = FrameVerifier(psk=PSK, state_db=":memory:")
acc4 = MqttAccumulator(
    AccumulatorConfig(ack_enabled=False, outbox_db=outbox_path),
    verifier4, client=FakeClient(),
)
acc4._post_to_hub = lambda data: (delivered.append(data), (HUB_OK, ""))[1]
assert acc4.flush_outbox() == 1
assert delivered[0]["seq_num"] == 6
assert acc4.outbox.count() == 0
acc4.close()
verifier4.close()
shutil.rmtree(spool_dir, ignore_errors=True)

# 10. Permanent Hub rejection (422) -> dead-letter only that reading; the
#     next reading in the FIFO still gets delivered, and the dead row is kept
#     on disk for inspection.
dead_dir = tempfile.mkdtemp()
dead_path = os.path.join(dead_dir, "outbox.sqlite3")
verifier5 = FrameVerifier(psk=PSK, state_db=":memory:")
acc5 = MqttAccumulator(
    AccumulatorConfig(ack_enabled=False, outbox_db=dead_path),
    verifier5, client=FakeClient(),
)
acc5._post_to_hub = fake_post
post_outcome["value"] = HUB_RETRY
assert acc5.handle_message(topic, P.build_packet(make_frame(7), 7, True)) is True
assert acc5.handle_message(topic, P.build_packet(make_frame(8), 8, True)) is True
assert acc5.outbox.count() == 2
post_outcome["value"] = HUB_OK
reject_seq["value"] = 8
before = len(dispatched)
assert acc5.flush_outbox() == 1                      # seq 7 delivered
assert [d["seq_num"] for d in dispatched[before:]] == [7]
assert acc5.outbox.count() == 0                      # seq 8 left the FIFO
assert acc5.outbox.count_dead() == 1                 # ...into outbox_dead
assert acc5.outbox.stats()["dead"] == 1
# The queue is not blocked: the next reading flows normally.
assert acc5.handle_message(topic, P.build_packet(make_frame(9), 9, True)) is True
assert [d["seq_num"] for d in dispatched[before:]] == [7, 9]
reject_seq["value"] = None
acc5.close()
verifier5.close()
shutil.rmtree(dead_dir, ignore_errors=True)

# 11. Spool-write failure: no ACK and replay state NOT advanced, so the
#     node retry is accepted as fresh once the spool is writable again.
verifier6 = FrameVerifier(psk=PSK, state_db=":memory:")
fake6 = FakeClient()
acc6 = MqttAccumulator(AccumulatorConfig(ack_enabled=True), verifier6, client=fake6)
acc6._post_to_hub = lambda data: (HUB_OK, "")
pkt7 = P.build_packet(make_frame(10), 10, True)
orig_put = acc6.outbox.put


def failing_put(data):
    raise RuntimeError("disk full")


acc6.outbox.put = failing_put
assert acc6.handle_message(topic, pkt7) is False
assert fake6.published == []
assert verifier6.get_last_seq(1) is None
acc6.outbox.put = orig_put
assert acc6.handle_message(topic, pkt7) is True
assert verifier6.get_last_seq(1) == 10
assert len(fake6.published) == 1
acc6.close()
verifier6.close()

acc.close()
verifier.close()
os.remove(state_db)
print("ALL WIFI LINK TESTS PASSED")
