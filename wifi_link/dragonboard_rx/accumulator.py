"""Wi-Fi/MQTT accumulator for the DragonBoard 410c (Layer 3 receiver).

Subscribes to ``mdp/+/vitals`` on the Mosquitto broker and treats every
message payload as a 40-byte link packet wrapping a 32-byte AES-128-GCM
frame from Layer 2. For each packet:

1. Parse the link header and extract the encrypted frame.
2. Authenticate the GCM tag and peek at replay state without advancing it.
3. Persist fresh, authenticated readings to the durable outbox (see
   ``outbox.py``) so a Hub outage cannot lose them.
4. Commit the replay state only **after** the spool write succeeds.
5. Publish an application ACK to ``mdp/<node_id>/ack`` for priority frames
   once the reading is durably spooled, or for an authentic replay (to stop
   node retransmission without dispatching the duplicate).
6. POST spooled readings to the local Hub ingest endpoint, in order, with a
   background flusher retrying transient failures until the Hub accepts them.
   Permanent rejections (HTTP 400/413/422) are dead-lettered so they cannot
   block the FIFO.
7. Never ACK tampered or malformed packets.

Why the separate application ACK when MQTT already has QoS 1? A QoS 1
PUBACK only means the broker received bytes; it does not prove the hub
verified the GCM tag, accepted the reading, or stored it. The app ACK
preserves the original "tag before ACK" security property and keeps the
node retry logic identical to the previous radio transport.

Why spool before ACK and before committing replay state? If replay state
advanced before the spool write, a crash between the two would lose the
reading (a node retry would look like an authentic replay and be ACKed
without dispatch). Spool-first makes that window lossless: a crash before
the spool leaves ``last_seq`` unadvanced so the retry is accepted again;
a crash after the spool leaves the row on disk for the flusher; and the
outbox plus Hub deduplicate on ``(soldier_id, seq_num)``.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Optional

import paho.mqtt.client as mqtt

from .. import protocol as P
from .outbox import Outbox

log = logging.getLogger("wifi.accumulator")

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


# Outcomes of one Hub ingest attempt (see MqttAccumulator._post_to_hub).
HUB_OK = "ok"          # stored, or a duplicate that the Hub already has
HUB_REJECT = "reject"  # the reading itself is invalid: dead-letter it
HUB_RETRY = "retry"    # transient or config-wide failure: keep it queued

# HTTP statuses that reject this specific reading permanently.  Auth (401/403)
# and wrong-path (404) failures are configuration-wide, not data-specific:
# retrying blocks the queue (visibly, with logs) rather than discarding data.
_PERMANENT_HTTP = {400, 413, 422}


@dataclass(frozen=True)
class AccumulatorConfig:
    broker_host: str = "127.0.0.1"
    broker_port: int = 1883
    keepalive: int = 60
    client_id: str = "squad-hub-accumulator"
    vitals_topic_filter: str = P.VITALS_TOPIC_FILTER
    username: Optional[str] = None
    password: Optional[str] = None
    hub_ingest_url: str = "http://127.0.0.1:5000/ingest"
    hub_ingest_token: Optional[str] = None
    hub_timeout_s: float = 2.0
    ack_enabled: bool = True
    reconnect_delay_s: float = 5.0
    # Durable spool for verified readings. ":memory:" is for tests only:
    # production must point this at disk (main.py does).
    outbox_db: str = ":memory:"
    outbox_flush_interval_s: float = 2.0
    outbox_batch: int = 25
    # Warn when the oldest queued reading is stuck longer than this.
    outbox_warn_age_s: float = 60.0
    outbox_warn_interval_s: float = 60.0


class MqttAccumulator:
    """MQTT subscriber that verifies link packets and forwards to the Hub."""

    def __init__(self, cfg: AccumulatorConfig, verifier: Any,
                 client: Optional[Any] = None) -> None:
        self.cfg = cfg
        self.verifier = verifier
        self._connected = threading.Event()
        self._stop = threading.Event()
        self._flush_wake = threading.Event()
        self._flush_lock = threading.Lock()
        self._last_backlog_warn = 0.0
        self.outbox = Outbox(cfg.outbox_db)
        if not self.outbox.durable:
            log.warning("outbox is in-memory: ACKed readings are not durable "
                        "(set outbox_db to a file in production)")
        if client is None:
            client = mqtt.Client(client_id=cfg.client_id, clean_session=True)
            if cfg.username:
                client.username_pw_set(cfg.username, cfg.password)
        self.client = client
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    # -- paho callbacks -------------------------------------------------------
    def _on_connect(self, client, userdata, flags, rc, properties=None) -> None:
        if rc == 0:
            self._connected.set()
            result, _mid = client.subscribe(self.cfg.vitals_topic_filter, qos=1)
            if result != mqtt.MQTT_ERR_SUCCESS:
                log.warning("subscribe to %s failed rc=%s",
                            self.cfg.vitals_topic_filter, result)
            else:
                log.info("connected to %s:%d, subscribed %s",
                         self.cfg.broker_host, self.cfg.broker_port,
                         self.cfg.vitals_topic_filter)
        else:
            self._connected.clear()
            log.error("MQTT connect failed rc=%s (%s)", rc, _rc_text(rc))

    def _on_disconnect(self, client, userdata, rc, properties=None) -> None:
        self._connected.clear()
        if rc != 0:
            log.warning("unexpected MQTT disconnect rc=%s (%s)",
                        rc, _rc_text(rc))

    def _on_message(self, client, userdata, msg) -> None:
        self.handle_message(msg.topic, msg.payload)

    # -- message processing ---------------------------------------------------
    def handle_message(self, topic: str, payload: bytes) -> bool:
        """Process one vitals message.

        Returns True when a fresh, authenticated reading was accepted for
        delivery (durably spooled). A replay is ACKed for priority frames but
        returns False because it is not dispatched again.
        """
        node_id = P.node_from_vitals_topic(topic)
        if node_id is None:
            log.debug("ignored topic %s", topic)
            return False

        raw = bytes(payload)
        parsed = P.parse_packet(raw)
        if parsed is None:
            log.warning("malformed link packet from %s (%d bytes, head=%s) - ignored",
                        node_id, len(raw), raw[:8].hex())
            return False
        kind, seq, flags, frame = parsed
        if kind != P.TYPE_DATA:
            # ACKs/foreign frames on the vitals topic are not ours to handle.
            return False

        priority = bool(flags & P.FLAG_PRIORITY)

        try:
            authenticated, data = self.verifier.verify_for_ack(frame, advance=False)
        except Exception:
            log.exception("verifier error for node=%s seq=%d", node_id, seq)
            return False

        if not authenticated:
            log.warning("rejected frame node=%s seq=%d: auth failure or malformed",
                        node_id, seq)
            return False

        if data is None:
            # Authentic replay: ACK a priority frame to stop retransmission,
            # but do not dispatch or advance replay state.
            log.info("authentic replay node=%s seq=%d acknowledged; not dispatched",
                     node_id, seq)
            if priority:
                self._send_ack(node_id, seq)
            return False

        # Durable hand-off first: once spooled, the reading survives a Hub
        # outage, an accumulator crash, or a reboot. If the spool write itself
        # fails we must NOT advance replay state or ACK: the node should retry.
        try:
            self.outbox.put(data)
        except Exception:
            log.exception("outbox write failed node=%s soldier=%s seq=%s "
                          "(reading not ACKed; node will retry)",
                          node_id, data.get("soldier_id"), seq)
            return False

        # Commit replay state only AFTER the durable spool write.  A crash
        # before this point leaves last_seq unadvanced, so a retry is accepted
        # as fresh; a crash after it still has the reading on disk.  Either
        # way nothing is lost and the Hub deduplicates on (soldier, seq).
        try:
            advanced = self.verifier.commit_seq(
                data["soldier_id"], data["seq_num"]
            )
            if not advanced:
                log.debug("replay state already past node=%s seq=%d", node_id, seq)
        except Exception:
            # The reading is already durable; delivery and the ACK contract do
            # not depend on this commit succeeding, but log it loudly.
            log.exception("could not commit replay state for node=%s "
                          "soldier=%s seq=%s (reading is spooled)",
                          node_id, data.get("soldier_id"), seq)

        log.info("verified frame node=%s soldier=%d seq=%d (outbox=%d)",
                 node_id, data.get("soldier_id"), seq, self.outbox.count())

        if priority:
            self._send_ack(node_id, seq)

        # Try to deliver right away so the normal path stays low-latency; if
        # this fails the flusher retries without holding up the node's ACK.
        self.flush_outbox()
        return True

    # -- outbox delivery ------------------------------------------------------
    def flush_outbox(self) -> int:
        """Deliver spooled readings in FIFO order; stop at the first failure.

        Returns the number of readings the Hub accepted. Called inline after a
        new frame (low latency) and by the background flusher (retries).
        """
        delivered = 0
        dead = 0
        with self._flush_lock:
            for row_id, data in self.outbox.fetch(self.cfg.outbox_batch):
                outcome, detail = self._post_to_hub(data)
                if outcome == HUB_OK:
                    self.outbox.remove(row_id)
                    delivered += 1
                elif outcome == HUB_REJECT:
                    # Permanent, reading-specific rejection: dead-letter it so
                    # it cannot block everything queued behind it.
                    self.outbox.dead_letter(row_id, detail)
                    dead += 1
                    log.error("outbox dead-lettered id=%d soldier=%s seq=%s: %s",
                              row_id, data.get("soldier_id"),
                              data.get("seq_num"), detail)
                else:
                    self.outbox.mark_attempt(row_id, detail)
                    break
        if delivered:
            log.info("outbox delivered %d reading(s), %d still queued",
                     delivered, self.outbox.count())
        if dead:
            log.warning("outbox dead-lettered %d reading(s) (dead total=%d); "
                        "inspect the outbox_dead table",
                        dead, self.outbox.count_dead())
        return delivered

    def _flush_loop(self) -> None:
        while not self._stop.is_set():
            try:
                if self.outbox.count():
                    self.flush_outbox()
                    self._warn_if_backlog_stuck()
            except Exception:
                log.exception("outbox flush failed")
            self._flush_wake.wait(timeout=self.cfg.outbox_flush_interval_s)
            self._flush_wake.clear()

    def _warn_if_backlog_stuck(self) -> None:
        """Periodic warning when queued readings age past the threshold.

        The Hub has /health for its own backlog, but a stuck outbox is
        invisible there; this log is the accumulator-side signal.
        """
        stats = self.outbox.stats()
        if not stats["queued"] or stats["oldest_age_s"] < self.cfg.outbox_warn_age_s:
            return
        now = time.monotonic()
        if now - self._last_backlog_warn < self.cfg.outbox_warn_interval_s:
            return
        self._last_backlog_warn = now
        log.warning("outbox backlog stuck: %d queued, oldest %.0fs, "
                    "%d dead (Hub ingest unavailable or auth/config error?)",
                    stats["queued"], stats["oldest_age_s"], stats["dead"])

    def _post_to_hub(self, data: dict[str, Any]) -> tuple[str, str]:
        """POST one spooled reading; return ``(outcome, detail)``.

        ``HUB_OK`` (HTTP 200, including duplicate idempotent inserts),
        ``HUB_REJECT`` (the Hub says this reading is permanently invalid), or
        ``HUB_RETRY`` (unreachable, timeout, 5xx, or config-wide 401/403/404).
        """
        ctx = "soldier=%s seq=%s" % (data.get("soldier_id"), data.get("seq_num"))
        body = json.dumps(data).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.cfg.hub_ingest_token:
            headers["X-Auth-Token"] = self.cfg.hub_ingest_token
        req = urllib.request.Request(
            self.cfg.hub_ingest_url, data=body, headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=self.cfg.hub_timeout_s) as resp:
                if resp.status != 200:
                    msg = ("hub ingest HTTP %d for %s (%s)"
                           % (resp.status, ctx, self.cfg.hub_ingest_url))
                    log.error("%s", msg)
                    return HUB_RETRY, msg
        except urllib.error.HTTPError as exc:
            # The hub answers 4xx with {"status":"rejected","error": "..."};
            # surface that reason instead of a bare status code.
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace").strip()[:300]
            except Exception:
                pass
            msg = ("hub ingest HTTP %d for %s (%s): %s"
                   % (exc.code, ctx, self.cfg.hub_ingest_url,
                      detail or exc.reason))
            log.error("%s", msg)
            if exc.code in _PERMANENT_HTTP:
                return HUB_REJECT, msg
            return HUB_RETRY, msg
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            msg = ("hub ingest unreachable for %s (%s): %s"
                   % (ctx, self.cfg.hub_ingest_url, exc))
            log.error("%s", msg)
            return HUB_RETRY, msg
        log.debug("hub accepted %s", ctx)
        return HUB_OK, ""

    def _send_ack(self, node_id: str, seq: int) -> None:
        if not self.cfg.ack_enabled:
            return
        topic = P.ack_topic(node_id)
        info = self.client.publish(topic, P.build_ack(seq), qos=1, retain=False)
        rc = getattr(info, "rc", 0)
        if rc != 0:
            log.warning("ACK publish failed rc=%s (%s) node=%s seq=%d",
                        rc, _rc_text(rc), node_id, seq)
        else:
            log.info("ACK sent node=%s seq=%d", node_id, seq)

    # -- lifecycle ------------------------------------------------------------
    def run_forever(self) -> None:
        """Connect with retry, run paho's network loop until stop()."""
        self.client.reconnect_delay_set(
            min_delay=1,
            max_delay=int(max(1.0, self.cfg.reconnect_delay_s * 4)),
        )
        while not self._stop.is_set():
            try:
                self.client.connect(
                    self.cfg.broker_host, self.cfg.broker_port, self.cfg.keepalive
                )
                self.client.loop_start()
                break
            except OSError as exc:
                log.warning("broker unreachable at %s:%d (%s); retry in %.1fs",
                            self.cfg.broker_host, self.cfg.broker_port,
                            exc, self.cfg.reconnect_delay_s)
                self._stop.wait(self.cfg.reconnect_delay_s)

        if self._stop.is_set():
            return

        flusher = threading.Thread(
            target=self._flush_loop, name="outbox-flusher", daemon=True
        )
        flusher.start()
        log.info("outbox flusher started (db=%s, %d queued, %d dead)",
                 self.cfg.outbox_db, self.outbox.count(),
                 self.outbox.count_dead())

        try:
            self._stop.wait()
        finally:
            self._flush_wake.set()
            flusher.join(timeout=max(1.0, self.cfg.hub_timeout_s + 1.0))
            self.client.loop_stop()
            try:
                self.client.disconnect()
            except Exception:
                pass

    def close(self) -> None:
        """Release the spool handle (call after ``run_forever`` returns)."""
        self.outbox.close()

    def stop(self) -> None:
        self._stop.set()
        self._flush_wake.set()
