# Seat M3 — Data Science 1: Signals & Alert Logic (First Year)

> **Your job in one line:** turn noisy finger-sensor numbers into trustworthy
> heart-rate and SpO₂ values, and decide when an alert should fire.

You don't need advanced maths yet. We start with averages and move up slowly.

## 1. Plain English + mini-glossary

| Word | Meaning here |
|---|---|
| **Signal** | A list of numbers changing over time (e.g. heart rate once every 10 s). |
| **Noise / artifact** | Wrong bumps caused by movement, loose finger, or bad light — not a real heartbeat. |
| **Median** | Middle value of 3 numbers; ignores one crazy outlier (e.g. median of 70, 72, 180 = 72). |
| **EMA (exponential moving average)** | A "smoothing" where new values slowly pull the average; avoids jumpy numbers. |
| **Threshold** | A cut-off line: above/below it we raise WARNING or CRITICAL. |
| **False alarm (false positive)** | System says "danger" when the soldier is fine. |
| **Missed alert (false negative)** | System stays quiet when there is real danger. |
| **Sustained** | A condition must last for some seconds before we escalate (avoids brief spikes). |
| **Calibration** | Checking our numbers against a trusted reference (e.g. a commercial pulse oximeter). |

## 2. What already works on our bench

**On the ESP32 (`wifi_s2_node.ino`, `SIMULATE_VITALS 0`):**
- MAX30102 gives Red/IR light readings; skin-contact gate (`ir >= IR_CONTACT_THRESHOLD`)
  ignores samples when no finger is present.
- Maxim library estimates HR and SpO₂ over a **100-sample window with 25-sample hop**.
- Only valid results (`hr > 0 && hr <= 255`, `spo2` in 50–100) enter smoothing.
- Smoothing = **median of last 3** → **EMA**. This removes single-sample spikes.
- Node-side alert state machine:
  - **CRITICAL**: HR below/above critical limits, SpO₂ below critical limit, or
    distress/alert flag 2.
  - **WARNING**: sustained elevated HR (12 s) or SpO₂ in the warning band, or flag 1.
  - **NORMAL**: otherwise.
  - Escalation triggers an immediate **priority** transmission that waits for app ACK.

**On the Hub (`hub/rules.py`, `hub/config.py`):**
- Dependency-free rule engine (a handful of integer comparisons, microseconds on
  1 GB RAM): CRITICAL wins first, then WARNING, then NORMAL.
- `hub/validation.py` rejects impossible values (HTTP 422 → dead-letter).
- Bench-only limitation: thresholds are fixed constants, not per-soldier baselines;
  node timestamps are **uptime seconds**, not wall-clock time.

**Verified on bench:** real MAX30102 produced `hr=82, spo2=83` end-to-end; simulated
vitals cycle through 74/98, 118/93, 168/90 to exercise NORMAL/WARNING/CRITICAL.

## 3. Learn step by step (from zero)

**Stage 1 — Describing data (2 hrs)**
- Mean, median, min/max, range; why one bad value ruins the mean but not the median.
- Plotting a simple line chart (paper or Python `matplotlib` on laptop).

**Stage 2 — Smoothing (2 hrs)**
- Moving average vs EMA; write median-of-3 and EMA in 5 lines of Python.
- Trade-off: too much smoothing delays real alerts; too little lets noise through.

**Stage 3 — PPG & sensor quality (2–3 hrs)**
- How red/IR light relates to pulse and oxygen; what a "good" vs "noisy" waveform looks like.
- Contact detection, motion artifacts, why no-finger samples become zeros.

**Stage 4 — Rule-based classification (2 hrs)**
- IF/ELSE severity policy; order of checks (CRITICAL before WARNING).
- Sustained conditions vs instant spikes; escalation state.

**Stage 5 — Evaluating an alert system (3 hrs)**
- Confusion matrix: true/false positive, true/false negative.
- Precision, recall, alert latency, false alarms per hour.
- Why we cannot claim clinical accuracy from uncalibrated bench data.

**Stage 6 — Better models later (optional, after Year 1)**
- Per-soldier rolling baseline (EWMA/z-score), sensor fusion with motion (IMU),
  TinyML/TFLite on DragonBoard 410c (1 GB RAM → models ≤ ~50 MB).

## 4. Try it on the bench

| # | Exercise | What you should see |
|---|---|---|
| D1 | By hand: median of `[74, 180, 76]` and EMA with α=0.3 from 74 | 76; ~74.6 then ~76.2 |
| D2 | Read `sensorPoll()` and `classifyAlert()` in `wifi_s2_node.ino` | Identify median3, EMA, contact gate, CRITICAL/WARNING rules |
| D3 | Read `hub/rules.py` and `hub/config.py` | List the exact numeric thresholds |
| D4 | Run `SIMULATE_VITALS 1`, watch Hub `journalctl -u squad-hub.service -f` | Cycle 74/98 → 118/93 → 168/90 with NORMAL/WARNING/CRITICAL |
| D5 | Use `mosquitto_pub` or `dashboard/mock_publisher.py` to send an out-of-range HR | Hub returns 422 → data dead-lettered, not stored |
| D6 | Export 20 rows from `/var/lib/squad-hub/hub.db` (ask M2) and plot HR over time | See smoothing and alert severity transitions |

## 5. Check yourself (answer out loud)

1. Why median-of-3 before EMA instead of EMA alone?
2. What is the difference between a false alarm and a missed alert — which is worse here and why?
3. Why does the node require elevated HR to be **sustained for 12 s** before WARNING?
4. Why can we not claim medical accuracy from this bench?

## 6. Prompts for your AI tutor (copy-paste)

> You are teaching me (a **first-year data science student**) my part of the
> Tactical IoHT Squad Hub. Start from school-level maths, define every technical
> word, use small numeric examples before code, and never assume I know signal
> processing or ML. Use only `docs/roles/00-first-year-primer.md`,
> `docs/roles/03-data-science-signals.md`, `wifi_link/esp32_s2_node/wifi_s2_node.ino`
> (`sensorPoll`, `classifyAlert`), `hub/rules.py`, `hub/config.py`,
> `hub/validation.py`, and `docs/TEST_PLAN.md`. For each topic: why it exists →
> simple explanation → tiny numeric example → exact file → one exercise → one
> checkpoint question. Wait for my answer. Never invent thresholds or accuracy
> claims.

**Good follow-up prompts:**
- "Explain median-of-3 and EMA with three tiny numbers, then show where they appear in `sensorPoll()`."
- "What is PPG, and how do red and infrared light tell us heart rate and SpO₂?"
- "Walk through `hub/rules.py` and explain why CRITICAL is checked before WARNING."
- "Explain precision and recall using soldier alerts, and why 100% recall is not automatically the right goal."
- "Quiz me with 5 checkpoint questions on signal noise and thresholds; grade honestly."

## 7. What to hand in

- Hand calculation: median-of-3 + EMA on 5 sample values.
- A table of the exact WARNING/CRITICAL thresholds from code.
- A simple chart of 20 readings (simulated or real) with alert severity marked.
