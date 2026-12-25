import React, { useState } from 'react';
import { SEVERITY } from '../config';

const FILTERS = ['ALL', SEVERITY.CRITICAL, SEVERITY.WARNING, SEVERITY.NORMAL];

function badge(sev) {
  if (sev === SEVERITY.CRITICAL) return 'bg-rose-500/15 text-rose-300 border-rose-500/50';
  if (sev === SEVERITY.WARNING) return 'bg-amber-400/10 text-amber-300 border-amber-400/40';
  return 'bg-emerald-500/10 text-emerald-300 border-emerald-500/40';
}

export default function AlertLog({ alerts }) {
  const [filter, setFilter] = useState('ALL');
  const [query, setQuery] = useState('');

  const rows = alerts.filter((a) => {
    const sevOk = filter === 'ALL' || a.severity === filter;
    const q = query.toLowerCase();
    const textOk = !q || `${a.soldierId} ${a.message} ${a.severity}`.toLowerCase().includes(q);
    return sevOk && textOk;
  });

  return (
    <div className="panel flex flex-col min-h-0">
      <div className="panel-head">
        <span className="text-accent">ALERT HISTORY // {alerts.length}</span>
        <div className="flex gap-1">
          {FILTERS.map((f) => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              className={`px-2 py-0.5 text-[9px] tracking-wider border rounded-sm ${
                filter === f
                  ? 'border-accent text-accent bg-accent/10'
                  : 'border-edge text-slate-500 hover:text-slate-300'
              }`}
            >
              {f}
            </button>
          ))}
        </div>
      </div>

      <div className="px-3 py-2 border-b border-edge/60">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Filter by soldier / message…"
          className="w-full bg-panel2 border border-edge rounded-sm px-2 py-1 text-xs text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-accent/60"
        />
      </div>

      <div className="flex-1 overflow-auto min-h-0">
        <table className="w-full text-left text-[11px]">
          <thead className="sticky top-0 bg-panel2 text-[9px] uppercase tracking-widest text-slate-500">
            <tr>
              <th className="px-3 py-2 font-normal">Time</th>
              <th className="px-2 py-2 font-normal">Soldier</th>
              <th className="px-2 py-2 font-normal">Severity</th>
              <th className="px-2 py-2 font-normal">Message</th>
              <th className="px-3 py-2 font-normal">Vitals</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr>
                <td colSpan={5} className="px-3 py-8 text-center text-slate-600">
                  No alerts recorded.
                </td>
              </tr>
            )}
            {rows.map((a, i) => (
              <tr
                key={`${a.timestamp}-${i}`}
                className="border-t border-edge/40 hover:bg-white/[0.02]"
              >
                <td className="px-3 py-1.5 whitespace-nowrap text-slate-400">
                  {new Date(a.timestamp).toLocaleTimeString()}
                </td>
                <td className="px-2 py-1.5 text-slate-200">S-{a.soldierId}</td>
                <td className="px-2 py-1.5">
                  <span
                    className={`px-1.5 py-0.5 text-[9px] font-bold tracking-wide border rounded-sm ${badge(a.severity)}`}
                  >
                    {a.severity}
                  </span>
                </td>
                <td className="px-2 py-1.5 text-slate-300">{a.message}</td>
                <td className="px-3 py-1.5 whitespace-nowrap text-slate-500">
                  {Number.isFinite(a.hr) ? `${a.hr}bpm` : ''}{' '}
                  {Number.isFinite(a.spo2) ? `${a.spo2}%` : ''}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
