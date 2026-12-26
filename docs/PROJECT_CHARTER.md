# Project Charter — Tactical IoHT MVP

**Project name:** Tactical IoHT Squad Hub MVP  
**Document owner:** Systems Integration Lead  
**Date:** 2026-12-19  
**Status:** Active — code complete, hardware validation pending

## 1. Purpose

Deliver a lightweight, headless system that collects soldier vitals from a wearable ESP32-S2 node, secures them with authenticated encryption, transports them over Wi-Fi/MQTT, buffers them reliably on a DragonBoard 410c hub, and presents them on a laptop command dashboard.

## 2. Problem statement

Field teams need physiological awareness without relying on a always-on IP network at the soldier node. The wearable operates on constrained hardware and battery, while the command post needs reliable, authenticated, near-real-time visibility with offline resilience.

## 3. Objectives

| ID | Objective | Measurable success criteria |
|----|-----------|-----------------------------|
| O1 | Collect vitals on the node | HR, SpO2, battery, node alert at 10 s routine interval |
| O2 | Secure every packet | AES-128-GCM tag verified before accept/ACK; replay protection persists |
| O3 | Local wireless transport | Wi-Fi 2.4 GHz + MQTT (Mosquitto on DragonBoard 410c), <10 s priority alert latency |
| O4 | Reliable hub ingestion | Every authenticated reading durably spooled before ACK, then persisted in SQLite WAL before MQTT publish |
| O5 | Store-and-forward | Offline readings replayed with `is_buffered=true`; `synced` set only after QoS 1 ACK |
| O6 | Operator visibility | Dashboard shows telemetry, alerts, hub status, and replay badges |
| O7 | Fit the target hardware | Hub steady-state RAM < 100 MB on 1 GB ARM64 DragonBoard 410c |

## 4. Scope

### In scope
- ESP32 firmware interfaces and wire contracts
- AES-128-GCM AEAD and replay protection
- Wi-Fi/MQTT link framing and application ACK behavior
- DragonBoard hub ingestion, SQLite buffering, MQTT publishing
- Laptop MQTT dashboard and Mosquitto configuration
- Integration audit, test plans, and operational paperwork

### Out of scope
- Mechanical enclosure and wearable form factor
- RF regulatory certification
- Production key-management hardware (eFuse/HSM) implementation
- Clinical validation of physiological thresholds
- Multi-hub federation / mesh networking

## 5. Stakeholders

| Role | Responsibility |
|------|----------------|
| Embedded engineer | ESP32-S2 firmware, sensor, Wi-Fi/MQTT node |
| Security engineer | AEAD, PSK, replay protection |
| Backend engineer | Hub service, SQLite, MQTT |
| Frontend engineer | Command dashboard |
| QA / integration lead | Audit, bench tests, acceptance |
| Field operator | End-user of the dashboard |

## 6. High-level milestones

| Milestone | Description | Gate |
|-----------|-------------|------|
| M1 | Code restructure and package layout | Complete |
| M2 | Security golden-vector parity | Complete |
| M3 | Integration audit and resolution | Complete |
| M4 | Hardware bench bring-up | Complete — DB410c Debian 21.12 / kernel 5.15.0, all core services active, end-to-end MAX30102 verified (hr=82 spo2=83) |
| M5 | Acceptance and handoff | Complete — repo on main@fb2eacd, CI green (4/4 unit + 14/14 crypto + dashboard), docs updated, no real credentials committed |

## 7. Constraints

- DragonBoard 410c: ARM64, 1 GB RAM, target hub RSS < 100 MB.
- ESP32-S2 nodes: 2.4 GHz Wi-Fi only (no Bluetooth, no LoRa radio).
- No heavy ML frameworks on the hub.
- Python 3.10+; paho-mqtt 1.x.
- Mosquitto over TCP 1883 (hub) and WebSockets 9001 (browser).
- Deterministic AES-GCM nonce: sequence must never repeat under one PSK.

## 8. Sign-off

| Role | Name | Date | Signature |
|------|------|------|-----------|
| Systems lead |  |  |  |
| Embedded lead |  |  |  |
| Security lead |  |  |  |
| QA lead |  |  |  |
