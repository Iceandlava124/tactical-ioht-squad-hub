# Seat M4 — Data Science 2: Analytics & Dashboard (First Year)

> **Your job in one line:** make the saved readings useful — inspect the database,
> understand the live browser charts, and design better ways to spot a soldier
> getting worse.

You don't need to be a web developer yet. Focus on **what the data says** and
**how it reaches the screen**; M2 helps with the Linux/MQTT plumbing.

## 1. Plain English + mini-glossary

| Word | Meaning here |
|---|---|
| **Database / table / row** | A spreadsheet-like store. Our `hub.db` has a `readings` table; each row is one vitals message. |
| **SQL `SELECT`** | A question you ask a database: "show me all rows for soldier 1". |
| **Dashboard** | The web page showing soldier cards, charts, and alerts in a browser. |
| **React component** | A reusable piece of the web page (one card, one chart, one alert banner). |
| **WebSocket** | A always-open two-way link from browser to Mosquitto (port `9001`), because browsers cannot speak raw MQTT TCP (`1883`). |
| **Mock publisher** | A Python script that invents fake readings so you can test the dashboard without hardware. |
| **`is_buffered`** | A badge saying "this row was replayed after an outage", not live. |
| **Baseline** | What is normal *for this soldier* (e.g. resting HR 68), not a fixed number for everyone. |
| **Anomaly** | A reading far from the soldier's baseline — possible early warning. |
| **Model / TinyML** | A small math program trained on data; TFLite can run on the DragonBoard's 1 GB RAM. |

## 2. What already works on our bench

**Data stored on the DragonBoard** (`/var/lib/squad-hub/hub.db`):
- `readings` table: `soldier_id`, `seq_num`, `timestamp`, `hr_bpm`, `spo2_pct`,
  `battery_pct`, `alert_flag`/`severity`, `rssi`, `snr`, `synced`, `is_buffered`.
- Hub publishes JSON telemetry to `tactical/soldier/<id>/telemetry` and alerts to
  `tactical/soldier/<id>/alerts` (QoS 1), plus retained `tactical/hub/status`.

**Dashboard** (`dashboard/`):
- React + Vite app, started on laptop with `npm run dev` (`http://localhost:5173`).
- `dashboard/src/useMqtt.js` connects via `mqtt.js` to
  `ws://<board-ip>:9001/mqtt`, subscribes `tactical/#`, and turns messages into
  `soldiers`, `alerts`, status, and counters.
- Components in `dashboard/src/components/`: `SoldierCard.jsx`, `AlertBanner.jsx`,
  `AlertLog.jsx`, `TrendCharts.jsx`, `StatusBar.jsx`; plus audio alert in `audio.js`.
- `dashboard/mock_publisher.py` sends fake telemetry for hardware-free development.
- `deploy/hub_status_web.py` serves a simple status page on the board at `:8080`.

**Known limitation:** timestamps from the node are **uptime seconds**, not real
clock time, so dashboard alert times show 1970 until NTP is added. Bench data is
uncalibrated — fine for engineering demos, **not** clinical conclusions.

## 3. Learn step by step (from zero)

**Stage 1 — Reading tabular data (2 hrs)**
- Rows, columns, keys; CSV and SQLite; `SELECT`, `WHERE`, `ORDER BY`, `COUNT`.
- Open `hub/schema.py` and match column names to a JSON message.

**Stage 2 — JSON & MQTT for the browser (2 hrs)**
- What JSON looks like; how `tactical/#` messages reach the browser over WebSocket.
- Why `9001` exists when the broker already has `1883`.

**Stage 3 — Dashboard literacy (2–3 hrs)**
- Open `dashboard/src/App.jsx` and `useMqtt.js`; find where `soldiers` and `alerts` state are set.
- Run `mock_publisher.py` + `npm run dev` and change one soldier card.
- What `is_buffered` means and why replayed rows should be visually distinct.

**Stage 4 — Exploratory data analysis (3 hrs)**
- Summary stats (mean, min/max), time series plots, distributions of HR/SpO₂.
- Confusion matrix recall from [03-data-science-signals.md](03-data-science-signals.md):
  precision, recall, false-alarm rate, detection latency.

**Stage 5 — From fixed rules to personal baselines (3 hrs)**
- Why one threshold for all soldiers is crude; rolling per-soldier EWMA and z-score.
- Simple anomaly scoring in Python on exported `hub.db` rows (offline first).

**Stage 6 — Edge AI on the DragonBoard (optional extension)**
- DragonBoard 410c: 4× Cortex‑A53, 1 GB RAM → TinyML models ≤ ~50 MB.
- TFLite / scikit-learn / OpenCV on arm64; ideas: early-warning analytics,
  motion-artifact rejection if an IMU is added, acoustic event detection via USB mic.
- **Not implemented yet** — propose and prototype, do not claim it exists.

## 4. Try it on the bench

| # | Exercise | What you should see |
|---|---|---|
| A1 | Ask M2 for a `hub.db` export (or read via `sqlite3` on board) | Rows with HR/SpO₂/severity |
| A2 | Count rows and alerts in SQL (`SELECT count(*) FROM readings;`) | Same count as status page `:8080` |
| A3 | Run `python dashboard/mock_publisher.py` + `npm run dev` | Soldier cards update without hardware |
| A4 | Point dashboard config at `ws://192.168.1.50:9001/mqtt` | Live readings from ESP32 appear in browser |
| A5 | Stop/restart Mosquitto briefly | `is_buffered` replay rows appear; LWT `offline` → `online` |
| A6 | Export 50 readings, plot HR + SpO₂ over time in Python | Visual trend + severity markers |

## 5. Check yourself (answer out loud)

1. Why does the browser use port `9001` instead of `1883`?
2. What does `is_buffered=true` tell you about the system's recent history?
3. Why is a per-soldier baseline better than one global HR threshold?
4. Why can't we report accurate "time of alert" from this bench yet?

## 6. Prompts for your AI tutor (copy-paste)

> You are teaching me (a **first-year data science student**) my part of the
> Tactical IoHT Squad Hub. Explain everything from scratch with simple examples,
> define every technical word, and do not assume I know SQL, React, or ML. Use
> only `docs/roles/00-first-year-primer.md`,
> `docs/roles/04-data-science-analytics-dashboard.md`, `hub/schema.py`,
> `hub/mqtt_worker.py`, `dashboard/src/useMqtt.js`, `dashboard/src/App.jsx`,
> `dashboard/mock_publisher.py`, and `deploy/hub_status_web.py`. For each topic:
> why it exists → simple explanation → tiny example → exact file → one exercise
> → one checkpoint question. Wait for my answer. Never claim unimplemented ML
> features exist.

**Good follow-up prompts:**
- "Explain what a row in `hub.db` means using a spreadsheet analogy, then map each column to the JSON from `mqtt_worker.py`."
- "Why can't a browser talk to MQTT port 1883 directly, and what does WebSocket on 9001 do?"
- "Show me in `useMqtt.js` where an incoming message becomes a soldier card update."
- "Design a simple per-soldier baseline using EWMA on 20 exported readings, in plain Python."
- "Quiz me on `is_buffered`, timestamps, and dashboard data flow; grade honestly."

## 7. What to hand in

- One SQL query + result summary from `hub.db` (e.g. rows, alerts, min/max HR/SpO₂).
- Screenshot of the dashboard showing live (or mock) soldier cards.
- One short proposal: "How I would add early-warning baselines on the DragonBoard"
  (design only, clearly marked as not implemented).
