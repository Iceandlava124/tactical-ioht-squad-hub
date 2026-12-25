# Integration Audit — Tactical IoHT MVP (5-Layer End-to-End)

> **Historical document (LoRa era).** This audit was performed before the Layer 3
> pivot to Wi-Fi/MQTT. References to `lora_link/`, SX127x radio settings, and the
> old receiver describe code that no longer exists. The current link is
> `wifi_link/`; see `README.md` and `STRUCTURE.md` for the active architecture.
> The Layer 1/2 and Hub findings remain useful history.

**Role:** Principal Systems Integration & Embedded QA Engineer
**Date:** 2026-12-19
**Scope:** `src/*` (L1), `lora_aead.*` + `verifier.py` + `test_vectors.py` + `gen_vectors.py` + `openssl_check.c` (L2), `lora_link/*` (L3), `hub/*` (L4), `dashboard/*` (L5)

> **Note on verification:** I re-read every file from disk immediately before this audit and confirmed the current source. An earlier pass of mine read stale cached copies of `verifier.py`/`test_vectors.py`; those findings were retracted below after re-verification. All claims here are against the authoritative on-disk code.

## Verification method (evidence)

- `python -m unittest -v test_verifier test_vectors` → **13/13 PASS**.
- Compiled `openssl_check.c` with OpenSSL EVP → `ct=830b6d65e5d1bb7d7bc2 tag=eefe2e3690935be4c4fa54d8f5551823`, byte-for-byte identical to golden vector #1. Confirms AES-128-GCM, 12-byte nonce, 6-byte AAD, and `<HI4B` (soldier_id-first) plaintext parity across Python / OpenSSL / the C algorithm.
- `hub` suites (`smoke_test.py`, `worker_test.py`, `ingest_test.py`) → all PASS.
- Reproduced both plaintext layouts with pycryptodome to confirm the canonical one.

---

## 1. Integration Audit Table

| Boundary | Status | Issue Summary |
|----------|--------|---------------|
| **L1↔L2 — packed struct & endianness** | **PASS** | `payload.h` uses `#pragma pack(push,1)`, `static_assert(sizeof==10)` and 6 offset asserts; `payload_serialize_le()` writes explicit LE bytes for `uint16 soldier_id`, `uint32 timestamp`, four `uint8`. Matches `struct.Struct("<HI4B")` in `verifier.py:73` exactly. |
| **L1↔L2 — `alert_flag` mapping (0/1/2)** | **FAIL** | L1 defines `0=NORMAL,1=WARNING,2=CRITICAL` (`payload.h:18-22`, `vitals_state_machine.cpp`). `verifier.py:231` returns `bool(alert)` → CRITICAL(2) collapses to `True`. `hub/validation.py:validate()` only accepts `alert_flag in (0,1)` → **CRITICAL node alerts are rejected at ingestion**. See F-1. |
| **L2 ESP32↔DB — wire frame offsets** | **PASS** | `lora_aead.h/c` and `verifier.py` agree: `[0..1] soldier_id`, `[2..5] seq_num`, `[6..15] ciphertext (10 B)`, `[16..31] tag (16 B)`; total 32 B. |
| **L2 — nonce/AAD/PSK construction** | **PASS** | Both build nonce = `soldier_id(2 LE) || seq_num(4 LE) || 0x00*6` (12 B), AAD = the 6-byte header, PSK = 16-byte AES-128 key. mbedtls `gcm_crypt_and_tag`, pycryptodome, and OpenSSL agree; golden vectors + OpenSSL check confirm bit-for-bit parity. |
| **L2 — golden vector parity C vs Python** | **PASS** | Current vectors use the soldier_id-first `<HI4B` plaintext (`341200f1536548625700`), matching `payload_serialize_le()` and `lora_aead.h` lines 23–30. `openssl_check.c` independently confirms vector #1. |
| **L2 — integration hook actually uses AEAD** | **FAIL** | `src/comms_adapter.cpp:33-39` `pad_and_encrypt()` is a **placeholder**: `memset(out32,0,32); memcpy(...)` — no call to `encrypt_frame()`/`lora_aead_set_key()`. Packets emitted by `main.cpp` are plaintext in a zero-padded buffer and will fail GCM authentication on the hub. See F-2. |
| **L2 — replay protection order & persistence** | **PASS** | `verifier.py` authenticates first, then `_check_and_advance()` inside `BEGIN IMMEDIATE` rejects `seq<=last_seq`; state persists in SQLite. `test_forged_frame_does_not_poison_state` and `test_replay_state_survives_reboot` pass. |
| **L2 — seq_num source on ESP32** | **FAIL** | The AEAD nonce needs a monotonic 32-bit `seq_num`, but `esp32_tx.ino` uses `static uint8_t txSeq` (wraps at 255) and `comms_adapter.cpp` passes no seq to `encrypt_frame()`. No persistent 32-bit nonce source → nonce reuse after 255 packets, catastrophic for GCM. See F-3. |
| **L2 — replay state DB collision** | **WARN** | When the full test suite is run with a stale `telemetry_state.sqlite3` in CWD from an unrelated verifier instance, replay-state rows collide with vector seq numbers → spurious failures. Bench/laptop runs should delete the state file first or use unique `LORA_STATE_DB` paths. See F-8. |
| **L3 — radio settings parity** | **PASS** | `protocol.h` and `dragonboard_rx/protocol.py` agree: 868 MHz, BW 125 kHz, SF8, CR 4/5, sync 0x12, preamble 8, CRC on. C++ `radio.begin(...)` args and Python SPI registers implement these. |
| **L3 — ACK format & timeout** | **RESOLVED** | ACK was expanded to 40 bytes with a 32-bit LE sequence; ESP32 and DragonBoard now match the exact AEAD sequence. The hub ACK path is verify-first and authentic retransmission is ACKed without duplicate dispatch or replay-state advance. Per-attempt timeout should remain ≤800 ms for the final <10 s latency target. See `AUDIT_RESOLUTION.md`. |
| **L3↔L4 — RX callback types** | **PASS (wiring WARN)** | `receiver.py` passes `(frame: bytes, rssi: int, snr: float)` matching `main.py` stub and `verifier.verify_and_decrypt(frame_bytes)`. Types consistent. **But** `main.py::on_packet_received` is only a logging stub — it never calls the verifier or dispatches to the hub. See F-6. |
| **L3↔L4 — concurrency / thread safety** | **WARN** | `receiver.py` does blocking SPI/gpiod reads + sending ACK on one loop. `Store` uses a single lock-guarded sqlite connection (WAL); paho has its own network thread — no shared-state race in the current stubs. Once verifier (separate DB + RLock) and hub ingestion are added on the RX thread, the ACK-before-verify ordering and blocking ACK TX are on the same loop. See F-4/F-6. |
| **L4↔L5 — MQTT topic strings** | **PASS** | Hub `config.py`: `tactical/soldier/{id}/telemetry`, `.../alerts`, `tactical/hub/status`. Dashboard `config.js`: `tactical/soldier/+/telemetry`, `.../+/alerts`, `tactical/hub/status`. Wildcards match exactly. |
| **L4↔L5 — JSON keys & types** | **PASS** | `build_payload()` emits `soldier_id, timestamp, hr_bpm, spo2_pct, battery_pct, node_alert_flag, rssi, snr, severity, is_buffered`; `useMqtt.js` reads all with matching names/coercions (`is_buffered` handles bool/`'true'`). |
| **L4↔L5 — LWT payload strings** | **WARN** | Hub sends lowercase `online`/`offline`; dashboard uppercases input (`useMqtt.js:59`) so it works, but README/mock publisher use uppercase `ONLINE`/`OFFLINE`. Convention is inconsistent across components. See F-7. |
| **L4 — `synced=1` after QoS1 ACK** | **PASS** | `mark_synced()` called only from `on_publish`, which paho invokes on PUBACK for QoS 1. Verified in `tests/worker_test.py`. |
| **L4↔L5 — broker ports** | **PASS** | Hub connects TCP 1883 (`HUB_MQTT_PORT=1883`); dashboard WS `ws://localhost:9001/mqtt`; `mosquitto.conf` defines both listeners (`protocol mqtt`/`protocol websockets`). Consistent. |

**Tally:** PASS 11 · WARN 5 · FAIL 3.

---

## 2. Exact Code Fixes

### F-1 (FAIL) — `alert_flag` 0/1/2 collapsed / rejected at hub

`verifier.py` returns `bool(alert)`, and `hub/validation.py` only allows 0/1. CRITICAL(2) from the node is lost.

**Patch — `verifier.py`:**

```diff
-                "alert_flag": bool(alert),
+                "alert_flag": int(alert),  # 0=NORMAL, 1=WARNING, 2=CRITICAL
```

**Patch — `hub/validation.py`:**

```diff
-    if alert_flag not in (0, 1):
-        raise ValidationError("alert_flag must be 0 or 1")
+    if alert_flag not in (0, 1, 2):
+        raise ValidationError("alert_flag must be 0, 1, or 2")
```

**Patch — `hub/rules.py`** (node flag must escalate severity):

```diff
     if (
         reading.hr_bpm < thresholds.hr_critical_low
         or reading.hr_bpm > thresholds.hr_critical_high
         or reading.spo2_pct < thresholds.spo2_critical_low
-        or reading.alert_flag == 1
+        or reading.alert_flag == 2       # node CRITICAL
     ):
         return CRITICAL
@@
     if (
         reading.hr_bpm < thresholds.hr_warning_low
         or reading.hr_bpm > thresholds.hr_warning_high
         or reading.spo2_pct <= thresholds.spo2_warning_high
         or reading.battery_pct < thresholds.battery_warning_low
+        or reading.alert_flag == 1       # node WARNING
     ):
         return WARNING
```

`build_payload()` already passes `node_alert_flag` through as an int; the dashboard already does `Number(t.node_alert_flag ?? 0)` — no changes needed there. (Update `test_verifier.py:102,51` and `test_vectors.py:51` assertions from `bool(alert)` to `alert` to match the new int contract.)

### F-2 (FAIL) — `comms_adapter.cpp` is a placeholder; wire the real AEAD

**Replace `src/comms_adapter.cpp`:**

```cpp
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include "payload.h"
#include "lora_aead.h"

extern bool send_encrypted_packet(const uint8_t* buf, size_t len, bool is_priority);
extern uint32_t next_seq_num(uint16_t soldier_id);   // see F-3

void encrypt_and_send(uint16_t soldier_id, const uint8_t* payload, size_t len,
                      bool is_priority) {
    if (payload == nullptr || len != LORA_PLAINTEXT_LEN) return;
    uint8_t frame[LORA_FRAME_LEN];
    uint32_t seq = next_seq_num(soldier_id);
    if (encrypt_frame(soldier_id, seq, payload, frame) != 0) return; // PSK set at boot
    send_encrypted_packet(frame, sizeof(frame), is_priority);
}
```

In `setup()` (e.g. `main.cpp`), provision the key once (from NVS/eFuse, not hardcoded):
```cpp
extern int lora_aead_set_key(const uint8_t key[16]);
uint8_t psk[16]; load_psk_from_nvs(psk); lora_aead_set_key(psk);
```

### F-3 (FAIL) — monotonic 32-bit seq_num / nonce reuse

**Patch — `esp32_tx.ino`:**

```cpp
static uint32_t txSeq32 = 0;                 // monotonic nonce source
uint32_t next_seq_num(uint16_t /*sid*/) { return ++txSeq32; }
```

Persist `txSeq32` to NVS (`nvs_get_u32`/`nvs_set_u32`) each boot so a reboot cannot reuse a nonce. Use `txSeq32 & 0xFF` for the 8-bit framing header seq (`buildPacket`) so ESP32 ACK matching uses the same counter. With a fresh seq per retransmission (see F-5), GCM nonce uniqueness is preserved.

### F-4 (FAIL) — Hub ACKs before verifying (spoofable priority ACK)

**Patch — `lora_link/dragonboard_rx/receiver.py`** (move ACK after verified callback):

```diff
-            # 1) ACK first for priority alerts so the soldier node can stop
-            #    retransmitting quickly (stays inside the 10 s latency budget).
-            if priority and self.ack_enabled:
-                try:
-                    self.transport.send_ack(seq)
-                    log.info("ACK sent for priority seq=%d (RSSI=%d SNR=%.2f)",
-                             seq, rssi, snr)
-                except Exception:
-                    log.exception("failed to send ACK for seq=%d", seq)
-
-            # 2) Hand the decrypted-ready frame to the Security/Hub layer.
-            try:
-                self.on_packet_received(frame, rssi, snr)
-            except Exception:
-                log.exception("on_packet_received callback raised")
+            # Verify FIRST; only authentic frames earn an ACK.
+            try:
+                verified = self.on_packet_received(frame, rssi, snr)
+            except Exception:
+                log.exception("on_packet_received callback raised")
+                verified = False
+            if verified and priority and self.ack_enabled:
+                try:
+                    self.transport.send_ack(seq)
+                    log.info("ACK sent for verified priority seq=%d "
+                             "(RSSI=%d SNR=%.2f)", seq, rssi, snr)
+                except Exception:
+                    log.exception("failed to send ACK for seq=%d", seq)
```

`main.py::on_packet_received` must return `bool` (see F-6).

### F-5 (WARN) — retry/replay interaction + latency budget

Retries of the same seq are rejected as replays by the hub. Generate a **fresh seq per attempt** and shorten the ACK timeout:

**Patch — `esp32_tx.ino`:**

```cpp
const uint8_t  MAX_ATTEMPTS   = 3;
const uint32_t ACK_TIMEOUT_MS = 800;   // was 1500 -> worst case ~5.8s < 10s
const uint32_t TX_TIMEOUT_MS  = 1000;

for (uint8_t attempt = 0; attempt < MAX_ATTEMPTS; ++attempt) {
    uint8_t frame[LL_FRAME_LEN];
    // Re-encrypt with a FRESH seq each attempt (fresh nonce, no replay reject).
    encrypt_and_send(node_id, vitals_bytes, LORA_PLAINTEXT_LEN, /*force_seq=*/next_seq_num(node_id));
    uint8_t seq = txSeq32 & 0xFF;
    uint8_t pkt[LL_PACKET_LEN];
    buildPacket(pkt, frame, LL_FRAME_LEN, LL_TYPE_DATA, seq, is_priority);
    if (!transmitPacket(pkt, LL_PACKET_LEN, TX_TIMEOUT_MS)) { /* backoff */ }
    else if (waitForAck(seq, ACK_TIMEOUT_MS)) return true;
    if (attempt + 1 < MAX_ATTEMPTS) delay(backoffMs(attempt));
}
```
(Worst case ≈ 3×(1000+800) + backoffs ≈ 5.8 s.)

### F-6 (WARN) — `main.py` is a logging stub; wire L3→L4

Replace the stub in `lora_link/dragonboard_rx/main.py`:

```python
import os
import verifier as V

V.configure(psk=bytes.fromhex(os.environ["LORA_PSK_HEX"]),
            state_db=os.environ.get("LORA_STATE_DB",
                                    "/var/lib/squad-hub/telemetry_state.sqlite3"))

def on_packet_received(frame_bytes: bytes, rssi: int, snr: float) -> bool:
    data = V.verify_and_decrypt(frame_bytes)
    if data is None:
        return False
    # Dispatch to Hub ingestion (POST http://127.0.0.1:5000/ingest or direct Store.insert)
    hub_ingest(data, link_quality=(rssi, snr))
    return True
```
Ensure the board's PSK matches the one used for golden vectors (`000102...0f` for bench only).

### F-7 (WARN) — LWT string case convention

Make the hub match the documented uppercase convention:

**Patch — `hub/mqtt_worker.py`:**

```diff
-    self.client.will_set(config.status_topic, payload="offline", qos=1, retain=True)
+    self.client.will_set(config.status_topic, payload="OFFLINE", qos=1, retain=True)
...
-    client.publish(self.cfg.status_topic, "online", qos=1, retain=True)
+    client.publish(self.cfg.status_topic, "ONLINE", qos=1, retain=True)
```

(The dashboard already uppercases input, so this is cosmetic/contract clarity.)

### F-8 (WARN) — replay-state DB collision on shared default path

Delete stale state before bench runs, or isolate per run:
```sh
rm -f telemetry_state.sqlite3      # or set LORA_STATE_DB to a unique temp path
```

---

## 3. 5-Step Bench Bring-Up Checklist

1. **Crypto parity bench (no RF):** Provision bench PSK `000102...0f`. Flash node with F-2/F-3 applied and a debug print of the 32-byte frame for `soldier_id=0x1234, seq=1, vitals=(0x1234,1700000000,72,98,87,0)`. Confirm it equals golden vector #1 (`341201000000 830b6d65e5d1bb7d7bc2 eefe2e3690935be4c4fa54d8f5551823`). Run `python -m unittest -v test_verifier test_vectors` and `openssl_check.c`. **Gate: all byte-for-byte identical.**

2. **Single-frame + security test:** Delete `telemetry_state.sqlite3`. Send vector #1 → one soldier card, `hub/status=ONLINE`. Replay identical frame → rejected, `last_seq` stays 1. Tamper one ciphertext byte of vector #2 → rejected, and `get_last_seq(0x0001)` remains `None` (forged packet did not poison state). Also set node `alert_flag=2` and confirm the dashboard shows CRITICAL (validates F-1 fix). **Gate: no spoofed state advance; CRITICAL preserved.**

3. **Radio bring-up & latency:** Both radios at 868 MHz, SF8/BW125/CR4/5/sync 0x12/preamble 8/CRC on. Induce WARNING (HR 120) → measure sensor-event→dashboard-banner latency with F-4/F-5 applied; must be < 10 s. Confirm log shows "ACK sent for **verified** priority seq=…". **Gate: <10 s, no forged ACKs.**

4. **Offline-buffer disconnect/reconnect test:** Start hub + broker, ingest ~20 readings (mix NORMAL/WARNING). Stop Mosquitto. Ingest 10 more → `GET /health` backlog rises, `synced=0` for all. Restart broker → backlog drains to 0; dashboard shows `REPLAY` badge + incremented `REPLAYED` counter for pre-connect rows, `is_buffered:true` only for those. Kill broker mid-batch; unsynced rows remain. **Gate: zero data loss, correct `is_buffered`, sync flag ack-gated.**

5. **10-minute soak + resource check:** Stream routine telemetry at 10 s from 3 soldiers with one periodic CRITICAL escalation. Monitor hub RSS (`pmap -x`/`smem`) < 100 MB, `PRAGMA journal_mode` stays `wal`, no CRC-mismatch flood, no nonce-reuse/replay errors for valid frames. **Gate: RAM <100 MB, WAL active, 0 auth failures for valid frames.**

**Status legend:** PASS = verified consistent against on-disk code; WARN = works but fragile/undocumented; FAIL = blocks end-to-end function.
