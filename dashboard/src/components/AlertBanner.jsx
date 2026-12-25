import React, { useEffect } from 'react';
import { AlertTriangle, X } from 'lucide-react';
import { playAlertTone } from '../audio';

export default function AlertBanner({ alert, onDismiss }) {
  useEffect(() => {
    if (alert) playAlertTone(alert.severity);
  }, [alert?.nonce]);

  if (!alert) return null;

  const critical = alert.severity === 'CRITICAL';
  const color = critical
    ? 'border-rose-500 bg-rose-950/90 text-rose-200'
    : 'border-amber-400 bg-amber-950/90 text-amber-200';

  return (
    <div
      role="alert"
      className={`fixed inset-x-0 top-0 z-50 flex items-center gap-3 px-5 py-3 border-b-2 ${color} animate-slide-down shadow-2xl`}
    >
      <AlertTriangle
        size={24}
        className={critical ? 'animate-alert-pulse' : ''}
      />
      <div className="flex-1 min-w-0">
        <div className="text-xs font-bold tracking-[0.25em]">
          {critical ? 'CRITICAL ALERT' : 'WARNING ALERT'} — SOLDIER {alert.soldierId}
        </div>
        <div className="text-sm mt-0.5 truncate">
          {alert.message}
          {Number.isFinite(alert.hr) && ` · HR ${alert.hr} BPM`}
          {Number.isFinite(alert.spo2) && ` · SpO2 ${alert.spo2}%`}
        </div>
      </div>
      <div className="text-xs opacity-70">{new Date(alert.timestamp).toLocaleTimeString()}</div>
      <button
        onClick={onDismiss}
        className="p-1 hover:bg-white/10 rounded-sm"
        aria-label="Dismiss alert"
      >
        <X size={18} />
      </button>
    </div>
  );
}
