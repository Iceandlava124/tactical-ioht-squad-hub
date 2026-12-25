# Requirements Specification — Tactical IoHT MVP

## 1. Functional requirements

### Layer 1 — ESP32-S2 soldier node
| ID | Requirement |
|----|-------------|
| L1-01 | Read MAX30102 HR and SpO2 at 100 samples/s with a 100-sample window. |
| L1-02 | Estimate battery percentage from the ADC divider. |
| L1-03 | Build a packed 10-byte `TelemetryPayload` in little-endian order. |
| L1-04 | Classify vitals into NORMAL / WARNING / CRITICAL. |
| L1-05 | Transmit routine telemetry every 10 s; transmit escalations immediately. |
| L1-06 | Light-sleep between routine intervals; skip sleep on escalation. |

### Layer 2 — Security
| ID | Requirement |
|----|-------------|
| L2-01 | Encrypt the 10-byte telemetry with AES-128-GCM. |
| L2-02 | Build the 32-byte frame: header(6) + ciphertext(10) + tag(16). |
| L2-03 | Derive the 12-byte nonce from soldier_id + seq_num + 6 zero bytes. |
| L2-04 | Use bytes 0–5 as AAD. |
| L2-05 | Use a persistent monotonic 32-bit sequence; never reuse a nonce. |
| L2-06 | Authenticate before accepting or ACKing; reject `seq_num <= last_seq`. |
| L2-07 | Persist `last_seq` across hub reboots. |

### Layer 3 — Wi-Fi/MQTT link
| ID | Requirement |
|----|-------------|
| L3-01 | Node connects to a 2.4 GHz Wi-Fi network (WPA2) and MQTT 3.1.1 broker on the DragonBoard 410c (TCP 1883). |
| L3-02 | Node publishes a 40-byte DATA packet (32-byte AEAD frame plus 8-byte header with 32-bit LE seq) to `mdp/<node_id>/vitals` at QoS 1. |
| L3-03 | Node publishes retained `online` and registers retained LWT `offline` on `mdp/<node_id>/status` (QoS 1). |
| L3-04 | Accumulator subscribes to `mdp/+/vitals`, verifies GCM (read-only replay check), persists accepted readings to a durable outbox, commits replay state, forwards them to Hub ingest in order with retry, and publishes a 40-byte ACK packet to `mdp/<node_id>/ack` for priority frames. |
| L3-05 | Priority frames wait for the application ACK; up to 3 attempts with jittered backoff inside the 10 s alert budget. |
| L3-06 | Accumulator ACKs only authenticated frames, after durable spooling and replay-state commit (or for an authentic replay); tampered/malformed frames get no ACK and never advance replay state. |
| L3-07 | A Hub outage, accumulator crash, or restart must not lose a spooled reading; the backlog drains when ingest recovers. Permanent reading-specific rejections (HTTP 400/413/422) are moved to `outbox_dead` rather than blocking the FIFO. |

### Layer 4 — Squad hub
| ID | Requirement |
|----|-------------|
| L4-01 | Validate all incoming fields and ranges. |
| L4-02 | Persist every valid reading in SQLite WAL with `synced=0`. |
| L4-03 | Assign severity NORMAL / WARNING / CRITICAL. |
| L4-04 | Publish JSON to telemetry and alert topics at QoS 1. |
| L4-05 | Set `synced=1` only after paho `on_publish`. |
| L4-06 | Register retained LWT `OFFLINE`; publish retained `ONLINE`. |
| L4-07 | Replay buffered rows in chronological order with `is_buffered=true`. |
| L4-08 | Treat `(soldier_id, seq_num)` as an idempotency key so accumulator retries cannot duplicate a reading. |
| L4-09 | Steady-state RAM below 100 MB. |

### Layer 5 — Dashboard
| ID | Requirement |
|----|-------------|
| L5-01 | Subscribe to telemetry, alerts, and hub status topics. |
| L5-02 | Parse all telemetry JSON keys with the documented types. |
| L5-03 | Show hub ONLINE/OFFLINE status and replay counters. |
| L5-04 | Show alert banner, audio tone, and alert history. |
| L5-05 | Connect over MQTT over WebSockets on port 9001. |

## 2. Non-functional requirements
| ID | Requirement |
|----|-------------|
| NFR-01 | No ML/heavy frameworks on the hub. |
| NFR-02 | Python 3 stdlib HTTP server for ingestion. |
| NFR-03 | WAL mode for both reading state DB and replay-state DB. |
| NFR-04 | Schema-bounded backlog retention. |
| NFR-05 | Configuration via environment variables. |
| NFR-06 | systemd auto-start and restart-on-failure. |

## 3. Acceptance criteria
See `TEST_PLAN.md` and the 5-step bring-up checklist in `INTEGRATION_AUDIT.md`.
