# Audit Resolution — Applied Fixes

> **Historical document (LoRa era).** The Layer 3 fixes and hardware steps below
> describe the retired `lora_link/` transport. Layer 3 is now Wi-Fi/MQTT
> (`wifi_link/`). Layer 1/2 and Hub fixes still apply; see `README.md` for the
> current link and bench procedure.

This file records the fixes applied after the integration audit. The original
audit findings remain in `INTEGRATION_AUDIT.md` for traceability.

## Code issues fixed

| Issue | Resolution |
|-------|------------|
| ESP32 `comms_adapter.cpp` was a plaintext placeholder | Replaced with a real `lora_aead.c` call and persistent sequence source |
| No monotonic 32-bit AEAD sequence | Added `src/sequence_counter.cpp` backed by ESP-IDF NVS; wraps are refused |
| PSK not set at boot | Added `load_provisioned_psk()` + `lora_aead_set_key()` in `src/main.cpp` (bench key stub must be replaced for production) |
| `alert_flag=2` collapsed or rejected | `verifier.py` returns raw int; hub validation accepts 0/1/2; rules map 1→WARNING, 2→CRITICAL |
| 8-bit LoRa ACK seq could collide | Header expanded to 8 bytes with uint32 LE seq; on-air packet is now 40 bytes |
| ESP32 ACK timeout too long | Reduced per-attempt ACK timeout to 800 ms (worst case < 10 s) |
| Hub ACKed before verification | `receiver.py` now ACKs only after `on_packet_received` returns True |
| Hub RX callback was a logging stub | `main.py` now verifies frames and POSTs accepted readings to hub `/ingest` |
| Retransmission after lost ACK was rejected as replay | Added `verify_for_ack()`: authentic replay receives ACK but is not dispatched |
| Hub LWT case mismatch | Hub now publishes uppercase `ONLINE` / `OFFLINE` |
| Root crypto/test files scattered | Moved into `security/` package with compatibility shims |
| LoRa RX imports were script-relative | Converted to package imports with a direct-script fallback |

## Still required on hardware

These cannot be validated by host-side tests:

1. Flash ESP32 with the new adapter, AEAD module, sequence counter, and 40-byte LoRa framing.
2. Replace the bench PSK with secure provisioning.
3. Confirm NVS sequence persistence across ESP32 reboot.
4. Run RF ACK/retry timing on real SX127x hardware.
5. Run the offline-buffer disconnect/reconnect bench test against Mosquitto.
6. Measure DragonBoard hub RAM (< 100 MB) during a 10-minute soak.

## Verification after fixes

- `python -m unittest -v security.test_helpers security.test_vectors` — PASS
- `python -m unittest discover -s tests -p 'test*.py'` — PASS
- `python tests/smoke_test.py` — PASS
- `python tests/worker_test.py` — PASS
- `python tests/ingest_test.py` — PASS
- `npm run build` in `dashboard/` — PASS
