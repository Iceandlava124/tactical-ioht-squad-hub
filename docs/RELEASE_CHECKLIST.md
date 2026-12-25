# Release / Handoff Checklist

## Code
- [ ] All source committed or archived
- [ ] README/version/requirements match deployed binaries
- [ ] Python package installs with `pip install -e .`
- [ ] Hub service starts with systemd
- [ ] Dashboard production build completes
- [ ] ESP32 firmware compiles and is flashed

## Crypto
- [ ] Production PSK provisioned from secure source
- [ ] NVS sequence persisted and tested across reboot
- [ ] Golden vectors pass
- [ ] Tampered packet test passes
- [ ] Replay test passes

## Link (Wi-Fi / MQTT)
- [ ] 2.4 GHz WPA2 hotspot verified; AP client isolation disabled
- [ ] Node connects to broker and publishes `mdp/<node>/vitals`
- [ ] Retained `online` / LWT `offline` observed on `mdp/<node>/status`
- [ ] Priority ACK test passes (app ACK on `mdp/<node>/ack`)
- [ ] Retry test passes under <10 s
- [ ] Broker trace confirms QoS 1 on vitals and ACK topics

## Hub
- [ ] SQLite WAL active
- [ ] Offline ingestion tested
- [ ] Outbox drains after a Hub outage, with no duplicate `(soldier_id, seq_num)`
- [ ] MQTT QoS1 ACK/synced behavior tested
- [ ] LWT ONLINE/OFFLINE tested
- [ ] RAM <100 MB measured

## Dashboard
- [ ] TCP 1883 and WS 9001 listeners verified
- [ ] Telemetry/alerts/status topics visible
- [ ] Replay marker and alert banner verified

## Safety / operations
- [ ] Risk register reviewed
- [ ] Clinical/safe-use disclaimer acknowledged
- [ ] Bench and field operators trained
- [ ] Runbook and incident recovery tested

## Sign-off

| Role | Name | Date | Decision |
|------|------|------|----------|
| Embedded |  |  |  |
| Security |  |  |  |
| Backend |  |  |  |
| Frontend |  |  |  |
| QA |  |  |  |
| Program lead |  |  |  |
