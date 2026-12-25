import React from 'react';
import { Heart, Droplets, Battery, Radio, Clock, History } from 'lucide-react';
import { THRESHOLDS, SEVERITY } from '../config';

function sevColor(sev) {
  if (sev === SEVERITY.CRITICAL) return 'text-rose-400';
  if (sev === SEVERITY.WARNING) return 'text-amber-300';
  return 'text-emerald-400';
}

function sevBadge(sev) {
  const base = 'px-2 py-0.5 text-[10px] font-bold tracking-widest border rounded-sm';
  if (sev === SEVERITY.CRITICAL)
    return `${base} border-rose-500 bg-rose-500/15 text-rose-300 animate-alert-pulse`;
  if (sev === SEVERITY.WARNING)
    return `${base} border-amber-400 bg-amber-400/10 text-amber-300`;
  return `${base} border-emerald-500/50 bg-emerald-500/10 text-emerald-300`;
}

function Metric({ icon: Icon, label, value, unit, tone = 'text-slate-100', sub }) {
  return (
    <div className="flex flex-col gap-1 p-2 bg-panel2/60 border border-edge/70 rounded-sm">
      <div className="flex items-center gap-1.5 text-[9px] uppercase tracking-widest text-slate-500">
        <Icon size={11} /> {label}
      </div>
      <div className={`text-xl font-bold leading-none ${tone}`}>
        {value}
        <span className="ml-1 text-[10px] font-normal text-slate-500">{unit}</span>
      </div>
      {sub && <div className="text-[9px] text-slate-600">{sub}</div>}
    </div>
  );
}

function timeAgo(ts) {
  const s = Math.max(0, Math.round((Date.now() - ts) / 1000));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s ago`;
  return `${Math.floor(s / 3600)}h ago`;
}

export default function SoldierCard({ soldier }) {
  const hrTone =
    soldier.hr >= THRESHOLDS.hr.critHigh || soldier.hr <= THRESHOLDS.hr.critLow
      ? 'text-rose-400'
      : soldier.hr > THRESHOLDS.hr.warnHigh
        ? 'text-amber-300'
        : 'text-emerald-400';

  const spo2Tone =
    soldier.spo2 < THRESHOLDS.spo2.critLow
      ? 'text-rose-400'
      : soldier.spo2 <= THRESHOLDS.spo2.warnHigh
        ? 'text-amber-300'
        : 'text-emerald-400';

  const battTone =
    soldier.battery <= THRESHOLDS.battery.crit
      ? 'text-rose-400'
      : soldier.battery <= THRESHOLDS.battery.warn
        ? 'text-amber-300'
        : 'text-emerald-400';

  return (
    <div className="panel relative overflow-hidden">
      {soldier.isBuffered && (
        <div className="absolute top-0 right-0 px-2 py-0.5 bg-fuchsia-500/20 text-fuchsia-300 text-[9px] font-bold tracking-widest border-l border-b border-fuchsia-500/40 flex items-center gap-1">
          <History size={10} /> REPLAY
        </div>
      )}
      <div className="panel-head">
        <span className="text-accent">SOLDIER // {soldier.id}</span>
        <span className={sevBadge(soldier.severity)}>{soldier.severity}</span>
      </div>

      <div className="p-3 grid grid-cols-2 gap-2">
        <Metric
          icon={Heart}
          label="Heart Rate"
          value={Number.isFinite(soldier.hr) ? soldier.hr : '--'}
          unit="BPM"
          tone={hrTone}
          sub={`warn >${THRESHOLDS.hr.warnHigh} / crit >${THRESHOLDS.hr.critHigh}`}
        />
        <Metric
          icon={Droplets}
          label="SpO2"
          value={Number.isFinite(soldier.spo2) ? soldier.spo2 : '--'}
          unit="%"
          tone={spo2Tone}
          sub={`warn ≤${THRESHOLDS.spo2.warnHigh} / crit <${THRESHOLDS.spo2.critLow}`}
        />
        <Metric
          icon={Battery}
          label="Battery"
          value={Number.isFinite(soldier.battery) ? soldier.battery : '--'}
          unit="%"
          tone={battTone}
        />
        <Metric
          icon={Radio}
          label="Wi-Fi Link"
          value={Number.isFinite(soldier.rssi) ? soldier.rssi : '--'}
          unit="dBm"
          tone={sevColor(soldier.severity)}
          sub={`SNR ${Number.isFinite(soldier.snr) ? soldier.snr : '--'} dB`}
        />
      </div>

      <div className="flex items-center gap-2 px-3 pb-2.5 text-[10px] text-slate-500">
        <Clock size={11} />
        <span>LAST SEEN</span>
        <span className="text-slate-300">{timeAgo(soldier.ts)}</span>
        <span className="ml-auto">{new Date(soldier.ts).toLocaleTimeString()}</span>
      </div>
    </div>
  );
}
