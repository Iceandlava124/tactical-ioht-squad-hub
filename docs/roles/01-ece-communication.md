# Seat M1 — Electronics & Communication Engineering (First Year)

> **Your job in one line:** make sure the finger sensor gives real, clean signals
> and the Wi‑Fi link and power are safe and reliable.

**You don't need to know any of this yet.** Start with the glossary, then follow
the steps in order.

## 1. Plain English + mini-glossary

| Word | Meaning here |
|---|---|
| **MAX30102** | Tiny finger sensor: shines red + infrared light, measures light coming back. |
| **PPG** | The wavy light signal from the finger; heartbeats make small bumps in it. |
| **I²C / SDA / SCL** | Two wires that let the ESP32 read the sensor. `SDA` carries data, `SCL` is a clock tick. |
| **FIFO** | A small waiting line inside the sensor that holds up to 32 samples. |
| **RSSI** | Wi‑Fi signal strength in dBm: `-40` strong, `-80` weak. |
| **AP isolation** | A router setting that blocks devices from talking to each other even on the same Wi‑Fi. |
| **Level shifting** | Converting a 3.3 V signal down to 1.8 V so a chip doesn't get damaged. |

## 2. What already works on our bench

- MAX30102 is wired to a **classic ESP32 DevKit** with **4 wires**:
  VIN → **3.3 V**, GND → **GND**, SDA → **GPIO 21**, SCL → **GPIO 22**.
  The other two pins (INT, RDY) are unused because our code polls the FIFO.
- Sensor address is `0x57`. It uses red + infrared LEDs (green LED off).
- At 25 samples/second, the 32-sample FIFO holds about **1.3 seconds** of data —
  too short to wait for a slow network reply, which is why the firmware uses two
  separate tasks.
- With a finger on the sensor, it produced **hr=82, spo2=83**, which travelled
  all the way to the Hub database and got an app ACK.
- Wi‑Fi is **2.4 GHz only** on both boards; both must join the same hotspot with
  AP/client isolation OFF.
- DragonBoard uses a **12 V, 2 A** power supply; its 40-pin header is **1.8 V**
  logic (never connect 3.3 V serial directly).

## 3. Learn step by step (from zero)

**Stage 1 — Electricity & safety (1–2 hrs)**
- Voltage, current, resistance, ground, series vs parallel.
- Why 3.3 V vs 5 V vs 1.8 V matters; what "logic level" means.
- How to use a multimeter: measure voltage across VIN/GND; check continuity of GND.

**Stage 2 — How chips talk (2 hrs)**
- What a GPIO pin is. I²C as "two wires + addresses": SDA, SCL, address `0x57`.
- Why pull-up resistors exist (I²C pins are open-drain).
- What a FIFO is: a queue inside the chip so the processor doesn't have to read every microsecond.

**Stage 3 — How a finger sensor works (2 hrs)**
- Red and infrared light pass through skin; blood absorbs different amounts,
  especially with each heartbeat and depending on oxygen level.
- PPG waveform: AC (pulsing) + DC (constant) part.
- Why motion and loose contact create bad readings; why skin-contact gating exists.

**Stage 4 — Radio & networking basics (2–3 hrs)**
- 2.4 GHz vs 5 GHz Wi‑Fi; channels; WPA2 password.
- IP address, subnet, DHCP, gateway; why both boards must be on the same subnet.
- RSSI in dBm; AP/client isolation; what "LWT/offline" means when Wi‑Fi drops.

**Stage 5 — Board hardware & recovery (2 hrs)**
- DragonBoard 410c LEDs: LED1 heartbeat (~1 Hz), LED2 eMMC, LED3 SD.
- Boot switches S6: `0000` = eMMC, `0100` = SD card.
- What fastboot and EDL (Qualcomm 9008) are — ask M2 before using them.

## 4. Try it on the bench

| # | Exercise | What you should see |
|---|---|---|
| H1 | With power **OFF**, trace the 4 MAX30102 wires with a multimeter | VIN→3.3 V, GND→GND, SDA→21, SCL→22; no 5 V |
| H2 | Ask M2 to flash `SIMULATE_VITALS 0`, then watch serial on COM6 at 115200 | `[MAX30102] initialised` |
| H3 | Put a finger on the sensor; watch hub live log (ask M2 for the SSH command) | `hr_bpm`, `spo2_pct` near real values, e.g. 82 / 83 |
| H4 | Lift finger for 30 s | No new readings (skin-contact gate blocks fake zeros) |
| H5 | Move ESP32 farther from router; watch `[WiFi] ... RSSI` | RSSI becomes more negative (weaker) |
| H6 | Observe DragonBoard LEDs for 1 minute | LED1 blinks steadily ~1 Hz; LED2 flickers on eMMC writes |

## 5. Check yourself (answer out loud)

1. Why do we only connect **4** of the 6 MAX30102 pins?
2. What would happen if VIN went to 5 V? What if DB410c UART went to a 3.3 V pin?
3. Why is the 32-sample FIFO (≈1.3 s) a reason to keep sensor code separate from network code?
4. Both boards say "connected" to Wi‑Fi, but MQTT fails. What router setting might be the cause?

## 6. Prompts for your AI tutor (copy-paste)

> You are teaching me (a **first-year electronics & communication student**) my
> part of the Tactical IoHT Squad Hub. Explain things in plain English with tiny
> everyday analogies, no assumed prior knowledge, and define every technical
> word the first time you use it. Use only `docs/roles/00-first-year-primer.md`,
> `docs/roles/01-ece-communication.md`, `docs/DRAGONBOARD_410C_SETUP.md`, and
> `wifi_link/esp32_s2_node/wifi_s2_node.ino`. For each topic: why it exists →
> simple explanation → exact wire/pin/command → one small exercise → one short
> checkpoint question. Wait for my answer before moving on. Never invent pins,
> voltages, or commands; if unsure, ask me to paste the output.

**Good follow-up prompts:**
- "Explain I²C like two people passing notes, then map SDA/SCL/0x57 to our MAX30102 wiring."
- "What is PPG, and why does the sensor need red and infrared light instead of one colour?"
- "Explain RSSI in dBm with everyday examples, and why -70 dBm is weaker than -40 dBm."
- "Make me a pre-power-on wiring checklist for MAX30102 + ESP32 + DragonBoard."
- "Quiz me with 5 simple questions on safety and wiring; grade my answers honestly."

## 7. What to hand in

- A labelled photo or drawing of the 4-wire MAX30102 → ESP32 connection.
- Answers to the 4 checkpoint questions.
- One short paragraph: "Why 3.3 V, why 1.8 V header, and what AP isolation does."
