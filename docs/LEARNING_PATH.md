# Tactical IoHT — Step-by-Step Crash Course

A project-based learning path for understanding and defending this codebase.
Each module lists: **why it matters → concept → where it lives → do this →
checkpoint question**. Work in order; every module assumes the previous one.

**How to study:** 45–60 minute blocks of micro-coursework on this repo, with a
short (5–15 min) video only when a concept feels abstract. Type/run the
exercises; do not just read. At the end of each module, answer the checkpoint
out loud without notes.

**Do NOT spend time on:** LoRa/SX1276 (removed), FreeRTOS kernel internals,
advanced React, cryptographic math proofs, Docker/Kubernetes. None are needed
to understand or defend this project.

---

## Module 0 — Orientation (30 min)

**Goal:** see the whole pipeline once before learning the parts.

1. Read `PROJECT_OVERVIEW.md` and the diagram in `README.md` (architecture
   section). The 5 layers:
   - **L1 Sensing** — MAX30102 or simulator → vitals sample
   - **L2 Security** — AES-128-GCM frame (32 B)
   - **L3 Transport** — ESP32-S2 → Wi-Fi → MQTT → accumulator → HTTP
   - **L4 Hub** — validate → SQLite → MQTT publish
   - **L5 Dashboard** — browser over WebSocket
2. Read `STRUCTURE.md` to map files to layers.
3. Run the test suite:
   ```bash
   python -m tests.test_all
   python -m unittest -v security.test_helpers security.test_vectors
   ```
   You should see 4/4 and 14/14 OK.
4. Trace one reading mentally: `sensorTask` → queue → `linkTask` → AES-GCM →
   40-byte packet → `mdp/s2-node-1/vitals` → accumulator verify → outbox →
   `POST /ingest` → `hub.db` → `tactical/soldier/1/telemetry` → dashboard.

**Checkpoint:** name the five layers and one file per layer.

---

## Module 1 — Python and the repo tooling (1–2 h)

**Why:** every non-firmware component is Python; you need to read it fluently.

**Concepts to learn**
- Virtual environments, `pip install -e .`, `pyproject.toml` entry points.
- `dataclass` for configuration (`AccumulatorConfig`, `Config`).
- `argparse` + environment variables for configuration (`main.py`, `hub/config.py`).
- `logging` (levels, named loggers, `log.exception`).
- `threading`: `Thread`, `Event`, `Lock`, daemon threads.
- Standard library: `json`, `struct`, `sqlite3`, `urllib.request`, `http.server`.
- `unittest` basics: assertions, setup, running one test module.

**Where it lives**
- `pyproject.toml` (dependencies, `squad-hub-rx` command).
- `wifi_link/dragonboard_rx/main.py` — CLI/env wiring, logging config.
- `hub/config.py` — environment-driven `Config` and `Thresholds`.
- `wifi_link/dragonboard_rx/accumulator.py` — threads, locks, events.
- `tests/test_all.py` — how suites are composed.

**Do this**
- Open `wifi_link/dragonboard_rx/main.py` and find where each config value can
  come from (flag vs env vs default).
- Run `python -m tests.smoke_test` alone, then read `tests/smoke_test.py`.
- In a REPL, build an `AccumulatorConfig()` and print it.

**Checkpoint:** what is the difference between `threading.Event.wait()` and
`time.sleep()` for the flusher loop?

---

## Module 2 — Networking essentials (2–3 h)

**Why:** almost every bug on the bench is a network/config issue.

**Concepts to learn**
- IP addresses, subnets, DHCP; phone hotspot topology (all devices must be on
  the same subnet; **AP/client isolation** blocks device-to-device traffic).
- Ports and sockets: `1883` (MQTT TCP), `9001` (MQTT WebSocket), `5000` (Hub HTTP).
- TCP vs UDP: TCP is ordered/reliable byte stream; MQTT and HTTP sit on TCP.
- HTTP: request/response, methods (`GET`, `POST`), status codes (`200`, `422`,
  `500`), JSON bodies, headers (`Content-Type`, `X-Auth-Token`).
- WebSocket: an upgraded HTTP connection for full-duplex messages (used by the
  browser dashboard).
- Wi-Fi: 2.4 GHz vs 5 GHz, WPA2, RSSI in dBm (closer to 0 is better; −70 is weak).

**Where it lives**
- `hub/ingest.py` — HTTP server (`GET /health`, `POST /ingest`).
- `wifi_link/dragonboard_rx/accumulator.py::_post_to_hub` — HTTP client.
- `dashboard/mosquitto.conf` — listeners `1883` and `9001`.
- `wifi_link/esp32_s2_node/wifi_s2_node.ino` — `WiFi.begin`, RSSI log.

**Do this**
- On the DragonBoard/laptop: `curl http://127.0.0.1:5000/health`.
- `curl -X POST http://127.0.0.1:5000/ingest -H 'Content-Type: application/json' -d '{...}'`
  with a valid reading and with a broken one; compare 200 vs 422 bodies.
- Check what IP the hotspot gives each device (`ip addr` / serial log).

**Checkpoint:** why can the phone's hotspot host sometimes not reach the
DragonBoard even though both show connected? (AP isolation.)

---

## Module 3 — MQTT (3–4 h)

**Why:** MQTT is the whole Layer 3/L4 messaging fabric.

**Concepts to learn**
- Broker, publisher, subscriber, topics (`a/b/c`), wildcards `+` (one level)
  and `#` (rest).
- QoS 0/1/2 semantics. **QoS 1 = at least once** → duplicates possible.
- Retained messages (new subscriber immediately gets the last one) and
  **Last Will and Testament (LWT)** (broker publishes it if the client drops).
- Clean session, client id uniqueness, keepalive.
- MQTT 3.1.1 vs 5; paho-mqtt 1.x callback signatures
  (`on_connect(client, userdata, flags, rc)`, `on_message`, `on_publish`).
- Binary payloads are fine (the 40-byte packet is not text).
- **Critical distinction:** MQTT PUBACK confirms the broker received bytes.
  It does not prove GCM verification, application acceptance, or Hub storage.
  That is why there is a separate 40-byte application ACK.

**Where it lives**
- Node: `wifi_s2_node.ino` — `mdp/<node>/vitals`, `mdp/<node>/ack`,
  `mdp/<node>/status` (retained `online` + LWT `offline`).
- Accumulator: `wifi_link/dragonboard_rx/accumulator.py` — subscribes
  `mdp/+/vitals`, publishes ACK.
- Hub worker: `hub/mqtt_worker.py` — `tactical/hub/status`,
  `tactical/soldier/<id>/telemetry`, `tactical/soldier/<id>/alerts`.
- Config: `dashboard/mosquitto.conf`.

**Do this**
- Start Mosquitto: `mosquitto -c dashboard/mosquitto.conf -v`.
- In two terminals:
  ```bash
  mosquitto_sub -h 127.0.0.1 -t 'mdp/#' -v
  mosquitto_sub -h 127.0.0.1 -t 'tactical/#' -v
  ```
- Run the dashboard mock publisher: `python dashboard/mock_publisher.py`.
- Without hardware, watch the accumulator and hub logs side by side.

**Checkpoint:** why is a priority message ACKed by the accumulator, not by the
Hub? And why does an authentic replay also get an ACK?

---

## Module 4 — Cryptography (4–5 h)

**Why:** this is the security core and the part most likely to be questioned.

**Concepts to learn**
- Symmetric encryption, block ciphers, AES-128.
- Why not plain AES-CBC/ECB: need authenticated encryption. **AES-GCM**
  provides confidentiality + integrity in one operation.
- GCM inputs: **key** (16 B), **nonce** (12 B, must NEVER repeat under the
  same key), **plaintext**, **AAD** (authenticated but not encrypted), output
  **ciphertext** + **tag** (16 B).
- Nonce reuse is catastrophic: same key+nonce leaks plaintext XOR and forges
  tags. Hence a persistent monotonic `seq_num` in NVS and a hard stop at
  `UINT32_MAX`.
- AAD here = the header bytes (`soldier_id`, `seq_num`), so changing the header
  breaks authentication.
- Replay protection is a separate layer from GCM: a valid old frame is still
  an authentic frame. Keep `last_seq` per soldier in SQLite; accept only
  `seq > last_seq`; only authenticated frames may advance it. In the
  accumulator, authentication + replay **peek** (`verify_for_ack(advance=False)`)
  happens first, then the outbox write, then `commit_seq()` advances state.
- PSK model: both ends hold the same 16-byte key. Nothing here does key
  exchange, so provisioning (NVS/eFuse) is the production risk.
- Threat model: protects payload secrecy/authenticity and rejects forged/
  replayed frames. It does NOT hide metadata (topic, sizes), does not
  authenticate the broker, does not stop traffic analysis or DoS, and the
  bench broker is plaintext/anonymous. Anyone on the hotspot can publish fake
  `tactical/#` telemetry straight to the dashboard, or fake `mdp/<node>/ack`
  packets to suppress node retries (the ACK packet is unauthenticated).

**Where it lives**
- `security/aead.py`: `build_nonce`, `build_aad`, `FrameVerifier`,
  `verify_and_decrypt`, `verify_for_ack` (accepted / authentic replay /
  rejected; `advance=False` makes the replay check read-only),
  `commit_seq`, `is_replay`, `_check_and_advance`, `node_state` table.
- `wifi_link/esp32_s2_node/wifi_s2_node.ino`: `encryptFrame` (mbedTLS GCM),
  `allocateSeq` (NVS).
- `wifi_link/protocol.py` / `protocol.h`: frame offsets and sizes.
- Golden vectors: `security/gen_vectors.py`, `security/test_vectors.py`,
  `test_vectors.py`; `docs/ADR-001-AES-GCM.md`.
- Independent check: `openssl_check.c` / `lora_aead.*` (legacy name).

**Frame layout (32 B):** `soldier_id u16 LE | seq u32 LE | ciphertext 10 B | tag 16 B`.
Nonce (12 B) = `soldier_id ‖ seq_num ‖ 00 00 00 00 00 00`.
Plaintext (10 B) = `soldier_id u16 | timestamp u32 | hr u8 | spo2 u8 | battery u8 | alert u8`.

**Do this**
- In a REPL: encrypt/decrypt a golden frame with `security.aead`, then flip one
  tag byte and watch verification fail.
- Send the same valid frame twice through `FrameVerifier`: first fresh, second
  authentic replay.
- Read `docs/ADR-001-AES-GCM.md` and `docs/ADR-003-ACK-AUTH.md`.

**Checkpoint:** what happens if the ESP32 reboots and resets `seq_num` to 1?
Why is that both a crypto and a replay problem?

---

## Module 5 — Wire formats and serialization (1–2 h)

**Why:** most "it doesn't work" failures are byte-layout mismatches.

**Concepts to learn**
- Endianness (little-endian `struct '<'`), fixed-width integers.
- `struct.pack` / `struct.unpack_from`; C `#pragma pack(1)` and `static_assert`.
- Magic byte + type + length validation; rejecting malformed early.
- Binary protocol (frame/packet) vs text protocol (JSON telemetry).

**Where it lives**
- 40-byte link packet: `wifi_link/protocol.py`, `protocol.h`
  (`0xA5 | type | seq u32 LE | flags u16 LE | 32-byte frame`).
- 10-byte plaintext: `security/aead.py` (`_VITALS_STRUCT = "<HI4B"`),
  `src/payload.h` (`sizeof == 10`, offset asserts).
- Telemetry JSON: `hub/mqtt_worker.py::build_payload` — keys `soldier_id`,
  `timestamp`, `hr_bpm`, `spo2_pct`, `battery_pct`, `node_alert_flag`, `rssi`,
  `snr`, `severity`, `is_buffered`.
- Validation: `hub/validation.py`.

**Do this**
- Build a packet in Python with `protocol.build_packet`, print hex, parse it
  back with `parse_packet`.
- Compare `protocol.py` and `protocol.h` field by field.

**Checkpoint:** why must `seq_num` appear in both the link header and the
encrypted frame header? (Hint: ACK matching vs. AEAD nonce/AAD.)

---

## Module 6 — Embedded systems and FreeRTOS (4–6 h)

**Why:** the node is the only real-time-ish part and the only C/C++.

**Concepts to learn**
- Microcontroller vs single-board computer; ESP32-S2 (single-core 240 MHz, no
  Bluetooth, 2.4 GHz Wi-Fi only, native USB).
- Arduino-ESP32 sits on ESP-IDF, which runs **FreeRTOS**; `setup()`/`loop()`
  are themselves a task.
- Tasks, priorities, stacks, `vTaskDelay`, `xTaskGetTickCount`.
- Queues: `xQueueCreate/send/receive` as the only safe cross-task channel;
  copy-by-value means no locking needed.
- Why two tasks here: MAX30102 FIFO holds 32 samples ≈ 1.3 s at 25 sps, while
  the priority-ACK path can block several seconds; sampling must not wait on
  networking. Priority: link task 2, sensor task 1.
- I2C (SDA/SCL, address 0x57), ADC + attenuation/calibration for battery.
- MAX30102 basics: Red/IR LEDs, photodiode, FIFO, 100 sps ADC with 4×
  averaging → 25 sps effective; 100-sample window with 25-sample hop.
- PPG signal quality: skin contact threshold, motion artifacts; Maxim HR/SpO2
  algorithm (`spo2_algorithm`), median-of-3 + EMA smoothing.
- Alert state machine: NORMAL/WARNING/CRITICAL; WARNING needs sustained high HR
  (12 s) or SpO2 in 92–94; CRITICAL outside safe bounds. Escalation triggers an
  immediate priority send.
- `Preferences` (NVS) for persistent sequence counter; fail closed on wrap.
- `millis()` uptime vs wall-clock epoch (known limitation: timestamps are
  uptime seconds, so dashboard alert times show 1970 until NTP is added).
- Serial logging at 115200 and what each `[tag]` means.

**Where it lives**
- `wifi_link/esp32_s2_node/wifi_s2_node.ino` — configuration block at the top
  (`WIFI_SSID`, `MQTT_HOST`, `NODE_ID`, `SOLDIER_ID`, `PSK`, `SIMULATE_VITALS`).
- `sensorTask`, `linkTask`, `classifyAlert`, `sensorPoll`, `send_encrypted_packet`,
  `ensureMqttConnected`, `allocateSeq`.
- `src/` — earlier modular reference firmware (not the flash target; no
  PlatformIO env). Read `src/pin_mapping.h` and `src/max30102_sensor.cpp` for
  the sensor logic.

**Do this**
- Read the top 100 lines of the `.ino` and map each config item to where it is
  used.
- With `SIMULATE_VITALS 1`, change `TELEMETRY_PERIOD_MS` to 5000 on the bench.
- When you flash: watch serial output and match each `[WiFi]`, `[MQTT]`,
  `[link]`, `[sensor]`, `[alert]` line to the code that prints it.

**Checkpoint:** what happens to a reading if `linkTask` is stuck waiting for
an ACK and the sensor produces an escalation? (Queue holds it; 8 slots.)

---

## Module 7 — Reliability, storage, and delivery semantics (4–5 h)

**Why:** this is the most valuable non-trivial design work in the project.

**Concepts to learn**
- Delivery semantics: at-most-once, at-least-once, exactly-once (effectively
  at-least-once + idempotency).
- Idempotency key `(soldier_id, seq_num)`; idempotent insert returns existing id.
- The **outbox pattern**: persist verified work locally before acknowledging,
  then deliver with retries.
- Two durable stages:
  1. Accumulator outbox (SQLite, `synchronous=FULL`, WAL) — survives Hub outage
     and accumulator crash.
  2. Hub `readings` table (SQLite, WAL, `synchronous=NORMAL`, `synced` 0/1) —
     survives broker outage.
- ACK contract (ADR-003): ACK means "verified and durably accepted for
  delivery", not "stored by the Hub". Ordering is auth + replay peek → spool →
  `commit_seq` → ACK, so there is no lost-frame crash window: a crash before
  the spool leaves `last_seq` unadvanced (the node retries, accepted fresh); a
  crash after it leaves the row on disk for the flusher.
- "Exactly-once" is only true for **storage** (Hub dedupe). Transport is
  at-least-once; MQTT QoS 1 can still redeliver to dashboard subscribers.
- Failure classification: transient/config errors (timeout, connection, 5xx,
  401/403/404) stop the FIFO and retry; a reading-specific permanent rejection
  (HTTP 400/413/422) moves the row to `outbox_dead` with the reason so it
  cannot block later readings.
- SQLite: transactions, WAL mode, `synchronous`, `busy_timeout`, partial unique
  indexes, migration by adding a column/index if missing.
- Store-and-forward: fetch unsynced rows by id order (chronological), publish,
  mark `synced=1` only in `on_publish` (QoS 1 PUBACK).
- `is_buffered`: rows with id ≤ replay ceiling captured at connect time are
  replay; rows inserted after are live.
- Backlog bounds: the Hub trims old synced rows, never unsynced ones. The
  accumulator outbox is **not capped** — it logs a stuck-backlog warning when
  the oldest queued row exceeds `outbox_warn_age_s` (default 60 s); `/health`
  on the Hub reports only the Hub backlog, so check the outbox queries in
  `docs/RUNBOOK.md` as well.
- Graceful shutdown: SIGTERM sets stop events, joins flusher/worker, closes DB.

**Where it lives**
- `wifi_link/dragonboard_rx/outbox.py` — `put/fetch/remove/mark_attempt/count`,
  `dead_letter`, `count_dead`, `stats`; tables `outbox`, `outbox_dead`.
- `wifi_link/dragonboard_rx/accumulator.py` — `handle_message`, `flush_outbox`,
  `_flush_loop`, `_post_to_hub`.
- `hub/schema.py`, `hub/store.py` (`insert`, `fetch_unsynced`, `mark_synced`,
  `mark_attempt`, `trim`), `hub/mqtt_worker.py` (`_publish_batch`, `_pending`).
- `docs/ADR-002-SQLITE-SOF.md`, `docs/ADR-003-ACK-AUTH.md`,
  `docs/RUNBOOK.md` (outbox outage test).
- Tests: `tests/wifi_link_test.py`, `tests/ingest_test.py`, `tests/smoke_test.py`.

**Do this — Module 7 failure lab** (run against the bench services; each row is
also in `docs/TEST_PLAN.md`):

| Test | Action | Expected |
|---|---|---|
| Tamper | Flip a ciphertext/tag byte and publish to `mdp/<node>/vitals` | Accumulator logs `rejected frame ... auth failure or malformed`; no app ACK; `last_seq` unchanged |
| Replay | Publish the same valid priority packet twice | First: spooled + ACK + dispatched. Second: `authentic replay ... acknowledged; not dispatched`; no new row |
| Broker outage | Stop Mosquitto 2–5 min while Hub keeps running; restart it | Hub rows accumulate with `synced=0`; on reconnect they replay in order with `is_buffered=true`, then `synced=1` |
| Hub-down (outbox) | Stop the Hub, generate 3 readings (one CRITICAL); restart the Hub | Each fresh priority frame gets an ACK **immediately** (spool, not Hub POST); `outbox` holds 3 rows; after restart the flusher drains them into `readings` with no duplicate `(soldier_id, seq_num)` |
| Dead-letter (422) | Send a reading the Hub rejects (e.g. HR out of range) followed by a valid one | Rejected row moves to `outbox_dead` with the Hub's error; the valid row still reaches the Hub |
| Spool-write failure | Unit test only (`tests/wifi_link_test.py` test 11) | No ACK; `last_seq` not advanced; node retry is accepted fresh once the spool is writable |

- Run `python tests/wifi_link_test.py` and read the hub-failure, dead-letter
  (422) and failed-spool-ordering scenarios.
- Run the outbox depth/age and `outbox_dead` queries from `docs/RUNBOOK.md`.
- Remember what is *not* covered: the node has no store-and-forward, so an
  offline node drops routine samples and periods (including a critical alert
  once its 3 retries are exhausted).

**Checkpoint:** why is a duplicate POST harmless at the Hub, and what would
happen without the unique index?

---

## Module 8 — Hub service, configuration, operations (2–3 h)

**Why:** this is what actually runs on the DragonBoard.

**Concepts to learn**
- `http.server.ThreadingHTTPServer` handler lifecycle; JSON responses.
- Signal handling + clean shutdown (why shutdown is done on a helper thread).
- Environment-variable configuration and table in `README.md`.
- systemd units: `ExecStart`, `Restart=on-failure`, `After=network-online.target`,
  sandboxing knobs (`ProtectSystem`, `ReadWritePaths`), `journalctl -u`.
- Health endpoint and log-based diagnosis (RUNBOOK "Logging and diagnostics").

**Where it lives**
- `hub/service.py`, `hub/ingest.py`, `hub/config.py`.
- `deploy/squad-hub.service`, `deploy/squad-hub-rx.service`.

**Do this**
- Run `python -m hub.service` in the foreground; POST a reading with curl from
  Module 2; watch log lines.
- Read `docs/RUNBOOK.md` start/stop/health sections and the new logging table.

**Checkpoint:** which two processes run on the DragonBoard, and what happens
to a reading if each one is stopped in turn?

---

## Module 9 — Dashboard (1–2 h)

**Why:** you may need to read or tweak the UI, but not build it from scratch.

**Concepts to learn**
- React function components + hooks (`useState`, `useEffect`, `useRef`).
- `useMqtt.js`: MQTT.js client over WebSocket `ws://<host>:9001/mqtt`,
  subscribing to `tactical/#`, normalizing messages into `soldiers`, `alerts`,
  status, counters.
- Charts (Chart.js) and alert banner/log; `is_buffered` replay badges.
- `dashboard/mock_publisher.py` for hardware-free UI development.

**Where it lives**
- `dashboard/src/useMqtt.js`, `App.jsx`, `config.js`, `components/`.
- `dashboard/mosquitto.conf`, `dashboard/README.md`.

**Do this**
- Run the mock publisher + dashboard and watch one soldier card update.

**Checkpoint:** why does the browser connect to port 9001 rather than 1883?
(WebSocket upgrade; browsers can't open raw TCP MQTT.)

---

## Module 10 — Testing and verification (2–3 h)

**Why:** distinguishes "it compiles" from "it's proven".

**Concepts to learn**
- Unit vs integration vs end-to-end; test doubles/fakes (fake MQTT client,
  fake info object, injected `post` function).
- Golden vector tests: deterministic expected outputs shared across Python
  and C/OpenSSL.
- What is tested in code vs what needs hardware (`docs/TEST_PLAN.md`).
- Reading a failing test: isolation, exit codes, logging noise on stderr.

**Where it lives**
- `tests/test_all.py` (4 suites), `tests/wifi_link_test.py`,
  `tests/ingest_test.py`, `tests/smoke_test.py`, `tests/worker_test.py`.
- `security/test_*`, `docs/TEST_PLAN.md`.

**Do this**
- Add a one-line assertion to an existing test that you predict will fail,
  run it, read the failure, then revert.
- Read the pending bench test table in `docs/TEST_PLAN.md`.

**Checkpoint:** which test proves the outbox survives a process restart, and
how does it simulate the restart?

---

## Module 11 — Engineering paperwork (1 h)

**Why:** defense/audit narrative and traceability.

- `docs/PROJECT_CHARTER.md` — objectives O1–O7 and measurable criteria.
- `docs/REQUIREMENTS.md` — per-layer requirement IDs (L1-xx … L5-xx).
- `docs/ADR-001/002/003.md` — decisions, alternatives, consequences.
- `docs/RISK_REGISTER.md` — R1–R14 and mitigations.
- `docs/SECURITY_CHECKLIST.md`, `docs/RELEASE_CHECKLIST.md`.
- `docs/BOM.md`, `docs/diagrams/`.

**Do this:** pick any requirement ID and trace it to code + test.

---

## Suggested schedule

**One week (≈2 h/day):**
- Day 1: Modules 0–1
- Day 2: Module 2 + 3
- Day 3: Module 4
- Day 4: Modules 5 + 6 (start)
- Day 5: Module 6 (finish) + 7
- Day 6: Modules 8–10
- Day 7: Module 11 + carry out the capstone below

**Two days (≈6 h/day):** Day 1 = Modules 0–4; Day 2 = Modules 5–11.

## Capstone — defense drill (answer aloud, no notes)

1. Draw the five layers and the protocols between them.
2. List all MQTT topics and their QoS/retain settings.
3. Why AES-GCM instead of AES-CBC? What are nonce, AAD, tag?
4. What happens if a nonce repeats? How does the design prevent it?
5. How does replay protection differ from authentication?
6. What does the application ACK mean, and why after the outbox write?
7. What are the two durable stages, and what failure does each cover?
8. Why is `(soldier_id, seq_num)` unique at the Hub?
9. Why does the node use two FreeRTOS tasks? Give the numbers.
10. When is `is_buffered` true? How is the replay ceiling defined?
11. Which layers are encrypted and which are not? What does the threat
    model not cover?
12. Where can telemetry still be lost or suppressed? (Node offline drops
    samples; a 4xx-rejected reading is dead-lettered, not delivered; anonymous
    broker lets anyone spoof `tactical/#` or fake an ACK.)
13. What is the known timestamp limitation and its fix?
14. Which tests prove idempotency, replay handling, and crash durability?
15. What remains before sign-off? (Physical bench validation in `TEST_PLAN.md`.)
