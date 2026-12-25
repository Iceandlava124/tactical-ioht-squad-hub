import React, { useMemo } from 'react';
import {
  Chart as ChartJS,
  LineElement,
  PointElement,
  LinearScale,
  TimeScale,
  Tooltip,
  Legend,
  Filler,
} from 'chart.js';
import 'chartjs-adapter-date-fns';
import { Line } from 'react-chartjs-2';
import { THRESHOLDS } from '../config';

ChartJS.register(LineElement, PointElement, LinearScale, TimeScale, Tooltip, Legend, Filler);

function thresholdPlugin(lines) {
  return {
    id: 'thresholdLines',
    afterDraw(chart) {
      const { ctx, chartArea, scales } = chart;
      if (!chartArea) return;
      ctx.save();
      lines.forEach((ln) => {
        const y = scales.y.getPixelForValue(ln.value);
        if (y < chartArea.top || y > chartArea.bottom) return;
        ctx.beginPath();
        ctx.setLineDash([6, 4]);
        ctx.lineWidth = 1;
        ctx.strokeStyle = ln.color;
        ctx.moveTo(chartArea.left, y);
        ctx.lineTo(chartArea.right, y);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = ln.color;
        ctx.font = '9px monospace';
        ctx.textAlign = 'right';
        ctx.fillText(ln.label, chartArea.right - 4, y - 3);
      });
      ctx.restore();
    },
  };
}

const hrLines = [
  { value: THRESHOLDS.hr.warnHigh, label: 'WARN 110', color: 'rgba(251,191,36,0.7)' },
  { value: THRESHOLDS.hr.critHigh, label: 'CRIT 160', color: 'rgba(244,63,94,0.8)' },
  { value: THRESHOLDS.hr.critLow, label: 'CRIT 45', color: 'rgba(244,63,94,0.8)' },
];
const spo2Lines = [
  { value: THRESHOLDS.spo2.warnHigh, label: 'WARN 94', color: 'rgba(251,191,36,0.7)' },
  { value: THRESHOLDS.spo2.critLow, label: 'CRIT 92', color: 'rgba(244,63,94,0.8)' },
];

function buildData(history, key, color) {
  return {
    datasets: [
      {
        label: key === 'hr' ? 'HR (BPM)' : 'SpO2 (%)',
        data: history.map((p) => ({ x: p.ts, y: p[key] })),
        borderColor: color,
        backgroundColor: color.replace('rgb', 'rgba').replace(')', ', 0.08)'),
        borderWidth: 1.5,
        pointRadius: 0,
        pointHoverRadius: 3,
        tension: 0.25,
        fill: true,
      },
    ],
  };
}

function baseOptions(title, min, max) {
  return {
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    interaction: { mode: 'index', intersect: false },
    plugins: {
      legend: { display: false },
      title: {
        display: true,
        text: title,
        color: '#94a3b8',
        align: 'start',
        font: { size: 10, family: 'monospace', weight: 'normal' },
        padding: { bottom: 6 },
      },
      tooltip: {
        backgroundColor: '#0d1418',
        borderColor: '#1d2b33',
        borderWidth: 1,
        titleFont: { size: 10, family: 'monospace' },
        bodyFont: { size: 10, family: 'monospace' },
      },
    },
    scales: {
      x: {
        type: 'time',
        time: { unit: 'minute', displayFormats: { minute: 'HH:mm' } },
        grid: { color: 'rgba(29,43,51,0.5)' },
        ticks: { color: '#475569', font: { size: 9, family: 'monospace' }, maxTicksLimit: 6 },
      },
      y: {
        min,
        max,
        grid: { color: 'rgba(29,43,51,0.5)' },
        ticks: { color: '#475569', font: { size: 9, family: 'monospace' } },
      },
    },
  };
}

export default function TrendCharts({ soldiers }) {
  const soldier = useMemo(() => {
    const list = Object.values(soldiers);
    return list.length ? list[0] : null;
  }, [soldiers]);

  const hrData = useMemo(
    () => buildData(soldier?.history || [], 'hr', 'rgb(0,229,255)'),
    [soldier?.history],
  );
  const spo2Data = useMemo(
    () => buildData(soldier?.history || [], 'spo2', 'rgb(126,232,26)'),
    [soldier?.history],
  );

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
      <div className="panel">
        <div className="panel-head">
          <span className="text-accent">HR TREND // 10 MIN</span>
          <span className="text-slate-600">{soldier?.id || 'NO DATA'}</span>
        </div>
        <div className="h-52 p-2">
          <Line
            data={hrData}
            options={baseOptions('Heart Rate (BPM)', 30, 180)}
            plugins={[thresholdPlugin(hrLines)]}
          />
        </div>
      </div>
      <div className="panel">
        <div className="panel-head">
          <span className="text-accent">SpO2 TREND // 10 MIN</span>
          <span className="text-slate-600">{soldier?.id || 'NO DATA'}</span>
        </div>
        <div className="h-52 p-2">
          <Line
            data={spo2Data}
            options={baseOptions('SpO2 (%)', 80, 100)}
            plugins={[thresholdPlugin(spo2Lines)]}
          />
        </div>
      </div>
    </div>
  );
}
