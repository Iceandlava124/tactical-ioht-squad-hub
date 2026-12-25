# Tactical IoHT MVP — Project Overview

## What it is

A five-layer field-monitoring MVP that collects soldier vitals, authenticates and encrypts telemetry, transports it over Wi-Fi/MQTT (ESP32-S2 nodes → Mosquitto on the DragonBoard 410c), stores it offline on the ARM64 hub, publishes it through MQTT, and displays it on a laptop dashboard.

## Data path

1. ESP32-S2 + MAX30102 acquire HR, SpO2, battery, and node alert.
2. A packed 10-byte telemetry payload is AES-128-GCM encrypted.
3. A 40-byte link packet carries the 32-byte AEAD frame plus a 32-bit ACK sequence as the MQTT payload of `mdp/<node_id>/vitals`.
4. DragonBoard accumulator verifies GCM and does a read-only replay check, spools the reading durably, commits replay state, then ACKs (priority) and forwards.
5. The accumulator's outbox forwards to the Hub, which validates vitals ranges and deduplicates on `(soldier_id, seq_num)`; permanently invalid readings go to `outbox_dead` instead of blocking the queue.
6. SQLite buffers every valid reading.
7. QoS 1 MQTT publishes telemetry and alert topics.
8. The laptop dashboard subscribes over WebSockets and shows operator status.

## Engineering priorities

- Security: tag before ACK, persistent replay state, no nonce reuse.
- Reliability: durable outbox before ACK, SQLite first, MQTT store-and-forward, retained LWT.
- Latency: priority frames immediate, ≤1.5 s app-ACK wait per attempt, 3 retries.
- RAM: keep DragonBoard hub under 100 MB RSS.
- Compatibility: one payload layout, one link framing, one MQTT contract.

## Project folder map

- `src/` + `lora_aead.*` — soldier firmware and AEAD
- `wifi_link/` — Wi-Fi/MQTT link protocol, ESP32-S2 node sketch, DragonBoard accumulator
- `security/` — Python verifier, vectors, replay tests
- `hub/` — ingest, SQLite, MQTT, systemd service
- `dashboard/` — React/MQTT command UI
- `docs/` — charter, requirements, risks, ADRs, test, runbook
- `tests/` — hub and Wi-Fi link integration smoke tests

## Project status

| Area | Status |
|------|--------|
| Source structure | Complete |
| Python tests | Pass |
| Dashboard build | Pass |
| Security golden vectors | Pass |
| ESP32 hardware test | Pending |
| Real Wi-Fi/MQTT ACK bench | Pending |
| Offline broker replay bench | Pending |
| 10 s latency measurement | Pending |
| RAM <100 MB measurement | Pending |

## Safe-use notice

This is an engineering MVP, not a clinically validated device. It must not replace emergency medical care or professional monitoring.
