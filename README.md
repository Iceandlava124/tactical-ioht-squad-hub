# Tactical IoHT MVP — Squad Hub

**Quick start (GitHub):** Python >= 3.10, `pip install -e ".[security]"`, then
`python -m unittest discover -s tests -v`. See [CONTRIBUTING.md](CONTRIBUTING.md)
and [docs/DRAGONBOARD_410C_SETUP.md](docs/DRAGONBOARD_410C_SETUP.md) for the
full DragonBoard 410c + ESP32 bench bring-up. **Bench-only defaults** (anonymous
broker, deterministic PSK, Wi‑Fi placeholders) are documented in `.env.example`;
replace them before any real deployment.

**How to study:** [First-Year Primer](docs/roles/00-first-year-primer.md) →
your [Role Handbook](docs/roles/README.md) → [Step-by-Step Crash Course](docs/LEARNING_PATH.md).

**Project documentation:** [docs/README.md](docs/README.md)  
**Document index:** [docs/DOCUMENT_INDEX.md](docs/DOCUMENT_INDEX.md)  
**Final structure:** [STRUCTURE.md](STRUCTURE.md)

Headless, low-RAM system for a soldier telemetry pipeline. The active link is
**Wi‑Fi + MQTT**: the two ESP32-S2 nodes publish over a 2.4 GHz hotspot to a
Mosquitto broker running on the DragonBoard 410c. (The earlier LoRa radio path
was retired after the SX1276 shields failed SPI bring-up.)

```
ESP32-S2 + MAX30102 -> AES-128-GCM -> Wi-Fi/MQTT -> DragonBoard 410c -> MQTT -> Laptop dashboard
      Layer 1            Layer 2         Layer 3          Layer 4         MQTT       Layer 5
```

This repository is organized as a set of Python packages plus firmware sources:

```
hub/                       Layer 4: ingestion, validation, rules, SQLite, MQTT forwarder
security/                  Layer 2: AEAD verifier, replay protection, golden vectors
wifi_link/                 Layer 3: shared protocol + DragonBoard 410c accumulator package
wifi_link/esp32_s2_node/   Layer 3: ESP32-S2 Wi-Fi/MQTT transmitter sketch (FreeRTOS)
wifi_link/dragonboard_rx/  Layer 3: MQTT accumulator (verify -> spool -> commit -> ACK -> hub)
src/                       Layer 1: ESP32 firmware and AEAD integration adapter
dashboard/                 Layer 5: React MQTT dashboard and Mosquitto config
deploy/                    systemd unit
tests/                     hub + Wi-Fi link test suites
pyproject.toml             editable install + console entry points
```

Root-level modules `verifier.py`, `test_verifier.py`, `test_vectors.py`, and
`gen_vectors.py` are compatibility shims. New code should import from
`security`, `hub`, or `wifi_link` (the Layer 2 C/Python crypto files keep their
historical `lora_aead.*` names so existing vectors and tools keep working).

---

## 1. Wire format

### Telemetry payload — 10 bytes, little-endian

| Bytes | Field        | Type        |
|-------|--------------|-------------|
| 0–1   | soldier_id   | uint16 LE   |
| 2–5   | timestamp    | uint32 LE   |
| 6     | hr_bpm       | uint8       |
| 7     | spo2_pct     | uint8       |
| 8     | battery_pct  | uint8       |
| 9     | alert_flag   | uint8       |

`alert_flag`: `0=NORMAL`, `1=WARNING`, `2=CRITICAL`.

The C struct in `src/payload.h` is packed to exactly 10 bytes and explicitly
serialized into the above layout by `payload_serialize_le()`. Python decodes it
with `struct.Struct("<HI4B")`.

### AES-128-GCM frame — 32 bytes

| Bytes   | Field      | Type       | Notes                      |
|---------|------------|------------|----------------------------|
| 0–1     | soldier_id | uint16 LE  | cleartext, covered by AAD  |
| 2–5     | seq_num    | uint32 LE  | cleartext, covered by AAD  |
| 6–15    | ciphertext | 10 bytes   | encrypted telemetry        |
| 16–31   | tag        | 16 bytes   | GCM authentication tag     |

Nonce: `soldier_id(2 LE) || seq_num(4 LE) || 00 00 00 00 00 00` (12 bytes).  
AAD: frame bytes `0..5` (6 bytes).  
PSK: 16-byte AES-128 key (`MDP_PSK_HEX` on the hub).

### Link packet — 40 bytes (MQTT binary payload)

| Bytes   | Field       | Type         |
|---------|-------------|--------------|
| 0       | magic       | `0xA5`       |
| 1       | type        | DATA / ACK   |
| 2–5     | seq_num     | uint32 LE    |
| 6       | flags       | priority bit |
| 7       | reserved    | 0            |
| 8–39    | AEAD frame  | 32 bytes     |

`0x01 = DATA`, `0x02 = ACK`; priority is bit 0 of byte 6.

The 40-byte packet is the binary MQTT payload of `mdp/<node_id>/vitals`.
Application ACKs are the same 40-byte layout with type ACK (zeroed frame) on
`mdp/<node_id>/ack`, matching the 32-bit `seq_num` in the AEAD frame. TCP/MQTT
handles transport integrity; there is no hardware CRC — the AES-GCM tag remains
the end-to-end authentication check. MQTT QoS 1 duplicates are absorbed by the
Layer 2 replay check.

---

## 2. Wi-Fi / MQTT link settings

| Setting | Value |
|---------|-------|
| Link | Wi-Fi 2.4 GHz (ESP32-S2 is 2.4 GHz only) — set the phone hotspot to 2.4 GHz + WPA2 |
| Broker | Mosquitto on the DragonBoard 410c — TCP `1883`, WebSocket `9001` (`dashboard/mosquitto.conf`) |
| Node vitals | `mdp/<node_id>/vitals`, binary 40-byte DATA packet, QoS 1, not retained |
| Node status | `mdp/<node_id>/status`, retained `online`; broker LWT publishes retained `offline` (QoS 1) |
| Application ACK | `mdp/<node_id>/ack`, 40-byte ACK packet, QoS 1 |
| Hub → dashboard | `tactical/soldier/<id>/telemetry`, `tactical/soldier/<id>/alerts`, `tactical/hub/status` |
| Priority retry | up to 3 attempts, ≤1.5 s wait per attempt, jittered backoff, inside the 10 s alert budget |

Constants live in `wifi_link/protocol.h` (C firmware) and
`wifi_link/protocol.py` (Python accumulator/tests). Both are authoritative
mirrors of the 40-byte layout and topic names.

---

## 3. Security behavior

- `security.aead.FrameVerifier` checks GCM authentication before replay state.
- Replay state is stored in SQLite (`node_state`) and survives hub reboots.
- A replayed frame is valid cryptographically but does not advance `last_seq`.
- For link ACK purposes, `verify_for_ack()` distinguishes:
  - new authentic frame → spool durably for Hub dispatch, ACK if priority
  - authentic replay → ACK priority frame but do not dispatch (stops node retransmission)
  - bad tag / malformed → do not ACK and do not advance state
- The AES-GCM frame stays end-to-end above the broker: Mosquitto routes
  ciphertext and never needs the PSK.
- MQTT QoS 1 `PUBACK` only proves the broker received the bytes. The
  application ACK on `mdp/<node_id>/ack` proves the accumulator verified the
  frame and durably accepted it for Hub delivery (the outbox guarantees the
  forward even if the Hub is briefly down).

### Bench-only assumptions

Accepted for bench validation only; must be closed before field or production
use (tracked in `docs/RISK_REGISTER.md`):

| Assumption | Bench stance | Production requirement |
|---|---|---|
| Open broker (anonymous, plaintext TCP 1883 / WS 9001) | Accepted on a dedicated hotspot | Broker auth/TLS; restrict `tactical/#` and `mdp/#` |
| Shared hardcoded bench PSK (`000102…0f`) | Accepted | Per-device keys in secure storage/eFuse; rotate bench key |
| Node timestamp is uptime seconds, not epoch | Accepted (alert times show 1970) | NTP wall-clock timestamp |
| Single phone hotspot (2.4 GHz WPA2) | Accepted | Managed AP / multi-node network, reserved addresses |
| No node-side store-and-forward | Accepted; offline node drops samples (including a critical alert after its 3 ACK retries) | Node-side buffer or documented loss budget |
| Sensing uncalibrated (simulator or MAX30102 + Maxim algorithm) | Accepted; alerts are not clinical | Sensor validation/calibration |
| ACK packet is unauthenticated | Accepted | Authenticated ACK or broker-enforced authorization |

---

## 4. Hub service (Layer 4)

Run directly:

```bash
python -m hub.service
```

Or after editable install:

```bash
pip install -e .
squad-hub
```

Environment variables:

| Variable | Default | Meaning |
|----------|---------|---------|
| `HUB_BIND` | `127.0.0.1` | ingestion listen address |
| `HUB_PORT` | `5000` | ingestion HTTP port |
| `HUB_DB_PATH` | `/var/lib/squad-hub/hub.db` | readings database |
| `HUB_MQTT_HOST` | `127.0.0.1` | Mosquitto host (same board as the hub) |
| `HUB_MQTT_PORT` | `1883` | Mosquitto TCP port |
| `HUB_MQTT_CLIENT_ID` | `squad-hub-410c` | MQTT client ID |
| `HUB_TOPIC_PREFIX` | `tactical` | MQTT topic prefix |
| `HUB_INGEST_TOKEN` | empty | optional shared secret |
| `HUB_MAX_BACKLOG` | `100000` | retained synced-row limit |

Ingestion API:

- `POST /ingest` — JSON telemetry
- `GET /health` — `{"status":"ok","backlog":N}`

MQTT:

- `tactical/soldier/{id}/telemetry` — QoS 1, JSON
- `tactical/soldier/{id}/alerts` — QoS 1, WARNING/CRITICAL only
- `tactical/hub/status` — retained `ONLINE` / `OFFLINE` LWT

JSON keys:

```
soldier_id, timestamp, hr_bpm, spo2_pct, battery_pct,
node_alert_flag, rssi, snr, severity, is_buffered
```

`synced=1` is written only after paho `on_publish` confirms the QoS 1 publish.

---

## 5. DragonBoard 410c Wi-Fi accumulator (Layer 3 → Layer 4)

Run the broker, hub, and accumulator on the DragonBoard (or bench laptop):

```bash
# Broker + hub (Layer 4)
mosquitto -c dashboard/mosquitto.conf -v
python -m hub.service

# Accumulator (Layer 3 receiver)
export MDP_PSK_HEX=000102030405060708090a0b0c0d0e0f
export MDP_STATE_DB=/var/lib/squad-hub/telemetry_state.sqlite3
export HUB_INGEST_URL=http://127.0.0.1:5000/ingest
python -m wifi_link.dragonboard_rx.main --host 127.0.0.1 --port 1883
```

The accumulator subscribes to `mdp/+/vitals`, verifies GCM and does a read-only
replay check, writes each fresh reading to a durable outbox **before** advancing
replay state or acknowledging it, then commits `last_seq` and sends the
priority application ACK on `mdp/<node_id>/ack` (an authentic replay gets an
ACK only, to stop retransmission). A background flusher POSTs spooled readings
to the Hub in order:

- Transient/config failures (unreachable, timeout, 5xx, 401/403/404) keep the
  row queued and retry; a stuck backlog logs a warning once its oldest row is
  older than 60 s.
- Permanent reading rejections (HTTP 400/413/422) move the row to `outbox_dead`
  with the Hub's error text so one bad reading cannot block the FIFO.
- HTTP 200 (stored or duplicate) removes the row. The Hub deduplicates on
  `(soldier_id, seq_num)`, so storage is exactly-once; MQTT QoS 1 delivery to
  subscribers is still at-least-once and may repeat.

Health note: the Hub `/health` endpoint reports only the Hub's unsynced
backlog. Check the outbox separately with the SQL in `docs/RUNBOOK.md`
(`outbox` depth/age and `outbox_dead`).

On the DragonBoard, install it as a service with
`deploy/squad-hub-rx.service` and put `MDP_PSK_HEX` in
`/etc/squad-hub/accumulator.env` (mode 0600). Alternatively run the foreground
command shown above.

Environment variables:

| Variable | Default | Meaning |
|----------|---------|---------|
| `MDP_PSK_HEX` | — (required) | 16-byte PSK as hex; matches the node sketch |
| `MDP_STATE_DB` | `/var/lib/squad-hub/telemetry_state.sqlite3` | replay-state SQLite |
| `MDP_OUTBOX_DB` | `telemetry_outbox.sqlite3` beside `MDP_STATE_DB` | durable spool for readings awaiting the Hub |
| `HUB_INGEST_URL` | `http://127.0.0.1:5000/ingest` | Hub ingest endpoint |
| `HUB_INGEST_TOKEN` | empty | optional `X-Auth-Token` header |
| `MDP_MQTT_HOST` / `MDP_MQTT_PORT` | `127.0.0.1` / `1883` | broker address |
| `MDP_MQTT_USER` / `MDP_MQTT_PASS` | empty | optional broker credentials |
| `MDP_MQTT_CLIENT_ID` | `squad-hub-accumulator` | MQTT client ID |
| `MDP_VITALS_TOPIC` | `mdp/+/vitals` | vitals subscription filter |

`LORA_PSK_HEX` and `LORA_STATE_DB` are still accepted as legacy fallbacks.
CLI options: `--host`, `--port`, `--topic`, `--hub-url`, `--client-id`,
`--psk-hex`, `--state-db`, `--outbox-db`, `--no-ack`, `-v`.

### ESP32-S2 node sketch

`wifi_link/esp32_s2_node/wifi_s2_node.ino` targets **ESP32-S2-DevKitM-1**:

- **Arduino IDE board:** *ESP32S2 Dev Module* (Arduino-ESP32 core)
- **Library:** *MQTT* by Joel Gaehwiler (`256dpi/arduino-mqtt`)
- **Sensor libraries (only for `SIMULATE_VITALS 0`):** *SparkFun MAX3010x
  Pulse Oximeter and Heart Rate Sensor* (`MAX30105.h`) via Library Manager, plus
  Maxim's `spo2_algorithm.h` (from MAXREFDES117) copied next to the sketch.
- **Edit before flashing:** `WIFI_SSID`, `WIFI_PASS`, `MQTT_HOST` (the
  DragonBoard 410c's IP **on the hotspot**; reserve a DHCP lease for it or set
  a static IP, because a renewed lease changes the address), `NODE_ID`,
  `SOLDIER_ID`, and the bench `PSK` (must equal `MDP_PSK_HEX`); use unique
  `NODE_ID`/`SOLDIER_ID` per board. `HUB_MQTT_HOST` on the DragonBoard is
  `127.0.0.1` when Mosquitto runs on the same board, so it does not follow the
  node's hotspot address.
- **Node offline behavior:** there is no node-side store-and-forward. While
  Wi-Fi/MQTT is down, samples are dropped — including a critical alert once
  its three ACK retries are exhausted.
- `SIMULATE_VITALS 1` cycles NORMAL/WARNING/CRITICAL for bench testing;
  set it to `0` to use the built-in MAX30102 path (100 sps, Red+IR, Maxim
  HR/SpO2, median-of-3 + EMA, time-based sustained-HR rule).
  `TELEMETRY_PERIOD_MS` defaults to 10000; lower it (e.g. 5000) for faster bench
  feedback.
- FreeRTOS structure: `sensorTask` → queue → `linkTask` (only task that touches
  the MQTT client). Priority frames wait for the app ACK and retry; routine
  frames publish once at QoS 1. The sequence counter persists in NVS.
- The S2 uses its internal 2.4 GHz antenna — no LoRa shield is needed.
- Phone hotspot must be **2.4 GHz + WPA2**; verify the phone does not isolate
  clients (ping the DragonBoard from the laptop).

---

## 6. Dashboard (Layer 5)

Dashboard uses MQTT over WebSockets:

- WS URL: `ws://<broker-ip>:9001/mqtt`
- Mosquitto TCP `1883` for node/hub clients
- Mosquitto WS `9001` for browser

See `dashboard/README.md` and `dashboard/mosquitto.conf`.

---

## 7. Tests

```bash
# Security golden vectors and verifier tests
python -m unittest -v security.test_helpers security.test_vectors

# Legacy compatibility paths also work
python -m unittest -v test_verifier test_vectors

# Hub integration suites
python tests/smoke_test.py
python tests/worker_test.py
python tests/ingest_test.py

# Wi-Fi link protocol + accumulator tests (no broker needed)
python tests/wifi_link_test.py

# Unittest discovery wrapper
python -m unittest discover -s tests -p 'test*.py'
```

Independent crypto cross-check:

```bash
gcc -O2 security/openssl_check.c -o openssl_check -lcrypto
./openssl_check
```

---

## 8. Production notes before bench deployment

1. Replace the bench PSK in `wifi_s2_node.ino` with secure provisioning (NVS/eFuse or a provisioning service).
2. Enable `SIMULATE_VITALS 0` to use the built-in MAX30102 path (install the SparkFun MAX3010x library and Maxim `spo2_algorithm.h` first) and validate against real sensor readings.
3. Confirm NVS sequence persistence across ESP32-S2 reboot and the fail-closed check at `UINT32_MAX`.
4. Run the tampered-frame, replay, offline-buffer, broker-outage, hub-outage (outbox), and <10 s priority ACK latency bench tests in `docs/TEST_PLAN.md`.
5. Include `/var/lib/squad-hub/telemetry_outbox.sqlite3` in backups alongside the hub DB: a queued row is the only copy of an ACKed reading until ingest stores it.
