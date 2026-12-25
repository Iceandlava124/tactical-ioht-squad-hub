import React, { useEffect, useState } from 'react';
import { useMqtt } from './useMqtt';
import { DEFAULT_BROKER } from './config';
import { armAudio } from './audio';
import StatusBar from './components/StatusBar';
import AlertBanner from './components/AlertBanner';
import SoldierCard from './components/SoldierCard';
import AlertLog from './components/AlertLog';
import TrendCharts from './components/TrendCharts';

function clock() {
  return new Date().toLocaleTimeString('en-GB', { hour12: false });
}

export default function App() {
  const [broker, setBroker] = useState(DEFAULT_BROKER);
  const [showSettings, setShowSettings] = useState(false);
  const [draft, setDraft] = useState(DEFAULT_BROKER.url);
  const [now, setNow] = useState(clock());
  const [dismissedNonce, setDismissedNonce] = useState(null);

  const { status, hub, soldiers, alerts, liveAlert, counters } = useMqtt(broker);

  useEffect(() => {
    const id = setInterval(() => setNow(clock()), 1000);
    // Arm WebAudio on the first user gesture so alert tones are allowed.
    const arm = () => armAudio();
    window.addEventListener('pointerdown', arm, { once: true });
    window.addEventListener('keydown', arm, { once: true });
    return () => {
      clearInterval(id);
      window.removeEventListener('pointerdown', arm);
      window.removeEventListener('keydown', arm);
    };
  }, []);

  const soldierList = Object.values(soldiers).sort((a, b) => String(a.id).localeCompare(String(b.id)));
  const activeBanner = liveAlert && liveAlert.nonce !== dismissedNonce ? liveAlert : null;

  return (
    <div className="h-full flex flex-col bg-[#070c0f] grid-bg">
      <AlertBanner alert={activeBanner} onDismiss={() => setDismissedNonce(liveAlert.nonce)} />

      <StatusBar status={status} hub={hub} counters={counters} brokerUrl={broker.url} />

      <header className="flex items-center justify-between px-4 py-2 border-b border-edge/60">
        <div className="flex items-baseline gap-3">
          <h1 className="text-sm font-bold tracking-[0.2em] text-slate-100">
            SOLDIER HEALTH MONITORING
          </h1>
          <span className="text-[10px] text-slate-600">
            Tactical IoHT · Real-time Command Dashboard
          </span>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-xs text-accent tabular-nums">{now}</span>
          <button
            onClick={() => setShowSettings((s) => !s)}
            className="text-[10px] tracking-widest px-2 py-1 border border-edge rounded-sm text-slate-400 hover:text-accent hover:border-accent/50"
          >
            BROKER
          </button>
        </div>
      </header>

      {showSettings && (
        <div className="flex items-center gap-2 px-4 py-2 bg-panel2 border-b border-edge">
          <label className="text-[10px] uppercase tracking-widest text-slate-500">
            WebSocket URL
          </label>
          <input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            className="flex-1 max-w-md bg-panel border border-edge rounded-sm px-2 py-1 text-xs text-slate-200 focus:outline-none focus:border-accent/60"
          />
          <button
            onClick={() => setBroker({ ...broker, url: draft })}
            className="text-[10px] tracking-widest px-3 py-1 border border-accent/60 text-accent rounded-sm hover:bg-accent/10"
          >
            RECONNECT
          </button>
        </div>
      )}

      <main className="flex-1 overflow-auto p-4 space-y-3">
        {/* Live soldier cards */}
        <section>
          <div className="flex items-center gap-2 mb-2">
            <span className="text-[10px] uppercase tracking-[0.22em] text-slate-500">
              Live Soldier Status
            </span>
            <span className="text-[10px] text-slate-600">({soldierList.length} nodes)</span>
            <div className="flex-1 h-px bg-edge/60" />
          </div>
          {soldierList.length === 0 ? (
            <div className="panel p-10 text-center text-slate-600 text-xs">
              Awaiting telemetry on <span className="text-accent">{broker.topicTelemetry}</span> …
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
              {soldierList.map((s) => (
                <SoldierCard key={s.id} soldier={s} />
              ))}
            </div>
          )}
        </section>

        <TrendCharts soldiers={soldiers} />

        <section className="grid grid-cols-1 gap-3 flex-1">
          <AlertLog alerts={alerts} />
        </section>
      </main>
    </div>
  );
}
