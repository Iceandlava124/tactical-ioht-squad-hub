# Final Project Structure

```
MDP/
  pyproject.toml                  editable install + console entry points
  README.md                       single source of truth for setup/contracts
  INTEGRATION_AUDIT.md            original 5-layer interface audit
  AUDIT_RESOLUTION.md             fixes applied after audit
  STRUCTURE.md                    this file

  security/                       Layer 2 (canonical)
    __init__.py                   public API re-exports
    aead.py                       FrameVerifier, replay state, crypto
    test_helpers.py               encoder + unit tests
    test_vectors.py               golden-vector tests
    gen_vectors.py                vector generator
    openssl_check.c               independent EVP cross-check

  verifier.py                     compatibility shim -> security.aead
  test_verifier.py                compatibility shim -> security.test_helpers
  test_vectors.py                 compatibility shim -> security.test_vectors
  gen_vectors.py                  compatibility shim -> security.gen_vectors
  lora_aead.c/.h                  ESP32/mbedtls implementation
  openssl_check.c                 legacy root cross-check (kept for old docs)

  wifi_link/                      Layer 3 — Wi-Fi/MQTT link
    __init__.py
    protocol.h                    shared C wire format (40-byte packet)
    protocol.py                   Python wire format + topic helpers
    esp32_s2_node/
      wifi_s2_node.ino            ESP32-S2 Wi-Fi/MQTT node (FreeRTOS tasks)
    dragonboard_rx/
      __init__.py
      main.py                     accumulator entry point / CLI
      accumulator.py              MQTT subscribe -> verify -> spool -> hub ingest -> app ACK
      outbox.py                   durable spool of verified readings awaiting the Hub

  src/                            Layer 1 firmware
    comms_adapter.cpp             payload -> AES-GCM -> Wi-Fi/MQTT link (real AEAD)
    sequence_counter.cpp          persistent 32-bit seq (NVS)
    sequence_counter.h
    main.cpp                      PSK setup, telemetry loop
    payload.h/.cpp                packed 10-byte LE TelemetryPayload
    config.h, pin_mapping.h,
    max30102_sensor.*,
    vitals_state_machine.*

  hub/                            Layer 4
    config.py, schema.py, validation.py, rules.py,
    store.py, mqtt_worker.py, ingest.py, service.py

  tests/                          hub integration tests
    __init__.py, test_all.py,
    smoke_test.py, worker_test.py, ingest_test.py

  deploy/
    squad-hub.service             systemd unit (Hub)
    squad-hub-rx.service          systemd unit (Wi-Fi/MQTT accumulator)

  dashboard/                      Layer 5
    README.md, mosquitto.conf, mock_publisher.py,
    src/, dist/, package.json, ...
```

Status: host-side code complete and green; Wi-Fi/MQTT bench validation pending. The
LoRa radio link and shields are retired for now (Layer 2 crypto files keep their
historical `lora_aead.*` names).
