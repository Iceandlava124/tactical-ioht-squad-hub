# ADR-001 — AES-128-GCM for Telemetry Frames

## Status
Accepted.

## Context
The wireless link (currently Wi-Fi/MQTT; previously LoRa) carries physiological data and node identity. It needs confidentiality plus integrity, but the payload is small and the ESP32 has limited CPU/RAM.

## Decision
Use AES-128-GCM with a 16-byte PSK, 12-byte nonce, 6-byte AAD, 10-byte plaintext, and 16-byte tag.

## Consequences
- Single-purpose authenticated encryption without a separate MAC.
- Requires strict nonce uniqueness: persistent 32-bit sequence per node under one PSK.
- Tag failure is indistinguishable from tampering at the application layer and must never advance replay state.

## Alternatives considered
- AES-CBC + HMAC: larger implementation/complexity and more error-prone key separation.
- ChaCha20-Poly1305: valid, but ESP32/mbedtls and golden-vector tooling already centered on GCM.
