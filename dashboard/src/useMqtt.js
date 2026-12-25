import { useEffect, useRef, useState } from 'react';
import mqtt from 'mqtt';
import { DEFAULT_BROKER, deriveSeverity } from './config';

/**
 * Owns the MQTT-over-WebSocket client and exposes a normalized event stream.
 *
 * State:
 *   status      - 'connecting' | 'online' | 'offline' | 'error'
 *   hub         - 'ONLINE' | 'OFFLINE' | 'UNKNOWN' (from LWT on hub/status)
 *   soldiers    - { [id]: latest telemetry + history[] }
 *   alerts      - timestamped alert log (newest first)
 *   liveAlert   - most recent alert (drives the <1s banner)
 */
export function useMqtt(broker = DEFAULT_BROKER) {
  const [status, setStatus] = useState('connecting');
  const [hub, setHub] = useState('UNKNOWN');
  const [soldiers, setSoldiers] = useState({});
  const [alerts, setAlerts] = useState([]);
  const [liveAlert, setLiveAlert] = useState(null);
  const clientRef = useRef(null);
  const countersRef = useRef({ telemetry: 0, alerts: 0, buffered: 0 });
  const [counters, setCounters] = useState(countersRef.current);

  useEffect(() => {
    const client = mqtt.connect(broker.url, {
      reconnectPeriod: 2000,
      connectTimeout: 5000,
      clean: true,
      keepalive: 30,
    });
    clientRef.current = client;

    client.on('connect', () => {
      setStatus('online');
      client.subscribe(
        [broker.topicTelemetry, broker.topicAlerts, broker.topicHub],
        { qos: 0 },
        (err) => {
          if (err) setStatus('error');
        },
      );
    });

    client.on('reconnect', () => setStatus('connecting'));
    client.on('close', () => {
      setStatus('offline');
      setHub('OFFLINE');
    });
    client.on('error', () => setStatus('error'));
    client.on('offline', () => setStatus('offline'));

    client.on('message', (topic, payload) => {
      const text = payload.toString();

      // ---- Hub status (LWT) -------------------------------------------------
      if (topic === broker.topicHub) {
        const v = text.trim().toUpperCase();
        setHub(v === 'ONLINE' ? 'ONLINE' : 'OFFLINE');
        return;
      }

      // ---- Alerts -----------------------------------------------------------
      if (topic.includes('/alerts')) {
        let data;
        try {
          data = JSON.parse(text);
        } catch {
          data = { message: text };
        }
        const entry = normalizeAlert(data, topic);
        countersRef.current.alerts += 1;
        setCounters({ ...countersRef.current });
        setAlerts((prev) => [entry, ...prev].slice(0, 500));
        setLiveAlert({ ...entry, nonce: Date.now() + Math.random() });
        return;
      }

      // ---- Telemetry --------------------------------------------------------
      if (topic.includes('/telemetry')) {
        let t;
        try {
          t = JSON.parse(text);
        } catch {
          return;
        }
        const id = String(t.soldier_id ?? 'UNKNOWN');
        const point = {
          soldierId: id,
          ts: parseTimestamp(t.timestamp),
          hr: Number(t.hr_bpm),
          spo2: Number(t.spo2_pct),
          battery: Number(t.battery_pct),
          rssi: Number(t.rssi),
          snr: Number(t.snr),
          severity: t.severity || deriveSeverity(t),
          nodeAlertFlag: Number(t.node_alert_flag ?? 0),
          isBuffered: t.is_buffered === true || t.is_buffered === 'true',
          raw: t,
        };

        countersRef.current.telemetry += 1;
        if (point.isBuffered) countersRef.current.buffered += 1;
        setCounters({ ...countersRef.current });

        setSoldiers((prev) => {
          const cur = prev[id] || { id, history: [] };
          const history = [...cur.history, point].filter(
            (p) => Date.now() - p.ts <= 10 * 60 * 1000,
          );
          // Keep bounded even if timestamps are skewed.
          if (history.length > 1200) history.splice(0, history.length - 1200);
          return { ...prev, [id]: { ...point, history } };
        });
      }
    });

    return () => client.end(true);
  }, [broker.url, broker.topicTelemetry, broker.topicAlerts, broker.topicHub]);

  const publish = (topic, payload) => {
    clientRef.current?.publish(topic, payload);
  };

  return { status, hub, soldiers, alerts, liveAlert, counters, publish };
}

function parseTimestamp(ts) {
  if (ts == null) return Date.now();
  // Firmware uses uptime seconds (uint32). Broker gateways usually convert to
  // ISO/epoch ms, but accept either form here.
  if (typeof ts === 'number') {
    return ts < 1e12 ? ts * 1000 : ts;
  }
  const parsed = Date.parse(ts);
  return Number.isNaN(parsed) ? Date.now() : parsed;
}

function normalizeAlert(data, topic) {
  const idMatch = topic.match(/soldier\/([^/]+)\//);
  return {
    soldierId: String(data.soldier_id ?? idMatch?.[1] ?? 'UNKNOWN'),
    severity: (data.severity || 'WARNING').toUpperCase(),
    message: data.message || data.alert || data.reason || 'Physiological alert',
    hr: data.hr_bpm,
    spo2: data.spo2_pct,
    timestamp: data.timestamp ? parseTimestamp(data.timestamp) : Date.now(),
    isBuffered: data.is_buffered === true || data.is_buffered === 'true',
  };
}
