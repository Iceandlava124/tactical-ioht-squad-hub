# Risk Register — Tactical IoHT MVP

| ID | Risk | Likelihood | Impact | Mitigation | Residual | Owner |
|----|------|------------|--------|------------|----------|-------|
| R1 | GCM nonce reuse due to counter wrap/reset | Medium | Critical | Persistent NVS 32-bit seq, fail closed at UINT32_MAX, rotate PSK | Low | Embedded/Security |
| R2 | Production PSK exposed/hardcoded | Medium | Critical | Encrypted NVS/eFuse provisioning; no bench key in release | Low | Security |
| R3 | Tampered frame ACKed | Medium | High | ACK only after GCM verification and a durable outbox write | Low | Systems |
| R4 | Lost ACK causes replay false alarm | Medium | Medium | Authentic replay ACKed without state advance or duplicate dispatch | Low | Embedded/Systems |
| R5 | Broker/network outage loses telemetry | Low | High | Durable accumulator outbox before ACK, Hub SQLite WAL + unsynced replay, QoS 1 | Low | Backend |
| R6 | Hub out of disk/memory | Low | Medium | max backlog, synced-row trim, RAM budget, systemd limits | Medium | Backend |
| R7 | Wi-Fi interference / RF congestion | Medium | Medium | channel selection, MQTT QoS 1 + retries, field testing | Medium | RF/QA |
| R8 | Broker/network misconfiguration (port, topic, auth, AP isolation) | Medium | High | shared topic/port constants, `mosquitto_sub` smoke test, hotspot checklist | Low | Backend |
| R9 | Dashboard broker wrong port/protocol | Medium | Medium | 1883 TCP, 9001 WebSocket config, startup check | Low | Frontend/Backend |
| R10 | SQLite marked synced without broker ACK | Low | Critical | mark only in paho `on_publish`; tests | Low | Backend |
| R11 | Alert threshold mismatch across layers | Medium | High | shared requirement table, 0/1/2 tests | Low | Integration |
| R12 | 10 s latency target exceeded | Medium | High | priority immediate publish, 1500 ms app-ACK wait, 3 retries, backoff | Medium | Embedded/QA |
| R13 | Vital readings clinically misinterpreted | Medium | Critical | label as MVP/alerting only; clinical validation required | High | Medical/Project |
| R14 | Hub ingest failure after replay state advanced loses a reading | Medium | High | Verify (read-only replay peek) → outbox write → `commit_seq` → ACK; background retry; Hub dedupe on `(soldier_id, seq_num)`; permanent 4xx dead-lettered | Low | Backend |
| R15 | Accumulator outbox grows without bound while Hub is down | Low | Medium | Not capped; `outbox backlog stuck` log after 60 s, RUNBOOK depth/age SQL; size disk for outage window | Medium | Backend |
| R16 | Node offline drops samples (incl. critical after 3 ACK retries) | Medium | Medium | Documented limitation; node-side store-and-forward as future work; bench test offline behavior | Medium | Embedded |
| R17 | Anonymous bench broker lets anyone spoof `tactical/#` or fake `mdp/<node>/ack` | Medium | High | Bench-only hotspot; production needs broker auth/TLS and authenticated ACK | Medium | Security |

## Risk acceptance rule

Any Critical residual risk requires explicit written acceptance before operational use. The current MVP is not a clinical device and must not replace medical monitoring or emergency procedures.
