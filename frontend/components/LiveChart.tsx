'use client';

import { useEffect, useMemo, useState } from 'react';
import { Area, AreaChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

const series = {
  risk_score: { label: 'Risk score', stroke: '#b45309', fill: '#fef3c7' },
  people_count: { label: 'Crowd count', stroke: '#2356d8', fill: '#e8efff' },
  unique_people_tracked: { label: 'Unique people tracked', stroke: '#5142b2', fill: '#f1eeff' },
  fps: { label: 'Processing FPS', stroke: '#16806b', fill: '#e1f4ef' },
} as const;

type Metric = keyof typeof series;
type FrameRow = { video_time_sec: number; risk_score: number | null } & Record<Exclude<Metric, 'risk_score'>, number>;
const tabs: { key: Metric; label: string }[] = [
  { key: 'people_count', label: 'Crowd count' },
  { key: 'unique_people_tracked', label: 'Unique tracks' },
  { key: 'fps', label: 'FPS' },
  { key: 'risk_score', label: 'Risk score' },
];

function parseFrames(csv: string): FrameRow[] {
  const [header, ...lines] = csv.trim().split(/\r?\n/);
  const columns = header.split(',');
  const riskIndex = columns.indexOf('risk_score');
  const indexes = ['video_time_sec', 'people_count', 'unique_people_tracked', 'fps'].map(key => columns.indexOf(key));
  if (indexes.includes(-1)) return [];

  return lines.flatMap(line => {
    const cells = line.split(',');
    const values = indexes.map(index => cells[index]);
    if (values.some(value => !value?.trim())) return [];
    const [video_time_sec, people_count, unique_people_tracked, fps] = values.map(Number);
    if (![video_time_sec, people_count, unique_people_tracked, fps].every(Number.isFinite)) return [];
    const score = cells[riskIndex]?.trim() ? Number(cells[riskIndex]) : NaN;
    return [{ video_time_sec, people_count, unique_people_tracked, fps, risk_score: Number.isFinite(score) ? score : null }];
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
      if (value === null) {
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

export function LiveChart({ frameStatsUrl, id }: { frameStatsUrl?: string; id?: string }) {
  const [rows, setRows] = useState<FrameRow[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [tab, setTab] = useState<Metric>('people_count');
  const points = useMemo(() => rows ? sampleFrames(rows, tab) : [], [rows, tab]);

  useEffect(() => {
    if (!frameStatsUrl) return;
    const source = frameStatsUrl;
    const request = new AbortController();
    async function loadChart() {
      try {
        const response = await fetch(source, { signal: request.signal });
        if (!response.ok) throw new Error('Chart data unavailable.');
        const frames = parseFrames(await response.text());
        if (!request.signal.aborted) setRows(frames);
      } catch {
        if (!request.signal.aborted) setFailed(true);
      }
    }

    loadChart();
    return () => request.abort();
  }, [frameStatsUrl]);

  return (
    <section className="panel analytics-panel" id={id}>
      <div className="panel-header">
        <div><h2>Crowd Analytics</h2><p>Measurements over the recording timeline</p></div>
        {!!rows?.length && (
          <div className="segmented flex-wrap" role="group" aria-label="Analysis chart metric">
            {tabs.map(item => <button key={item.key} type="button" aria-pressed={tab === item.key} onClick={() => setTab(item.key)}>{item.label}</button>)}
          </div>
        )}
      </div>
      {tab === 'risk_score' && rows?.length && !points.some(row => row.risk_score !== null) ? (
        <p className="notice">Risk unavailable. Scoring requires a zone, five seconds of history and sufficient tracked movement data.</p>
      ) : rows?.length ? (
        <div className="chart-frame">
          <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={220}>
            <AreaChart data={points} margin={{ top: 8, right: 14, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke="#e7edf5" strokeDasharray="4 4" />
              <XAxis dataKey="video_time_sec" type="number" domain={[0, 'dataMax']} tickFormatter={formatVideoTime} tickLine={false} axisLine={false} minTickGap={24} tick={{ fill: '#617189', fontSize: 11 }} />
              <YAxis domain={tab === 'risk_score' ? [0, 100] : [0, 'auto']} allowDecimals={tab === 'fps'} width={42} tickLine={false} axisLine={false} tick={{ fill: '#617189', fontSize: 11 }} />
              <Tooltip labelFormatter={label => `Video time ${formatVideoTime(Number(label))}`} contentStyle={{ border: '1px solid #dce5ef', borderRadius: 8, fontSize: 12 }} />
              <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12, paddingTop: 12 }} />
              <Area key={tab} type="linear" dataKey={tab} name={series[tab].label} stroke={series[tab].stroke}
                fill={series[tab].fill} strokeWidth={2} dot={tab === 'risk_score' ? { r: 1.5 } : points.length === 1} isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      ) : !frameStatsUrl ? (
        <div className="chart-frame media-empty">Analyze a video to see crowd counts over time.</div>
      ) : <p className="notice" role="status">{failed ? 'Could not load frame statistics.' : rows ? 'No frame statistics are available.' : 'Loading frame statistics.'}</p>}
    </section>
  );
}
