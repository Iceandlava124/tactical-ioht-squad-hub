import React from 'react';
import { Server, Activity, Database, History, Wifi } from 'lucide-react';

function Indicator({ label, value, tone, icon: Icon }) {
  return (
    <div className="flex items-center gap-2 px-3 border-r border-edge/70 last:border-r-0">
      <Icon size={13} className="text-slate-500" />
      <span className="text-[9px] uppercase tracking-widest text-slate-500">{label}</span>
      <span className={`text-[11px] font-bold tracking-wider ${tone}`}>{value}</span>
    </div>
  );
}

export default function StatusBar({ status, hub, counters, brokerUrl }) {
  const mqttTone =
    status === 'online'
      ? 'text-emerald-400'
      : status === 'error'
        ? 'text-rose-400'
        : 'text-amber-300';
  const hubTone = hub === 'ONLINE' ? 'text-emerald-400' : hub === 'OFFLINE' ? 'text-rose-400' : 'text-slate-400';

  return (
    <div className="flex flex-wrap items-center h-10 bg-panel2 border-b border-edge">
      <div className="flex items-center gap-2 px-3 border-r border-edge/70">
        <Wifi size={13} className="text-accent" />
        <span className="text-[11px] font-bold tracking-[0.18em] text-slate-200">
          TACTICAL <span className="text-accent">//</span> COMMAND
        </span>
      </div>
      <Indicator label="MQTT" value={status.toUpperCase()} tone={mqttTone} icon={Activity} />
      <Indicator label="DRAGONBOARD HUB" value={hub} tone={hubTone} icon={Server} />
      <Indicator label="PKTS" value={counters.telemetry} tone="text-slate-300" icon={Database} />
      <Indicator label="ALERTS" value={counters.alerts} tone="text-amber-300" icon={Activity} />
      <Indicator label="REPLAYED" value={counters.buffered} tone="text-fuchsia-300" icon={History} />
      <div className="ml-auto px-3 text-[9px] text-slate-600 truncate max-w-xs">{brokerUrl}</div>
    </div>
  );
}
