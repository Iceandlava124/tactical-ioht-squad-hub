"""MQTT store-and-forward worker built on paho-mqtt.

Key correctness points
----------------------
1. LWT: ``tactical/hub/status`` = "offline" (retained) is registered at
   connect time; "online" (retained) is published once CONNACK arrives.
2. Chronological replay: rows are fetched ordered by id (monotonic insert
   order, which matches ingestion time) and published one batch at a time.
3. ``is_buffered``: true for rows that were already persisted when the worker
   (re)connected (a replayed offline backlog), false for readings that arrived
   live afterwards.  The flag is computed from a per-connection replay ceiling.
4. Ack-based syncing: ``synced=1`` is written only in ``on_publish`` after the
   broker acknowledges the QoS 1 PUBLISH.  A pending dict maps paho's mid back
   to (row_id, topic, payload) until the ACK arrives.
5. Gating: ``connected`` is set in ``on_connect``/``on_disconnect`` so no
   publish is attempted while offline.  ``loop_start`` drives the network loop
   in a background thread.
"""
from __future__ import annotations

import json
import logging
import threading
from typing import Any

import paho.mqtt.client as mqtt

from .config import Config
from .rules import is_alert
from .store import Store

log = logging.getLogger("hub.mqtt")

# paho 1.x CONNACK return codes -> human-readable reason (for bench logs).
_CONNACK = {
    1: "unacceptable protocol version",
    2: "client id rejected",
    3: "broker unavailable",
    4: "bad username/password",
    5: "not authorised",
}


def _rc_text(rc: int) -> str:
    return _CONNACK.get(int(rc), "unknown")


def build_payload(row: dict[str, Any], is_buffered: bool) -> str:
    """Serialize a reading into the exact telemetry JSON schema."""
    return json.dumps({
        "soldier_id": row["soldier_id"],
        "timestamp": row["timestamp"],
        "hr_bpm": row["hr_bpm"],
        "spo2_pct": row["spo2_pct"],
        "battery_pct": row["battery_pct"],
        "node_alert_flag": row["node_alert_flag"],
        "rssi": row["rssi"],
        "snr": row["snr"],
        "severity": row["severity"],
        "is_buffered": is_buffered,
    }, separators=(",", ":"))


class MQTTWorker:
    def __init__(self, config: Config, store: Store) -> None:
        self.cfg = config
        self.store = store
        self._connected = threading.Event()
        self._stop = threading.Event()
        self._pending_lock = threading.Lock()
        self._pending: dict[int, tuple[int, str, str]] = {}
        # A row is "buffered" if it was already persisted when we (re)connected.
        # ``_replay_ceiling`` is the highest row id present at CONNACK; every row
        # with id <= ceiling is a replay (is_buffered=true).  Rows inserted after
        # the ceiling are live (is_buffered=false).  This survives boot/reconnect
        # correctly because the ceiling is captured from the DB at connect time.
        self._replay_ceiling = 0
        self._ceiling_lock = threading.Lock()

        client_id = config.mqtt_client_id
        self.client = mqtt.Client(client_id=client_id, clean_session=True)
        if config.mqtt_username:
            self.client.username_pw_set(config.mqtt_username, config.mqtt_password)

        # Last Will and Testament: offline, retained.
        self.client.will_set(
            config.status_topic, payload="OFFLINE", qos=1, retain=True
        )
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_publish = self._on_publish

    # -- paho callbacks -------------------------------------------------------
    def _on_connect(self, client, userdata, flags, rc, properties=None) -> None:
        if rc == 0:
            # Capture the backlog ceiling at connect time: everything currently
            # in SQLite is a replay; anything inserted afterwards is live.
            with self._ceiling_lock:
                self._replay_ceiling = self.store.max_id()
            self._connected.set()
            client.publish(self.cfg.status_topic, "ONLINE", qos=1, retain=True)
            log.info("connected to %s:%s (replay ceiling=%d)",
                     self.cfg.mqtt_host, self.cfg.mqtt_port, self._replay_ceiling)
        else:
            self._connected.clear()
            log.error("MQTT connect failed rc=%s (%s)", rc, _rc_text(rc))

    def _on_disconnect(self, client, userdata, rc, properties=None) -> None:
        self._connected.clear()
        # Clear pending ACKs: those messages will be republished from SQLite
        # because their synced flag was never set.
        with self._pending_lock:
            pending_count = len(self._pending)
            self._pending.clear()
        if rc != 0:
            log.warning("unexpected MQTT disconnect rc=%s (%s); %d pending cleared",
                        rc, _rc_text(rc), pending_count)

    def _on_publish(self, client, userdata, mid) -> None:
        """Broker acknowledged a QoS 1 publish -> safe to mark synced."""
        with self._pending_lock:
            item = self._pending.pop(mid, None)
        if item is None:
            # e.g. the retained status message, or a late ACK after reconnect.
            log.debug("PUBACK for unknown mid=%d (status/late ACK)", mid)
            return
        row_id, topic, _payload = item
        if row_id:  # 0 == alert mirror, which has no sync state of its own
            self.store.mark_synced(row_id)
        if self.cfg.verbose:
            log.debug("acked mid=%d row=%d topic=%s", mid, row_id, topic)

    # -- connection management ----------------------------------------------
    def start(self) -> None:
        """Connect (retry loop) and launch paho's network thread."""
        # Let paho transparently reconnect with bounded exponential backoff
        # after an unexpected drop; on_connect re-captures the replay ceiling.
        self.client.reconnect_delay_set(
            min_delay=1, max_delay=int(max(1, self.cfg.reconnect_delay * 4))
        )
        while not self._stop.is_set():
            try:
                self.client.connect(
                    self.cfg.mqtt_host, self.cfg.mqtt_port, self.cfg.mqtt_keepalive
                )
                self.client.loop_start()
                return
            except OSError as exc:
                log.warning("broker unreachable (%s); retry in %.1fs",
                            exc, self.cfg.reconnect_delay)
                self._stop.wait(self.cfg.reconnect_delay)
        raise RuntimeError("worker stopped before connection established")

    def stop(self) -> None:
        self._stop.set()
        self._connected.clear()
        self.client.loop_stop()
        self.client.disconnect()

    # -- forwarding loop -----------------------------------------------------
    def run_forever(self) -> None:
        """Background loop: publish unsynced rows in chronological order."""
        self.start()
        try:
            while not self._stop.is_set():
                if not self._connected.is_set():
                    self._stop.wait(self.cfg.reconnect_delay)
                    # paho's automatic reconnect handles re-establishing; when
                    # it reconnects, on_connect publishes the retained online.
                    continue
                self._publish_batch()
                self._stop.wait(self.cfg.publish_interval)
        finally:
            self.stop()

    def _publish_batch(self) -> None:
        rows = self.store.fetch_unsynced(self.cfg.batch_size)
        if not rows:
            return

        with self._ceiling_lock:
            ceiling = self._replay_ceiling

        published = 0
        for row in rows:
            row_id = row["id"]
            # Buffered if it was already persisted at connect time (replay of
            # an offline backlog); live if inserted after we reconnected.
            is_buffered = row_id <= ceiling
            payload = build_payload(row, is_buffered)
            self.store.mark_attempt(row_id)
            topic = self.cfg.telemetry_topic(row["soldier_id"])

            # Telemetry for every reading (QoS 1).
            info = self.client.publish(topic, payload, qos=1, retain=False)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                # Leave synced=0: the row is retried on the next loop/batch.
                log.error("publish failed rc=%s (%s) row=%d topic=%s",
                          info.rc, _rc_text(info.rc), row_id, topic)
                continue
            with self._pending_lock:
                self._pending[info.mid] = (row_id, topic, payload)
            published += 1

            # Alerts topic mirrors WARNING/CRITICAL readings (QoS 1).
            if is_alert(row["severity"]):
                alert_topic = self.cfg.alerts_topic(row["soldier_id"])
                ainfo = self.client.publish(
                    alert_topic, payload, qos=1, retain=False
                )
                if ainfo.rc != mqtt.MQTT_ERR_SUCCESS:
                    log.error("alert publish failed rc=%s (%s) row=%d topic=%s",
                              ainfo.rc, _rc_text(ainfo.rc), row_id, alert_topic)
                else:
                    # synced is tied to the telemetry ACK; the alert mirror uses
                    # a separate mid that needs no row state.
                    with self._pending_lock:
                        self._pending[ainfo.mid] = (0, alert_topic, payload)

            log.debug("published row=%d soldier=%d severity=%s buffered=%s",
                      row_id, row["soldier_id"], row["severity"], is_buffered)

        if published:
            remaining = self.store.count_unsynced()
            if any(row["id"] <= ceiling for row in rows):
                # A replay batch is worth an INFO line: it proves the offline
                # backlog is draining after a broker outage.
                log.info("replayed %d buffered row(s), %d still unsynced",
                         published, remaining)
            else:
                log.debug("published %d row(s), %d still unsynced",
                          published, remaining)

        with self._pending_lock:
            pending = len(self._pending)
        if pending > 200:
            log.warning("%d publishes awaiting PUBACK; broker not acking?",
                        pending)

        # Bound disk usage on long outages.
        trimmed = self.store.trim(self.cfg.max_backlog)
        if trimmed:
            log.info("trimmed %d synced rows (retention)", trimmed)

    # Expose backlog for the health endpoint.
    @property
    def backlog(self) -> int:
        return self.store.count_unsynced()
