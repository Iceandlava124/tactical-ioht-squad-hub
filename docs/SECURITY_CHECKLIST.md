# Security & Release Checklist

## Cryptography
- [ ] AES-128-GCM PSK is 16 bytes.
- [ ] Nonce is exactly 12 bytes: soldier_id || seq_num || zero6.
- [ ] AAD is exactly frame bytes 0–5.
- [ ] Tag is exactly 16 bytes.
- [ ] Golden vectors pass Python and OpenSSL independently.
- [ ] ESP32 mbedtls output matches golden vector hex.
- [ ] `seq_num` persists in ESP32 NVS across reboot/deep sleep.
- [ ] Sequence refuses wrap at `UINT32_MAX`.
- [ ] Bench PSK is excluded from production build.
- [ ] Production PSK is provisioned securely/eFuse/secure storage.

## Replay protection
- [ ] GCM verification occurs before replay comparison.
- [ ] `seq_num <= last_seq` is rejected for dispatch.
- [ ] Replay state persists in SQLite across hub reboot.
- [ ] Forged frame with high seq does not advance `last_seq`.
- [ ] Authentic replay gets ACK without duplicate dispatch.

## Transport
- [ ] Wi-Fi 2.4 GHz/WPA2 and MQTT 3.1.1 settings match both ends.
- [ ] Vitals and ACK topics use QoS 1; broker does not strip payloads.
- [ ] Priority ACK only after GCM verification and durable spooling.
- [ ] ACK sequence width is 32-bit.
- [ ] Retries stay within 10 s.

## Hub / MQTT
- [ ] Every valid reading persisted before MQTT publish.
- [ ] Fresh reading is durably spooled before the priority ACK is published.
- [ ] Outbox retries are deduplicated by `(soldier_id, seq_num)`.
- [ ] `synced=1` only set from QoS1 `on_publish`.
- [ ] LWT payload is retained `OFFLINE`; connect publishes retained `ONLINE`.
- [ ] Mosquitto TCP 1883 and WebSocket 9001 are separated.
- [ ] Broker authentication/TLS configuration reviewed for final deployment.

## Software supply
- [ ] Dependencies pinned or version-bounded.
- [ ] Python package build passes.
- [ ] Dashboard production build passes.
- [ ] Service runs as unprivileged `squadhub` user.
- [ ] Read/write paths are limited.
