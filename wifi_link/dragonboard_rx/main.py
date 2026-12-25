#!/usr/bin/env python3
"""DragonBoard 410c Wi-Fi/MQTT accumulator entry point.

Usage:
    python3 -m wifi_link.dragonboard_rx.main --host 127.0.0.1 --port 1883

Environment:
    MDP_PSK_HEX      16-byte PSK as hex (fallback: LORA_PSK_HEX for legacy tools)
    MDP_STATE_DB     replay-state SQLite path
                     (default /var/lib/squad-hub/telemetry_state.sqlite3)
    MDP_OUTBOX_DB    durable spool for verified readings awaiting the Hub
                     (default: telemetry_outbox.sqlite3 beside MDP_STATE_DB)
    HUB_INGEST_URL   default http://127.0.0.1:5000/ingest
    HUB_INGEST_TOKEN optional shared secret (X-Auth-Token)
    MDP_MQTT_HOST / MDP_MQTT_PORT / MDP_MQTT_USER / MDP_MQTT_PASS
"""
from __future__ import annotations

import argparse
import logging
import os
import signal
import sys

try:
    from .accumulator import AccumulatorConfig, MqttAccumulator
except ImportError:  # pragma: no cover - direct script execution fallback
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))))
    from wifi_link.dragonboard_rx.accumulator import AccumulatorConfig, MqttAccumulator

log = logging.getLogger("wifi.hub")


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def default_outbox_path(state_db: str) -> str:
    """Put the outbox beside the replay state unless explicitly overridden."""
    if state_db == ":memory:":
        return ":memory:"
    parent = os.path.dirname(state_db)
    return os.path.join(parent, "telemetry_outbox.sqlite3") if parent \
        else "telemetry_outbox.sqlite3"


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="DragonBoard 410c Wi-Fi/MQTT accumulator"
    )
    p.add_argument("--host", default=os.environ.get("MDP_MQTT_HOST", "127.0.0.1"),
                   help="MQTT broker host (default 127.0.0.1)")
    p.add_argument("--port", type=int,
                   default=_env_int("MDP_MQTT_PORT", 1883),
                   help="MQTT broker TCP port (default 1883)")
    p.add_argument("--client-id",
                   default=os.environ.get("MDP_MQTT_CLIENT_ID", "squad-hub-accumulator"))
    p.add_argument("--topic",
                   default=os.environ.get("MDP_VITALS_TOPIC", "mdp/+/vitals"),
                   help="vitals topic filter (default mdp/+/vitals)")
    p.add_argument("--hub-url",
                   default=os.environ.get("HUB_INGEST_URL", "http://127.0.0.1:5000/ingest"))
    p.add_argument("--psk-hex",
                   default=(os.environ.get("MDP_PSK_HEX")
                            or os.environ.get("LORA_PSK_HEX", "")))
    p.add_argument("--state-db",
                   default=(os.environ.get("MDP_STATE_DB")
                            or os.environ.get("LORA_STATE_DB")
                            or "/var/lib/squad-hub/telemetry_state.sqlite3"))
    p.add_argument("--outbox-db",
                   default=os.environ.get("MDP_OUTBOX_DB"),
                   help="durable spool (default: beside --state-db)")
    p.add_argument("--no-ack", action="store_true")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args()
    if not args.outbox_db:
        args.outbox_db = default_outbox_path(args.state_db)
    return args


def build_verifier(args: argparse.Namespace):
    from security.aead import FrameVerifier

    psk_hex = (args.psk_hex or "").strip()
    if not psk_hex:
        raise RuntimeError("MDP_PSK_HEX is required (16-byte PSK, hex-encoded)")
    try:
        psk = bytes.fromhex(psk_hex)
    except ValueError as exc:
        raise RuntimeError(f"MDP_PSK_HEX is not valid hex: {exc}") from None
    if len(psk) != 16:
        raise RuntimeError(f"MDP_PSK_HEX must decode to 16 bytes, got {len(psk)}")
    return FrameVerifier(psk=psk, state_db=args.state_db)


def main() -> int:
    args = parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    try:
        verifier = build_verifier(args)
    except Exception as exc:
        log.error("configuration error: %s", exc)
        return 1

    cfg = AccumulatorConfig(
        broker_host=args.host,
        broker_port=args.port,
        client_id=args.client_id,
        vitals_topic_filter=args.topic,
        username=os.environ.get("MDP_MQTT_USER") or None,
        password=os.environ.get("MDP_MQTT_PASS") or None,
        hub_ingest_url=args.hub_url,
        hub_ingest_token=os.environ.get("HUB_INGEST_TOKEN") or None,
        ack_enabled=not args.no_ack,
        outbox_db=args.outbox_db,
    )
    acc = MqttAccumulator(cfg, verifier)
    log.info("broker=%s:%d subscribe=%s", cfg.broker_host, cfg.broker_port,
             cfg.vitals_topic_filter)
    log.info("hub ingest=%s ack=%s outbox=%s",
             cfg.hub_ingest_url, "on" if cfg.ack_enabled else "off",
             cfg.outbox_db)

    def handle_signal(signum, frame):
        log.info("signal %d received, stopping", signum)
        acc.stop()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    try:
        acc.run_forever()
    finally:
        acc.close()
        verifier.close()
        log.info("Accumulator stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
