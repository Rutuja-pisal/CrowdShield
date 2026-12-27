import type { CrowdMetrics } from '@/lib/api';
import { StatsPanel } from './StatsPanel';

function indicator(value: boolean | null) {
  return value === null ? '—' : value ? 'Detected' : 'None';
}

export function AnalyticsPanel({ metrics: m, final }: { metrics?: CrowdMetrics; final?: boolean }) {
  if (!m) return null;
  const groups = [
    ['Slow', m.slow_ids], ['Fast', m.fast_ids], ['Opposing', m.opposing_ids],
  ] as const;
  return (
    <section className="panel mt-3">
      <div className="panel-header">
        <div>
          <h2>Crowd analytics{final && ' · Final frame'}</h2>
          <p>{m.ground_area_m2 === null
            ? 'Uncalibrated estimates · MP means megapixel'
            : 'Calibrated ground area · ' + m.ground_area_m2 + ' m²'}</p>
        </div>
      </div>
      <StatsPanel stats={[
        ['Crowd density', Number(m.density.toPrecision(4)) + ' ' + m.density_unit],
        ['Growth · last 5 s', m.growth_per_sec === null ? '—' : m.growth_per_sec + ' people/s'],
        ['Mean speed', m.mean_speed === null ? '—' : m.mean_speed + ' ' + m.speed_unit],
        ['Slow / fast tracks', m.slow_ids === null ? '—' : m.slow_ids.length + ' / ' + m.fast_ids?.length],
        ['Opposing tracks', m.opposing_ids?.length ?? '—'],
        ['Congestion estimate', indicator(m.congested)],
        ['Compression estimate', indicator(m.compression)],
        ['Bottleneck estimate', indicator(m.bottleneck)],
      ]} />
      <p className="mt-3 text-xs text-slate-600">{m.speed_samples} tracks with speed history · A dash means insufficient observations.</p>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer font-semibold">How to read these estimates</summary>
        <div className="mt-2 space-y-2 text-xs leading-5 text-slate-600">
          <p>Growth uses the full-frame count change over five seconds. Speed uses tracked foot positions over roughly one second.</p>
          <p>{m.ground_area_m2 === null
            ? 'Slow and fast cutoffs are 1% and 12% of frame height per second. The neighbourhood radius is 12% of frame height.'
            : 'Slow and fast cutoffs are 0.4 and 2.5 m/s. The neighbourhood radius is 2 m.'}
            {' '}Opposing tracks move at least 120° apart among the eight nearest neighbours within that radius.</p>
          <p>Congestion requires a slow track with three nearby slow neighbours for three seconds and no net crowd decline over five seconds. An approaching track suggests a bottleneck.</p>
          <p>Compression flags a drop of at least 20% in median nearest-neighbour spacing over five seconds without a count decline. These estimates do not measure physical pressure.</p>
        </div>
      </details>
      {groups.some(([, ids]) => ids?.length) && (
        <details className="mt-3 text-sm">
          <summary className="cursor-pointer font-semibold">Flagged ByteTrack IDs</summary>
          {groups.map(([label, ids]) => ids?.length ? <p key={label}>{label} · {ids.join(', ')}</p> : null)}
        </details>
      )}
    </section>
  );
}
