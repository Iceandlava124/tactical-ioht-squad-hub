# First-Year Primer — Plain-English Guide

Read this once before your role handbook. Every strange word in the project is
explained here simply.

## The big picture (one sentence)

A small finger sensor reads a soldier's heart rate and oxygen level; a tiny
computer encrypts the reading and sends it over Wi‑Fi to a larger Linux board,
which checks it, saves it, and shows it in a browser chart.

```
Finger sensor (MAX30102)
   │ wires (I²C)
ESP32 (tiny microcontroller)  ── encrypt (AES-GCM) ── Wi‑Fi ──▶ DragonBoard 410c (Linux computer)
                                                                  │ checks + saves (SQLite)
                                                                  └──▶ Browser dashboard (React)
```

## Mini-glossary (start with these)

| Word | Simple meaning |
|---|---|
| **Sensor** | A chip that turns something physical (light from your finger) into numbers. |
| **MAX30102** | The finger sensor chip: shines red + infrared light into skin and measures what comes back. |
| **ESP32** | A small, cheap computer on a chip with built-in Wi‑Fi. Runs our node program. |
| **DragonBoard 410c** | A bigger single-board Linux computer (like a tiny PC, 1 GB RAM) that acts as our hub. |
| **I²C (I2C)** | A 2-wire way for chips on the same board to talk (`SDA` = data, `SCL` = clock). |
| **GPIO** | A general-purpose pin on a chip you can turn on/off or read. |
| **Wi‑Fi 2.4 GHz** | The older, longer-range Wi‑Fi band. Both our boards only support 2.4 GHz (not 5 GHz). |
| **Hotspot** | A phone/router acting as a Wi‑Fi access point that our two boards both join. |
| **IP address** | A device's "postal address" on the network, e.g. `192.168.1.50`. |
| **Port** | A numbered "door" on a device for a specific program (`1883`, `9001`, `5000`, `7681`, `8080`). |
| **MQTT** | A simple messaging system: devices publish messages to "topics", others subscribe. |
| **Broker** | The MQTT post office (Mosquitto program) that forwards messages. |
| **Topic** | A message address like `mdp/s2-node-1/vitals` or `tactical/soldier/1/alerts`. |
| **QoS 1** | "At least once" delivery: sender retries until broker acknowledges. |
| **ACK** | A message saying "I got it". **MQTT PUBACK** ≠ **our app ACK** (see below). |
| **AES-128-GCM** | An encryption method that both hides data and detects tampering with a 16-byte "tag". |
| **PSK** | Pre-shared key: a secret 16-byte number both ends know (bench-only default in `.env.example`). |
| **Nonce** | A number used only once per message; reusing it with the same key is unsafe. |
| **Replay** | An attacker re-sends an old real message. We stop it using a rising sequence number `seq`. |
| **JSON** | Human-readable text format for data: `{"hr_bpm": 74, "spo2_pct": 98}`. |
| **SQLite** | A database stored in a single file (`.db`) — no server needed. |
| **Outbox** | A SQLite "safety notebook": save a verified reading to disk before ACK, then deliver it. |
| **Linux / Debian** | The operating system on the DragonBoard (like Windows, but text-first and free). |
| **Terminal / shell** | A text window where you type commands. |
| **SSH** | Securely typing commands on the DragonBoard from your laptop. |
| **systemd** | Linux's program manager: starts our services automatically at boot and restarts them if they crash. |
| **WebSocket** | A persistent two-way connection from a browser to a server; used for MQTT in the browser on port `9001`. |
| **React / Vite** | The JavaScript framework + dev server used for the browser dashboard. |
| **CI (GitHub Actions)** | A robot that runs our tests automatically every time we push to GitHub. |

## Three ACKs — the most confusing part, made simple

1. **MQTT PUBACK** — broker says "I received your bytes". Does not check the data.
2. **Application ACK** — our accumulator says "I checked the GCM tag, saved it safely,
   and will deliver it". This is what the ESP32 waits for on priority alerts.
3. **Hub HTTP 200** — Hub says "I stored it" (or "I already had this exact reading").

## How to run things (copy-paste basics)

All commands below are run on your **Windows laptop in PowerShell** unless stated.
Our private SSH key lives outside GitHub at:
`<PATH_TO_YOUR_SSH_PRIVATE_KEY>`.

```powershell
# 1. Connect to the DragonBoard (replace IP with current DHCP lease if changed)
$key = "<PATH_TO_YOUR_SSH_PRIVATE_KEY>"
ssh -i $key linaro@192.168.1.50
```

Once inside the board (Linux prompt `linaro@linaro-developer:~$`):
```bash
uname -r                                    # kernel version
systemctl is-active squad-hub squad-hub-rx mosquitto ttyd hdmi-vt
curl http://127.0.0.1:5000/health           # hub health
journalctl -u squad-hub.service -f          # watch live readings (Ctrl+C to stop)
exit                                        # back to laptop
```

From the laptop, open in a browser:
- `http://192.168.1.50:8080` — hub status page
- `http://192.168.1.50:7681` — Linux terminal in the browser (user `linaro`, password `linaro`)

Run Python tests on the laptop:
```powershell
cd <REPO>
& <REPO>\.venv\bin\python.exe -m unittest discover -s tests -v
& <REPO>\.venv\bin\python.exe -m unittest discover -s security -p 'test_*.py' -v
```
Expected: `Ran 4 tests ... OK` and `Ran 14 tests ... OK`.

## Safety rules (memorise these)

1. **Power off before wiring.** Never move MAX30102 wires while ESP32 is powered.
2. **3.3 V only for MAX30102 and ESP32 GPIO** — 5 V can destroy them.
3. **DragonBoard 40-pin header is 1.8 V** — never plug a 3.3 V/5 V serial adapter straight in.
4. **12 V 2 A** supply for DragonBoard, center positive.
5. **Never commit secrets** (Wi‑Fi password, SSH private key, real PSK).

## Where to ask for help

- Your role handbook's **Prompts for your AI tutor** block.
- [../LEARNING_PATH.md](../LEARNING_PATH.md) — 11-module step-by-step course.
- [../TUTOR_PROMPT.md](../TUTOR_PROMPT.md) — general project tutor.
- [../DRAGONBOARD_410C_SETUP.md](../DRAGONBOARD_410C_SETUP.md) — exact board setup/recovery.
