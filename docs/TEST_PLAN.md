# Test & Acceptance Plan — Tactical IoHT MVP

## 1. Test levels

| Level | Scope | Entry gate | Exit gate |
|-------|-------|------------|-----------|
| Unit | payload, rules, crypto, frame parser | Source compiles | all unit tests pass |
| Integration | L1↔L2↔L3↔L4↔L5 | Unit pass | bench packets delivered |
| Security | tamper, replay, wrong key | valid frame baseline | no forged/ replay state advance |
| Resilience | broker loss, hub reboot | normal operation | no data loss / replay correct |
| Performance | latency/RAM | instrumented bench | alert <10 s, RAM <100 MB |

## 2. Automated tests

### Security
- Valid frame decrypts exactly.
- Header, sequence, ciphertext, and tag tampering fails GCM.
- Wrong PSK fails GCM.
- Replay is rejected after first acceptance.
- Replay state survives verifier rebuild.
- Forged frame cannot advance `last_seq`.

### Hub
- Bad field ranges are rejected.
- Alert flag 0/1/2 maps to NORMAL/WARNING/CRITICAL.
- Store-and-forward fetches oldest unsynced rows.
- `synced` remains 0 until `on_publish`.
- Offline replay sets `is_buffered=true`.

### Wi-Fi/MQTT link
- 40-byte link packet builds/parses exactly; malformed lengths rejected.
- Topic helper extracts only `mdp/<node_id>/vitals`.
- Priority frame dispatches and publishes an application ACK on `mdp/<node_id>/ack`.
- Replay dispatches nothing but ACKs priority frames.
- Tampered frame is rejected with no ACK and leaves replay state unchanged.
- Hub ingest failure spools the reading durably, still ACKs priority frames, and
  the flusher delivers it once the Hub recovers (no duplicate stored row).
- Spool write failure: no ACK and replay state is not advanced, so the node
  retry is accepted as fresh.
- Permanent Hub rejection (HTTP 422) dead-letters only that reading and later
  readings continue.
- Spooled readings survive an accumulator restart.
- Non-priority frames get no app ACK.

### Hub ingest idempotency
- Re-POSTing the same `(soldier_id, seq_num)` returns the existing row id and
  does not duplicate the reading.
- A pre-`seq_num` database is migrated in place (column + unique index).

### Dashboard
- MQTT WebSocket connect.
- Wildcard telemetry/alerts subscriptions.
- Hub status retained LWT.
- JSON coercion and replay badge behavior.

## 3. Bench checklist

**Bench-only assumptions (accepted for bench validation, not production
sign-off):** open plaintext broker on a dedicated hotspot, shared hardcoded
bench PSK, uptime timestamps instead of epoch, single phone hotspot, no
node-side buffer (offline node drops samples), uncalibrated sensing, and an
unauthenticated ACK packet. These are listed in `README.md` and tracked in
`docs/RISK_REGISTER.md`.

1. **Crypto parity:** compile golden vector #1 on ESP32/mbedtls and compare exact 32-byte frame hex with Python/OpenSSL.
2. **Tamper test:** flip header, ciphertext, tag and send; hub rejects and does not ACK.
3. **Replay test:** send same valid frame twice; first dispatches, second ACK-only, `last_seq` unchanged.
4. **End-to-end alert:** induce CRITICAL; sensor event-to-dashboard <10 s including ACK.
5. **Offline replay:** stop broker 2–5 minutes, generate readings, restart broker, verify ordered replay and final `synced=1`.
6. **Reboot replay:** accept seq 200, reboot hub, replay 200; verify rejected, seq 201 accepted.
7. **Resource soak:** 10 minutes, 3 nodes, routine + alerts; RSS <100 MB, SQLite WAL active, no valid-frame auth failures.
8. **Hub outage / outbox:** stop the Hub, generate 3 readings (one CRITICAL); confirm priority ACKs still arrive and the outbox holds 3 rows; restart the Hub and verify all 3 land with no duplicate `(soldier_id, seq_num)`.
9. **Dead-letter / stuck backlog:** send a reading the Hub rejects with 422 (e.g. out-of-range HR); confirm it moves to `outbox_dead` with the reason and the next valid reading still reaches the Hub. Stop the Hub for >60 s and confirm the accumulator logs an `outbox backlog stuck` warning with depth and age.

## 4. Acceptance sign-off

| Acceptance item | Method | Evidence | Result |
|-----------------|--------|----------|--------|
| AES-GCM parity | golden vectors/OpenSSL | test log | |
| Replay protection | reboot/tamper bench | test log | |
| Wi-Fi/MQTT link | broker trace + node serial log | screenshot/log | |
| <10 s priority | timestamp traces | test log | |
| Offline buffering | broker disconnect/reconnect | SQLite + dashboard | |
| No-loss delivery | Hub stop/restart with outbox | SQLite outbox + readings | |
| RAM <100 MB | smem/pmap | measurement | |
| MQTT contract | broker trace | packet dump | |
