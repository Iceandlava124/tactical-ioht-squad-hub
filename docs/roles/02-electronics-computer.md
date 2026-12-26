# Seat M2 — Electronics & Computer Engineering (First Year)

> **Your job in one line:** make the small computer (ESP32) send readings and
> make the bigger Linux board (DragonBoard 410c) receive, check, save, and show them.

You do **not** need to know Linux or embedded programming yet. Start with the
primer, then go step by step.

## 1. Plain English + mini-glossary

| Word | Meaning here |
|---|---|
| **Firmware** | The program saved inside the ESP32 chip (runs when powered, no operating system needed). |
| **FreeRTOS** | A tiny real-time operating system: lets the ESP32 run two jobs "at once". |
| **Task** | One job with its own stack and priority (e.g. read sensor vs send Wi‑Fi). |
| **Queue** | A safe to-do list passing messages between tasks. |
| **Linux / Debian** | The operating system on the DragonBoard 410c. |
| **Terminal / SSH** | Typing Linux commands on the board from your laptop. |
| **systemd** | The Linux manager that auto-starts our programs and restarts crashes. |
| **Mosquitto** | The MQTT "post office" program (port 1883 for boards, 9001 for browser). |
| **Outbox** | A SQLite file where verified readings are safely written before we ACK them. |
| **Hub** | The Python program that accepts readings (`POST /ingest`) and saves them. |
| **PlatformIO / pio** | The tool that compiles and uploads ESP32 firmware from Windows. |
| **fastboot / EDL** | Qualcomm board recovery modes used only if Linux won't boot. |

## 2. What already works on our bench

- The ESP32 firmware builds with `pio run -e esp32dev` and uploads to **COM6**.
- It uses **two FreeRTOS tasks**: `sensorTask` (priority 1, reads MAX30102) and
  `linkTask` (priority 2, Wi‑Fi + MQTT + AES-GCM + ACK wait), connected by an
  **8-slot queue**.
- The DragonBoard 410c runs **Linaro Debian 21.12 / kernel 5.15.0** at static IP
  **`192.168.1.50`**, with these services active:
  - `mosquitto` (1883 MQTT + 9001 WebSocket)
  - `squad-hub` (HTTP `:5000`, `/health`, `/ingest`)
  - `squad-hub-rx` (subscribes `mdp/+/vitals`, verifies, spools to outbox, ACKs)
  - `hdmi-vt` (shows Linux login on HDMI), `ttyd` (browser terminal `:7681`),
    `hub-status-web` (status page `:8080`), `ssh`, `NetworkManager`.
- End-to-end verified: real MAX30102 readings from ESP32 → AES-GCM → MQTT →
  accumulator → Hub → `hub.db` (`readings` table, 19+ rows) → app ACK back to ESP32.
- Important bug already fixed: `security/aead.py` uses
  `sqlite3.connect(..., check_same_thread=False)` so the MQTT callback thread can
  read replay state safely. If you rebuild the hub, keep that fix.

## 3. Learn step by step (from zero)

**Stage 1 — What a program is (1 hr)**
- Source code → compiler → executable/firmware.
- Variables, `if`, loops, functions — enough Python/C to read our files.

**Stage 2 — The tiny computer (2–3 hrs)**
- Microcontroller vs PC; what `setup()` and `loop()` are.
- FreeRTOS tasks, priority, stack, `vTaskDelay`, queues.
- Persistent counter in NVS (`Preferences`) so `seq` doesn't restart at 1 after reboot.

**Stage 3 — Wi‑Fi & MQTT (2–3 hrs)**
- IP address, port, topic, publisher/subscriber, broker, QoS 1, retained, LWT.
- Binary payloads: our 40-byte packet is bytes, not text.

**Stage 4 — Linux basics (3–4 hrs)**
- Files/folders, `ls`, `cat`, `cd`, `grep`, `curl`, `journalctl`.
- `systemctl status/start/restart`, what a systemd `.service` file is.
- SSH from Windows with a private key.

**Stage 5 — Our two hub programs (3–4 hrs)**
- `squad-hub-rx` = accumulator: verify → save to outbox → commit seq → ACK → POST.
- `squad-hub` = HTTP ingest + SQLite + MQTT worker to dashboard.
- Why ACK happens before Hub POST (Hub may be offline; outbox is the safety net).

**Stage 6 — Recovery & dashboard plumbing (2 hrs)**
- Boot switches S6, fastboot (`Vol−`), EDL (`Vol+ + Vol−`), QDL recovery.
- Browser dashboard wiring: Mosquitto WebSocket `ws://192.168.1.50:9001/mqtt`.

## 4. Try it on the bench

All SSH commands use:
```powershell
$key = "<PATH_TO_YOUR_SSH_PRIVATE_KEY>"
```
Firmware commands run in `<REPO>`.

| # | Exercise | Expected |
|---|---|---|
| S1 | `pio run -e esp32dev` | `SUCCESS`, ~790 KB flash |
| S2 | `pio run -e esp32dev -t upload` (with SIMULATE_VITALS 1) | `Hash of data verified`, `[link] seq=... -> OK` on COM6 |
| S3 | `ssh -i $key linaro@192.168.1.50 'curl http://127.0.0.1:5000/health'` | `{"status":"ok","backlog":0}` |
| S4 | `ssh -i $key linaro@192.168.1.50 'systemctl is-active mosquitto squad-hub squad-hub-rx ttyd hdmi-vt'` | all `active` |
| S5 | `ssh -i $key linaro@192.168.1.50 'journalctl -u squad-hub.service -f'` | `ingest soldier=1 seq=... hr=... spo2=...` lines |
| S6 | Open `http://192.168.1.50:8080` in browser | Status page with kernel, services, DB counts |
| S7 | Open `http://192.168.1.50:7681` | Linux login prompt in browser (`linaro`/`linaro`) |

## 5. Check yourself (answer out loud)

1. Why do we need **two** tasks in the ESP32 instead of one loop?
2. What is the difference between MQTT PUBACK and our application ACK?
3. Why is a reading saved to the outbox before the ACK is sent?
4. What happens if `squad-hub` (the HTTP Hub) is stopped for 2 minutes?
5. Which port does the browser use for MQTT, and why not 1883?

## 6. Prompts for your AI tutor (copy-paste)

> You are teaching me (a **first-year electronics & computer engineering
> student**) my part of the Tactical IoHT Squad Hub. Explain everything in plain
> English, define every technical word the first time, use small step-by-step
> lessons, and never assume I know Linux or embedded systems already. Use only
> `docs/roles/00-first-year-primer.md`, `docs/roles/02-electronics-computer.md`,
> `wifi_link/esp32_s2_node/wifi_s2_node.ino`, `wifi_link/dragonboard_rx/`,
> `hub/`, `deploy/`, and `docs/DRAGONBOARD_410C_SETUP.md`. For each topic: why
> it exists → simple explanation → exact file/command → one small exercise → one
> short checkpoint question. Wait for my answer. Never invent commands or files.

**Good follow-up prompts:**
- "Explain FreeRTOS tasks and queues using a kitchen analogy, then show our `sensorTask` and `linkTask`."
- "Walk me through one reading from `handle_message()` to `hub.db` in 8 simple steps."
- "Explain why `check_same_thread=False` was needed in `security/aead.py` like I'm new to threads."
- "What does a systemd `.service` file do, line by line, for `squad-hub.service`?"
- "Quiz me on ports 1883, 9001, 5000, 7681, 8080; grade honestly."

## 7. What to hand in

- Screenshot of a successful `pio run` and a live `[link] ... -> OK` serial line.
- Output of `curl /health` and `journalctl -u squad-hub.service -f` showing one reading.
- Answers to the 5 checkpoint questions.
