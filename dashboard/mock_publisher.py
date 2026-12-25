#!/usr/bin/env python3
"""
Standalone mock MQTT publisher for the Tactical IoHT Command Dashboard.

Simulates 3 soldier nodes publishing telemetry every 2s, injecting alerts,
setting the hub LWT to ONLINE, and replaying occasional buffered data.

Usage:
    pip install paho-mqtt
    python mock_publisher.py --host localhost --port 1883

No hardware required.
"""
import argparse
import json
import random
import signal
import sys
import time

import paho.mqtt.client as mqtt

HUB_TOPIC = "tactical/hub/status"

SOLDIERS = [
    {"id": "0137", "hr": 82, "spo2": 98},   # stable
    {"id": "0214", "hr": 108, "spo2": 95},  # borderline / warning
    {"id": "0301", "hr": 150, "spo2": 90},  # critical
]


class Node:
    def __init__(self, cfg):
        self.id = cfg["id"]
        self.hr = cfg["hr"]
        self.spo2 = cfg["spo2"]
        self.battery = random.randint(40, 100)
        self.rssi = random.randint(-105, -70)
        self.snr = round(random.uniform(6, 14), 1)
        self.severity = "NORMAL"
        self.is_buffered = False
        self.replay_remaining = 0

    def step(self):
        # Gentle random walk around baseline.
        self.hr = max(35, min(180, self.hr + random.randint(-3, 3)))
        self.spo2 = max(82, min(100, self.spo2 + random.randint(-1, 1)))
        self.battery = max(1, self.battery - random.choice([0, 0, 1]))
        self.rssi = max(-120, min(-60, self.rssi + random.randint(-2, 2)))
        self.snr = round(max(0, min(20, self.snr + random.uniform(-0.8, 0.8))), 1)

        if self.hr >= 160 or self.hr <= 45 or self.spo2 < 92:
            self.severity = "CRITICAL"
        elif self.hr > 110 or self.spo2 <= 94:
            self.severity = "WARNING"
        else:
            self.severity = "NORMAL"

        # Occasionally replay 3 buffered points (simulates offline recovery).
        if self.replay_remaining > 0:
            self.replay_remaining -= 1
            self.is_buffered = True
        else:
            self.is_buffered = False
            if random.random() < 0.02:
                self.replay_remaining = 3
                self.is_buffered = True

    def telemetry(self):
        return {
            "soldier_id": self.id,
            "timestamp": int(time.time()),          # epoch seconds
            "hr_bpm": self.hr,
            "spo2_pct": self.spo2,
            "battery_pct": self.battery,
            "node_alert_flag": 2 if self.severity == "CRITICAL" else (1 if self.severity == "WARNING" else 0),
            "rssi": self.rssi,
            "snr": self.snr,
            "severity": self.severity,
            "is_buffered": self.is_buffered,
        }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--interval", type=float, default=2.0)
    args = ap.parse_args()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="mock-tactical-publisher")

    # LWT: hub automatically reports OFFLINE if this script dies.
    client.will_set(HUB_TOPIC, "OFFLINE", qos=1, retain=True)

    def on_connect(c, userdata, flags, reason_code, properties=None):
        print(f"[-connected] reason={reason_code}")
        c.publish(HUB_TOPIC, "ONLINE", qos=1, retain=True)

    client.on_connect = on_connect
    client.connect(args.host, args.port, keepalive=60)
    client.loop_start()

    nodes = [Node(c) for c in SOLDIERS]

    def stop(*_):
        print("\n[shutdown] publishing hub OFFLINE (LWT)")
        client.publish(HUB_TOPIC, "OFFLINE", qos=1, retain=True)
        client.loop_stop()
        client.disconnect()
        sys.exit(0)

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    print(f"Publishing to {args.host}:{args.port} every {args.interval}s — Ctrl+C to stop")

    try:
        tick = 0
        while True:
            for node in nodes:
                node.step()
                client.publish(
                    f"tactical/soldier/{node.id}/telemetry",
                    json.dumps(node.telemetry()),
                    qos=0,
                )
                # Inject an alert on transitions / occasionally.
                if node.severity != "NORMAL" and (tick % 3 == 0):
                    client.publish(
                        f"tactical/soldier/{node.id}/alerts",
                        json.dumps({
                            "soldier_id": node.id,
                            "severity": node.severity,
                            "message": (
                                "Sustained elevated heart rate"
                                if node.hr > 110
                                else "Low SpO2 — possible hypoxia"
                            ),
                            "hr_bpm": node.hr,
                            "spo2_pct": node.spo2,
                            "timestamp": int(time.time()),
                            "is_buffered": node.is_buffered,
                        }),
                        qos=0,
                    )
            tick += 1
            time.sleep(args.interval)
    except KeyboardInterrupt:
        stop()


if __name__ == "__main__":
    main()
