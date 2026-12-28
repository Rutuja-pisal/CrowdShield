'use client';

import { useEffect, useState } from 'react';
import { ChartNoAxesCombined, MapPin, Shield, Users } from 'lucide-react';
import { AnalysisHistory } from './AnalysisHistory';
import { AnalysisResults } from './AnalysisResults';
import { WorkspaceShell } from './WorkspaceShell';
import { detectionModes, getJobStatus, latestAnalysisKey, listAnalyses, type AnalysisResult } from '@/lib/api';

export function OperationsOverview() {
  const [latest, setLatest] = useState<AnalysisResult | null>(null);
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading');

  useEffect(() => {
    if (state !== 'loading') return;
    const request = new AbortController();
    const { signal } = request;
    async function load() {
      let selected = null;
      try { selected = sessionStorage.getItem(latestAnalysisKey); } catch { /* Storage disabled. */ }
      let result = selected ? await getJobStatus(selected, signal).catch(() => null) : null;
      if (result?.status !== 'done') {
        const [recent] = await listAnalyses(0, 1, signal);
        result = recent ? await getJobStatus(recent.job_id, signal) : null;
      }
      if (result && result.status !== 'done') throw new Error();
      if (!signal.aborted) {
        setLatest(result);
        setState('ready');
      }
    }
    load().catch(() => { if (!signal.aborted) setState('error'); });
    return () => request.abort();
  }, [state]);

  useEffect(() => {
    if (state !== 'loading' && location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }, [state, latest]);

  const stats = latest?.stats;
  const risk = latest?.frame_data?.risk;
  const metrics = [
    { label: 'Current people count', value: stats?.people_count, icon: Users, tone: 'blue', detail: 'Final frame' },
    { label: 'Current risk score', value: risk?.score?.toFixed(2), icon: Shield, tone: 'amber',
      detail: risk?.score == null ? 'Risk unavailable' : <span className={'risk-badge risk-' + risk.classification.toLowerCase()}>{risk.classification}</span> },
    { label: 'Peak crowd count', value: stats?.peak_people_count, icon: ChartNoAxesCombined, tone: 'indigo',
      detail: stats?.average_people_count != null ? 'Average · ' + stats.average_people_count.toFixed(2) : 'Across all frames' },
    { label: 'Unique people tracked', value: stats?.unique_people_tracked, icon: MapPin, tone: 'teal', detail: 'Distinct ByteTrack IDs' },
  ];

  return (
    <WorkspaceShell hasResults={!!latest} status={<span className="tag demo-tag"><span className="status-dot" /> Recorded video</span>}>
      <section id="overview" className="page-intro">
        <div className="min-w-0">
          <h1>Overall Dashboard</h1>
          <p className="break-all">{latest ? (latest.filename || latest.job_id) + ' · Final frame' : 'Review a completed recording or upload a new video.'}</p>
        </div>
        {stats && <span className="snapshot-label">{stats.detection_mode && detectionModes[stats.detection_mode] + ' · '}{stats.total_frames.toLocaleString()} frames · {stats.resolution}</span>}
      </section>
      {state === 'loading' ? <p className="panel" role="status">Loading analysis…</p> :
        state === 'error' ? <p className="notice notice-error" role="alert">Could not load the analysis. <button className="text-link" onClick={() => setState('loading')}>Retry</button></p> :
        latest ? (
          <>
            <div className="metric-grid">
              {metrics.map(({ label, value, icon: Icon, tone, detail }) => (
                <article key={label} className="panel metric-card">
                  <span className={'metric-icon tone-' + tone}><Icon size={19} aria-hidden="true" /></span>
                  <h2>{label}</h2>
                  <div className="metric-value">{value ?? '—'}</div>
                  <p>{detail}</p>
                </article>
              ))}
            </div>
            <AnalysisResults key={latest.job_id} result={latest} overview />
          </>
        ) : <p className="panel media-empty">Upload a recording to see measurements, alerts and reports.</p>}
      {state !== 'loading' && <AnalysisHistory selected={latest?.job_id} onOpen={saved => {
        setLatest(saved);
        setState('ready');
        try { sessionStorage.setItem(latestAnalysisKey, saved.job_id); } catch { /* Storage disabled. */ }
        location.hash = 'overview';
        document.getElementById('overview')?.scrollIntoView();
      }} />}
    </WorkspaceShell>
  );
}
