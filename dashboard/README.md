# Tactical IoHT — Command Dashboard

Real-time Command Dashboard for the DragonBoard 410c Squad Hub soldier health system.
Browser client (React + Tailwind) connects to a local Mosquitto broker over
**MQTT over WebSockets**; a standalone Python mock publisher simulates nodes.

## Stack

| Layer | Tech |
|---|---|
| UI | React 18 + Tailwind CSS (Vite) |
| MQTT | `mqtt.js` over WebSocket (`ws://localhost:9001/mqtt`) |
| Charts | Chart.js + `react-chartjs-2` (rolling 10-min time series) |
| Audio | WebAudio API (no asset files) |
| Broker | Eclipse Mosquitto (TCP 1883 + WS 9001) |
| Mock | Python + `paho-mqtt` |

## Quick start (Windows / laptop)

### 1. Start Mosquitto

Place `mosquitto.conf` where Mosquitto can read it, then:

```powershell
mosquitto -c .\mosquitto.conf -v
```

- TCP `1883` → DragonBoard / mock publisher
- WS `9001` → browser dashboard

### 2. Start the dashboard

```powershell
cd dashboard
npm install
npm run dev
```

Open <http://localhost:5173>. (Click the **BROKER** button to change the WS URL.)

### 3. Run the mock publisher

```powershell
python -m pip install paho-mqtt
python .\mock_publisher.py --host localhost --port 1883
```

It simulates soldiers `0137` (stable), `0214` (warning), and `0301` (critical),
injects alerts, sets the hub LWT `ONLINE`/`OFFLINE`, and occasionally replays
buffered readings.

## Topics & payloads

| Topic | Direction | Notes |
|---|---|---|
| `tactical/soldier/+/telemetry` | node → UI | JSON vitals (see below) |
| `tactical/soldier/+/alerts` | node → UI | JSON alert, triggers banner + tone |
| `tactical/hub/status` | hub → UI | retained LWT: `ONLINE` / `OFFLINE` |

Telemetry JSON:

```json
{
  "soldier_id": "0137",
  "timestamp": 1734620000,
  "hr_bpm": 82,
  "spo2_pct": 98,
  "battery_pct": 76,
  "node_alert_flag": 0,
  "rssi": -87,
  "snr": 11.2,
  "severity": "NORMAL",
  "is_buffered": false
}
```

> Firmware publishes a 10-byte packed payload (`src/payload.h`). The hub is
> expected to decode it and re-publish the JSON above onto MQTT. `timestamp`
> may be epoch seconds, epoch ms, or an ISO-8601 string; all are accepted.

## Feature map

1. **MQTT** — subscribes to all three topics with auto-reconnect.
2. **Status cards** — HR, SpO2, fatigue/distress severity badge, battery,
   Wi-Fi RSSI/SNR (empty on current MQTT path), Last Seen. Threshold colors mirror `src/config.h`.
3. **Alerts** — banner + WebAudio tone on receipt; filterable history table.
4. **Trends** — rolling 10-min HR/SpO2 charts with dashed warning/critical lines.
5. **Hub & sync** — DragonBoard LWT indicator; replayed (`is_buffered`) rows
   tagged `REPLAY` on cards and counted in the header.

## Build for production

```powershell
npm run build
# serve the dist/ folder with any static server (mosquitto WS still required)
```
