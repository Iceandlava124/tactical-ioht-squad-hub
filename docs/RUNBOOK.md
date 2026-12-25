# Operational Runbook — Tactical IoHT MVP

## Start services

### Hub
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now squad-hub.service
sudo systemctl status squad-hub.service
```

### Wi-Fi/MQTT accumulator (Layer 3 receiver)
```bash
# Provision the PSK once (root-owned, not world-readable):
sudo install -d -m 0750 /etc/squad-hub
echo 'MDP_PSK_HEX=000102030405060708090a0b0c0d0e0f' | \
  sudo tee /etc/squad-hub/accumulator.env >/dev/null
sudo chmod 0600 /etc/squad-hub/accumulator.env

sudo systemctl daemon-reload
sudo systemctl enable --now squad-hub-rx.service
sudo systemctl status squad-hub-rx.service
```

Manual foreground alternative:
```bash
export MDP_PSK_HEX='...'
export MDP_STATE_DB=/var/lib/squad-hub/telemetry_state.sqlite3
export MDP_OUTBOX_DB=/var/lib/squad-hub/telemetry_outbox.sqlite3
export HUB_INGEST_URL=http://127.0.0.1:5000/ingest
python3 -m wifi_link.dragonboard_rx.main --host 127.0.0.1 --port 1883
```

### Broker
```bash
mosquitto -c mosquitto.conf -v
```

## Health checks

```bash
# Hub: unsynced backlog awaiting MQTT publish
curl http://127.0.0.1:5000/health
sqlite3 /var/lib/squad-hub/hub.db "SELECT synced, COUNT(*) FROM readings GROUP BY synced;"

# Accumulator outbox: depth, age of oldest queued row, and permanent rejects
sqlite3 /var/lib/squad-hub/telemetry_outbox.sqlite3 "
  SELECT COUNT(*) AS queued,
         COALESCE(ROUND(strftime('%s','now') - MIN(created_at)), 0) AS oldest_age_s,
         COALESCE(MAX(attempts), 0) AS worst_attempts
  FROM outbox;"
sqlite3 /var/lib/squad-hub/telemetry_outbox.sqlite3 \
  "SELECT id, soldier_id, seq_num, attempts, reason, failed_at FROM outbox_dead ORDER BY id DESC LIMIT 10;"

sudo systemctl status squad-hub.service squad-hub-rx.service
```

`queued` should hover at 0–1 in steady state. A steadily growing value means the
Hub ingest endpoint is unreachable; readings are safe on disk and will replay
once `HUB_INGEST_URL` answers 200. Once the oldest queued row passes 60 s the
accumulator logs `outbox backlog stuck` with depth, age, and dead count.

The outbox is **not hard-capped** (the Hub's `HUB_MAX_BACKLOG` trims only synced
Hub rows), and the Hub `/health` endpoint does not know about the outbox — check
it with the SQL above. Remember the node has no store-and-forward: while the
node itself is offline, samples are dropped (including a critical alert once its
3 ACK retries are exhausted).

## Hub-outage (outbox) test

1. Confirm `SELECT COUNT(*) FROM outbox;` is 0.
2. Stop the Hub service (`sudo systemctl stop squad-hub.service`).
3. Generate 3 readings, including one CRITICAL.
4. Confirm the node still receives priority ACKs (they now follow the durable
   spool, not the Hub POST) and the outbox count is 3.
5. Restart the Hub; within ~2 s the flusher drains the queue.
6. Confirm 3 rows in `readings`, outbox back to 0, and no duplicates for any
   `(soldier_id, seq_num)`.

## Dead-letter (422) test

1. Confirm the outbox is empty.
2. Publish or POST a reading that fails Hub validation (for example HR = 250,
   outside the accepted range) so the Hub answers `422`.
3. Confirm the Hub logs `rejected packet ...`, and the accumulator logs
   `outbox dead-lettered id=...` and `hub ingest HTTP 422 ...: <body>`.
4. Confirm `SELECT COUNT(*) FROM outbox;` returns 0 and `outbox_dead` holds the
   row with the Hub's reason; the next valid reading still reaches the Hub.
5. Note: auth/config failures (401/403), wrong path (404), and 5xx are **not**
   dead-lettered — they keep the row queued and retry so a misconfiguration
   never discards good data.

## Broker outage test

1. Record unsynced count.
2. Stop broker.
3. Generate 10 readings.
4. Confirm unsynced count rises.
5. Restart broker.
6. Wait for replay.
7. Confirm unsynced count returns to 0 and dashboard shows replay badges.

## Tamper test

1. Capture valid frame hex.
2. Flip one ciphertext/tag byte.
3. Send to RX.
4. Confirm frame rejected and no priority ACK.
5. Confirm replay SQLite `last_seq` unchanged.

## Reboot test

1. Accept seq N.
2. Reboot DragonBoard hub.
3. Replay seq N.
4. Confirm N not dispatched/advanced.
5. Send seq N+1.
6. Confirm accepted.

## Logging and diagnostics

Every layer logs to stderr with a timestamp and logger name, so
`journalctl -u squad-hub -f` (hub) and `journalctl -u squad-hub-rx -f`
(accumulator) give a single ordered trace. Raise detail with `HUB_VERBOSE=1` or
`--verbose` (accumulator); the node logs to its USB serial console at 115200.

What to look for, in pipeline order:

| Layer | Log lines | Meaning |
|-------|-----------|---------|
| Node | `[WiFi] connecting/connected/down/back up` | Wi-Fi state changes; `down` explains silent gaps |
| Node | `[MAX30102] not found` / `[sensor] ... init failed` | sensor wiring or power problem |
| Node | `[sensor] no valid PPG reading yet` | finger off / poor contact (no MQTT traffic follows) |
| Node | `[alert] 0 -> 1` | severity transition that triggers a priority send |
| Node | `[link] seq=... -> OK/FAIL` | one line per sample; `FAIL` means publish or ACK failed |
| Node | `[link] no app ACK ...` / `[link] MQTT offline` | priority retries exhausted / sample dropped while offline |
| Accumulator | `connected ... subscribed ...` | broker + subscription OK |
| Accumulator | `MQTT connect failed rc=N (reason)` | rc text names the cause (auth, client id, broker down) |
| Accumulator | `rejected frame ...: auth failure or malformed` | GCM/tag or layout mismatch (check PSK) |
| Accumulator | `authentic replay ... not dispatched` | duplicate seq; expected after a lost ACK |
| Accumulator | `verified frame ... (outbox=N)` | accepted and spooled |
| Accumulator | `hub ingest HTTP 4xx/5xx ...: <body>` | Hub rejected the reading; body carries the reason |
| Accumulator | `outbox dead-lettered id=... soldier=... seq=...` | Permanent reading rejection (400/413/422); row moved to `outbox_dead` |
| Accumulator | `outbox backlog stuck: N queued, oldest Ns, N dead` | Oldest queued row passed `outbox_warn_age_s` (60 s); Hub ingest is down or auth/config is wrong |
| Accumulator | `outbox delivered N ...` / `outbox flush failed` | drain progress or a repeated delivery error |
| Hub | `rejected packet from <ip>: <reason>` | validation failure (field range, shape) |
| Hub | `storage failure soldier=... seq=...` | SQLite write error with traceback |
| Hub | `ingest soldier=... -> row=N` | reading stored (duplicates reuse the row id) |
| Hub | `publish failed rc=N (reason)` / `replayed N buffered` | MQTT forward failure / backlog draining |

If telemetry stops, read from the node serial log outward: Wi-Fi state, sensor
state, then the accumulator's `verified frame`/`rejected` lines, then the Hub's
`ingest`/`publish` lines.

## Troubleshooting

| Symptom | Check |
|---------|-------|
| No dashboard | broker 9001 listener, WS URL, CORS/firewall |
| No hub telemetry | broker 1883, `HUB_MQTT_HOST`, broker logs |
| No node telemetry in accumulator | broker 1883, `MDP_MQTT_HOST`, node Wi-Fi (2.4 GHz/WPA2), AP client isolation, broker logs |
| Node shows no app ACK | accumulator subscribed to `mdp/+/vitals`; GCM/PSK match; accumulator outbox writable (disk full/failure logs `outbox write failed`); `mdp/<node>/ack` not blocked. Hub reachability is *not* required for an ACK — check the outbox separately |
| ACK arrives but dashboard lags | expected during a Hub outage: check the outbox `queued` count; readings drain when ingest recovers |
| Outbox `queued` grows | `HUB_INGEST_URL` unreachable, Hub service down, or `HUB_INGEST_TOKEN` mismatch (HTTP 403) |
| `outbox_dead` grows | Readings failed Hub validation (422): check the `reason` column and the node's sensor/range math |
| Dashboard shows telemetry the Hub never ingested | Benchtop broker is anonymous/plaintext: anyone on the hotspot can publish fake `tactical/#` (or fake `mdp/<node>/ack`) — bench-only assumption; enable broker auth/TLS in production |
| GCM failures | PSK, nonce, AAD, plaintext layout |
| Replays rejected | seq persistence/reset, NVS state |
| Backlog grows | broker connection, QoS1 ACK, hub logs |
