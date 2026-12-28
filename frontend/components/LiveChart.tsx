'use client';

import { useEffect, useMemo, useState } from 'react';
import { Area, AreaChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

import { getSamples } from '@/lib/api';
import { timelineRow } from '@/lib/timeline';

const blue = { stroke: '#2356d8', fill: '#e8efff' };
const series = {
  people_count: { label: 'Crowd count', ...blue },
  density: { label: 'Density', ...blue },
  occupancy: { label: 'Highest occupancy (%)', ...blue },
  growth: { label: 'Growth (people/s)', ...blue },
  speed: { label: 'Mean speed', ...blue },
  anomalies: { label: 'Speed anomalies (tracks)', ...blue },
  direction: { label: 'Opposing tracks', ...blue },
  congestion: { label: 'Congestion', ...blue },
  risk_score: { label: 'Risk score', stroke: '#b45309', fill: '#fef3c7' },
  unique_people_tracked: { label: 'Unique people tracked', stroke: '#5142b2', fill: '#f1eeff' },
  fps: { label: 'Processing FPS', stroke: '#16806b', fill: '#e1f4ef' },
} as const;

type Metric = keyof typeof series;
type FrameRow = { video_time_sec: number } & Partial<Record<Metric, number | null>>;
const tabs = Object.keys(series) as Metric[];

function parseFrames(csv: string): FrameRow[] {
  const [header, ...lines] = csv.trim().split(/\r?\n/);
  const columns = header.split(',');
  const indexes = ['video_time_sec', 'people_count', 'unique_people_tracked', 'fps'].map(key => columns.indexOf(key));
  if (indexes.includes(-1)) return [];

  return lines.flatMap(line => {
    const cells = line.split(',');
    const values = indexes.map(index => cells[index]);
    if (values.some(value => !value?.trim())) return [];
    const [video_time_sec, people_count, unique_people_tracked, fps] = values.map(Number);
    if (![video_time_sec, people_count, unique_people_tracked, fps].every(Number.isFinite)) return [];
    return [{ video_time_sec, people_count, unique_people_tracked, fps }];
  });
}

function sampleFrames(rows: FrameRow[], metric: Metric) {
  if (rows.length <= 300) return rows;

  // Keep the low and high values in each group so short crowd peaks stay visible.
  const step = Math.ceil(rows.length / 149);
  const points = [rows[0]];
  for (let start = 1; start < rows.length - 1; start += step) {
    const end = Math.min(start + step, rows.length - 1);
    let low = -1;
    let high = -1;
    let gap = -1;
    for (let index = start; index < end; index++) {
      const value = rows[index][metric];
      if (value == null) {
        gap = index;
        continue;
      }
      if (low < 0 || value < (rows[low][metric] ?? Infinity)) low = index;
      if (high < 0 || value > (rows[high][metric] ?? -Infinity)) high = index;
    }
    for (const index of Array.from(new Set([low, high, gap])).sort((a, b) => a - b)) {
      if (index >= 0) points.push(rows[index]);
    }
  }
  points.push(rows[rows.length - 1]);
  return points;
}

function formatVideoTime(seconds: number) {
  if (seconds < 60) return `${Number(seconds.toFixed(2))}s`;
  const totalSeconds = Math.floor(seconds);
  const minutes = Math.floor(totalSeconds / 60);
  return `${minutes}:${String(totalSeconds % 60).padStart(2, '0')}`;
}

export function LiveChart({ jobId, frameStatsUrl }: { jobId: string; frameStatsUrl?: string }) {
  const [samples, setSamples] = useState<Awaited<ReturnType<typeof getSamples>> | null>(null);
  const [frames, setFrames] = useState<FrameRow[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const [tab, setTab] = useState<Metric>('people_count');
  const detail = tab === 'fps' || tab === 'unique_people_tracked';
  const timeline = useMemo(() => samples?.map(timelineRow), [samples]);
  const rows = detail ? frames : timeline;
  const points = useMemo(() => rows ? sampleFrames(rows, tab) : [], [rows, tab]);
  const metrics = samples?.[0]?.analytics;
  const unit = tab === 'density' ? metrics?.density_unit : tab === 'speed' ? metrics?.speed_unit : '';

  useEffect(() => {
    setFailed(false);
    if (rows) return;
    const request = new AbortController();
    async function loadChart() {
      const signal = request.signal;
      if (detail && frameStatsUrl) {
        const response = await fetch(frameStatsUrl, { signal });
        if (!response.ok) throw new Error();
        const data = parseFrames(await response.text());
        if (!signal.aborted) setFrames(data);
      } else {
        const data = await getSamples(jobId, signal);
        if (!signal.aborted) setSamples(data);
      }
    }
    loadChart().catch(() => { if (!request.signal.aborted) setFailed(true); });
    return () => request.abort();
  }, [jobId, detail, frameStatsUrl, rows, retry]);

  return (
    <section className="panel analytics-panel" id="analytics">
      <div className="panel-header flex-wrap">
        <div><h2>Crowd Analytics</h2><p>{detail ? 'Per-frame measurements' : 'Recording samples'} · Gaps indicate unavailable measurements</p></div>
        <select aria-label="Analysis chart metric" className="max-w-full rounded-lg border bg-white p-2 text-sm"
          value={tab} onChange={event => setTab(event.target.value as Metric)}>
          {tabs.map(key => (frameStatsUrl || (key !== 'unique_people_tracked' && key !== 'fps')) &&
            <option key={key} value={key}>{series[key].label}</option>)}
        </select>
      </div>
      {rows?.length && !points.some(row => row[tab] != null) ? (
        <p className="notice">{tab === 'occupancy' ? 'No zone occupancy measurements.' :
          tab === 'risk_score' ? 'Risk unavailable. Scoring requires all six parameters.' :
          'Insufficient observations for this measurement.'}</p>
      ) : rows?.length ? (
        <div className="chart-frame">
          <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={220}>
            <AreaChart data={points} margin={{ top: 8, right: 14, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke="#e7edf5" strokeDasharray="4 4" />
              <XAxis dataKey="video_time_sec" type="number" domain={[0, 'dataMax']} tickFormatter={formatVideoTime} tickLine={false} axisLine={false} minTickGap={24} tick={{ fill: '#617189', fontSize: 11 }} />
              <YAxis domain={tab === 'risk_score' ? [0, 100] : tab === 'growth' ? ['auto', 'auto'] : tab === 'congestion' ? [0, 1] : [0, 'auto']}
                ticks={tab === 'congestion' ? [0, 1] : undefined}
                tickFormatter={tab === 'congestion' ? value => value ? 'Yes' : 'No' : undefined}
                allowDecimals={['fps', 'growth', 'speed', 'density', 'occupancy'].includes(tab)} width={52} tickLine={false} axisLine={false} tick={{ fill: '#617189', fontSize: 11 }} />
              <Tooltip labelFormatter={label => `Video time ${formatVideoTime(Number(label))}`} contentStyle={{ border: '1px solid #dce5ef', borderRadius: 8, fontSize: 12 }} />
              <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12, paddingTop: 12 }} />
              <Area key={tab} type={tab === 'congestion' ? 'stepAfter' : 'linear'} dataKey={tab}
                name={series[tab].label + (unit ? ' (' + unit + ')' : '')} stroke={series[tab].stroke}
                fill={series[tab].fill} strokeWidth={2} dot={{ r: 1.5 }} isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      ) : failed ? (
        <p role="alert" className="notice">Could not load measurements. <button className="text-link" onClick={() => setRetry(retry + 1)}>Retry</button></p>
      ) : <p className="notice" role="status">{rows ? 'No measurements recorded.' : 'Loading measurements…'}</p>}
    </section>
  );
}
