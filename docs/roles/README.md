# Tactical IoHT — Team Role Handbooks (5 first-year students)

Welcome! You are a **team of 5 first-year students** building a soldier-health
monitoring prototype. None of these handbooks assume you already know embedded
systems, cryptography, Linux, or data science. Every page starts from simple
ideas and builds up to the exact files in this repo.

## Start here (everyone)

0. **[00-first-year-primer.md](00-first-year-primer.md)** — plain-English
   glossary and "how to run things" guide. Read this first.

Then read **your own seat**:

| Seat | Your degree | Handbook | In one sentence |
|---|---|---|---|
| **M1** | Electronics & Communication Engineering | [01-ece-communication.md](01-ece-communication.md) | The sensor, wires, radio signal, and power |
| **M2** | Electronics & Computer Engineering | [02-electronics-computer.md](02-electronics-computer.md) | The ESP32 code, DragonBoard computer, and the programs that move data |
| **M3** | Data Science (1 of 2) | [03-data-science-signals.md](03-data-science-signals.md) | Turning messy heart/SpO2 readings into clean numbers and alerts |
| **M4** | Data Science (2 of 2) | [04-data-science-analytics-dashboard.md](04-data-science-analytics-dashboard.md) | Looking at stored data, charts, dashboard, and future AI ideas |
| **M5** | Cybersecurity Engineering | [05-cybersecurity.md](05-cybersecurity.md) | Keeping the messages secret, untampered, and not replayed |

Shared tasks that belong to the whole team:
**[shared-operations.md](shared-operations.md)** — tests, GitHub, documentation,
and keeping the bench running.

## What each handbook contains

1. **In plain English** — what your part does, with a mini-glossary.
2. **What already works** — simple facts about our finished bench.
3. **Learn step by step** — from zero to the project, in small pieces.
4. **Try it on the bench** — copy-paste commands + what you should see.
5. **Check yourself** — short questions to answer out loud.
6. **Prompts for your AI tutor** — copy-paste text that teaches *you* at first-year level.
7. **What to hand in** — small deliverables for your portfolio/grade.

## Ground rules for the team

- This is a **student engineering prototype**, not a medical device.
- The Wi‑Fi password, SSH key, and real PSK are **never** put in GitHub.
- If you break the board, [../DRAGONBOARD_410C_SETUP.md](../DRAGONBOARD_410C_SETUP.md)
  tells you how to recover it; ask M2 before reflashing.
- When stuck: check the LEDs, read the log, ask your tutor prompt — do not guess.
