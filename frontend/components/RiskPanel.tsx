import type { RiskReading } from '@/lib/api';
import { StatsPanel } from './StatsPanel';

const labels = {
  density: 'Density', occupancy: 'Zone occupancy', growth: 'Growth rate',
  speed: 'Speed anomalies', direction: 'Opposing movement', congestion: 'Congestion',
} as const;

export function RiskPanel({ risk, final }: { risk?: RiskReading; final?: boolean }) {
  if (!risk) return null;
  const keys = Object.keys(labels) as (keyof typeof labels)[];
  const missing = keys.filter(key => risk.contributions[key] === null);
  return (
    <section className="panel mt-3">
      <div className="panel-header flex-wrap">
        <div>
          <h2>Risk score{final && ' · Final frame'}</h2>
          <p>{risk.basis === 'pixel estimate' ? 'Pixel-based estimate' : 'Calibrated inputs'} · Provisional thresholds</p>
        </div>
        <strong role="status" className={risk.score === null ? "tag" : "risk-badge risk-" + risk.classification.toLowerCase()}>
          {risk.score === null ? 'Unavailable' : risk.score.toFixed(2) + ' / 100 · ' + risk.classification}
        </strong>
      </div>
      {missing.length > 0 && <p className="notice mb-3">Missing measurements · {missing.map(k => labels[k]).join(', ')}.
        {missing.includes('occupancy') && ' Configure a zone with capacity before analysis.'}</p>}
      <StatsPanel stats={keys.map(key => [labels[key], risk.contributions[key] === null ? '—' : risk.contributions[key].toFixed(2) + ' pts'] as const)} />
      <p className="mt-3 text-xs text-slate-600">
        {risk.score === null ? 'Available contributions are shown without smoothing.' : 'Contributions are smoothed in video time.'}
        {' '}Occupancy uses the highest zone percentage. Low below 30 · Medium from 30 · High from 70.
      </p>
    </section>
  );
}
