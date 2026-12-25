// ---------------------------------------------------------------------------
// Thresholds mirrored from firmware src/config.h so the dashboard agrees with
// what the node itself considers WARNING / CRITICAL.
// ---------------------------------------------------------------------------

export const THRESHOLDS = {
  hr: {
    warnHigh: 110, // HR_ELEVATED_LIMIT
    critHigh: 160, // HR_CRITICAL_HIGH
    critLow: 45, // HR_CRITICAL_LOW
    baselineMin: 55,
    baselineMax: 100,
  },
  spo2: {
    warnHigh: 94, // SPO2_WARN_HIGH (92..94 => WARNING)
    warnLow: 92, // SPO2_WARN_LOW
    critLow: 92, // < SPO2_CRITICAL_LOW => CRITICAL
  },
  battery: {
    warn: 30,
    crit: 15,
  },
  rssi: {
    warn: -100,
    crit: -115,
  },
};

// Broker connection. Override via the on-screen settings panel at runtime.
export const DEFAULT_BROKER = {
  url: 'ws://localhost:9001/mqtt',
  topicTelemetry: 'tactical/soldier/+/telemetry',
  topicAlerts: 'tactical/soldier/+/alerts',
  topicHub: 'tactical/hub/status',
  windowMinutes: 10,
};

export const SEVERITY = {
  NORMAL: 'NORMAL',
  WARNING: 'WARNING',
  CRITICAL: 'CRITICAL',
};

// Derived severity from vitals — used as a fallback if a payload omits it.
export function deriveSeverity(t) {
  const hr = Number(t.hr_bpm);
  const spo2 = Number(t.spo2_pct);
  const h = THRESHOLDS.hr;
  const s = THRESHOLDS.spo2;

  if (hr >= h.critHigh || hr <= h.critLow || spo2 < s.critLow) return SEVERITY.CRITICAL;
  if (hr > h.warnHigh || spo2 <= s.warnHigh) return SEVERITY.WARNING;
  return SEVERITY.NORMAL;
}

export function severityRank(sev) {
  if (sev === SEVERITY.CRITICAL) return 2;
  if (sev === SEVERITY.WARNING) return 1;
  return 0;
}
