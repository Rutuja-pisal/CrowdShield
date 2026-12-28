import type { Sample } from './api';

export function timelineRow({ video_time_sec, people_count, analytics: m, zones, risk }: Sample) {
  return {
    video_time_sec, people_count, risk_score: risk.score,
    density: m.density,
    occupancy: zones.length ? Math.max(...zones.map(zone => zone.occupancy_pct)) : null,
    growth: m.growth_per_sec,
    speed: m.mean_speed,
    anomalies: m.slow_ids && m.fast_ids && m.speed_samples > 0
      ? new Set([...m.slow_ids, ...m.fast_ids]).size : null,
    direction: m.speed_samples >= 2 && m.opposing_ids ? m.opposing_ids.length : null,
    congestion: m.congested == null ? null : Number(m.congested),
  };
}
