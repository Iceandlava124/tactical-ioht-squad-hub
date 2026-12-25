# Bill of Materials — Tactical IoHT MVP

## 1. Electronics

| Item | Purpose | Qty | Status |
|------|---------|-----|--------|
| ESP32-S2-DevKitM-1 (2.4 GHz Wi-Fi) | Soldier wearable MCU | 1+ | Required |
| MAX30102 sensor | HR/SpO2 acquisition (simulated on bench without it) | 1+ | Required |
| DragonBoard 410c (1 GB RAM) | Squad hub: Mosquitto broker + accumulator + Hub | 1 | Required |
| Phone hotspot (2.4 GHz, WPA2) or 2.4 GHz AP | Bench network + DHCP | 1 | Required |
| LiPo battery + charging circuit | Node power | 1+ | TBD |
| Battery voltage divider | Battery percentage estimate | 1+ | Required |
| Micro-USB cables | Power + flashing/serial monitor | 2+ | Required |

## 2. Laptop / software

| Item | Purpose |
|------|---------|
| Windows/Linux laptop | Dashboard, test tools, optional Mosquitto |
| Mosquitto broker | TCP 1883 + WebSocket 9001 (runs on DragonBoard 410c) |
| Chromium/Firefox | MQTT dashboard |
| Node.js 20+ | dashboard build |
| Python 3.10+ | hub, accumulator, verifier, tests |

## 3. Python dependencies

- paho-mqtt >=1.6.1,<2.0
- cryptography (preferred) or pycryptodome

## 4. Firmware dependencies

- Arduino ESP32 core (or ESP-IDF) — ESP32-S2 target
- MAX30102 library
- MQTT library with QoS 1 publish + Last Will support: `arduino-mqtt` ("MQTT" by Joel Gaehwiler)
- mbedtls AES-GCM (bundled with Arduino-ESP32)
- ESP32 NVS via `Preferences` (sequence persistence)

## 5. Tools for bring-up

- Phone hotspot with 2.4 GHz / WPA2 selected
- Laptop packet sniffer / MQTT client (`mosquitto_sub`, `mosquitto_pub`)
- USB serial monitor
- Multimeter
- `smem`, `pmap`, `systemctl`, `sqlite3`
