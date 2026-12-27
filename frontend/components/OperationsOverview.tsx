'use client';

import { AlertDetails } from './AlertBanner';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import {
  Activity, ArrowRight, Bell, CameraOff, ChartNoAxesCombined, CircleAlert,
  MapPin, ShieldAlert, Users, Video,
} from 'lucide-react';
import { LiveChart } from './LiveChart';
import { WorkspaceShell } from './WorkspaceShell';
import { getJobStatus, latestAnalysisKey, type AnalysisResult } from '@/lib/api';

const cameraSlots = [
  { name: 'Central Concourse', camera: 'CAM 01', file: 'demo-corridor.mp4' },
  { name: 'North Entrance', camera: 'CAM 02', file: 'demo-event.mp4' },
  { name: 'West Lobby', camera: 'CAM 03', file: 'demo-retail.mp4' },
  { name: 'South Plaza', camera: 'CAM 04', file: null },
];

function CameraGrid({ demoClips }: { demoClips: string[] }) {
  const [playing, setPlaying] = useState<string | null>(null);
  const [failed, setFailed] = useState<string[]>([]);

  return (
    <section className="panel" id="cameras">
      <div className="panel-header">
        <div><h2>Live CCTV Monitoring</h2><p>Live feeds unavailable{demoClips.length > 0 && ` · ${demoClips.length} sample ${demoClips.length === 1 ? 'clip' : 'clips'}`}</p></div>
        <span className="tag"><Video size={14} /> 4 camera slots</span>
      </div>
      <div className="camera-grid">
        {cameraSlots.map(({ name, camera, file }) => {
          const available = file && demoClips.includes(file) && !failed.includes(file);
          return (
            <article className="camera-card" key={camera}>
              <div className="camera-view">
                <span className="camera-id">{camera}</span>
                {available && playing === file ? (
                  <video src={`/${file}`} controls autoPlay muted playsInline aria-label={`${name} sample recording`}
                    onError={() => { setFailed(current => [...current, file]); setPlaying(null); }} />
                ) : (
                  <div className="camera-empty">
                    {available ? <Video size={26} /> : <CameraOff size={26} />}
                    {available ? (
                      <button className="camera-play" type="button" onClick={() => setPlaying(file)}>Play sample clip</button>
                    ) : <span>{file && failed.includes(file) ? 'Sample clip unavailable' : 'No feed connected'}</span>}
                  </div>
                )}
              </div>
              <div className="camera-caption"><strong>{name}</strong><span>{available ? 'Recording' : 'Offline'}</span></div>
            </article>
          );
        })}
      </div>
    </section>
  );
}

export function OperationsOverview({ demoClips }: { demoClips: string[] }) {
  const [latest, setLatest] = useState<AnalysisResult | null>(null);

  useEffect(() => {
    let active = true;

    async function loadLatestAnalysis() {
      try {
        const jobId = window.sessionStorage.getItem(latestAnalysisKey);
        if (!jobId) return;
        const result = await getJobStatus(jobId);
        if (active && result.status === 'done' && typeof result.stats?.average_people_count === 'number') {
          setLatest(result);
        }
      } catch {
        // A restarted analysis service may no longer have the recorded job.
      }
    }

    void loadLatestAnalysis();
    return () => { active = false; };
  }, []);

  const stats = latest?.stats;
  const alerts = latest?.alerts ?? [];
  const risk = latest?.frame_data?.risk;
  const metrics = [
    { label: 'Current people count', value: stats?.people_count, icon: Users, tone: 'blue', detail: 'Final frame of the recording' },
    { label: 'Peak crowd count', value: stats?.peak_people_count, icon: ChartNoAxesCombined, tone: 'indigo', detail: 'Highest count in any frame' },
    { label: 'Average crowd count', value: stats?.average_people_count.toFixed(2), icon: Activity, tone: 'teal', detail: 'Across all analyzed frames' },
    { label: 'Unique people tracked', value: stats?.unique_people_tracked, icon: MapPin, tone: 'amber', detail: 'Distinct ByteTrack IDs' },
  ];

  return (
    <WorkspaceShell status={<span className="tag demo-tag"><span className="status-dot" /> Recorded video</span>}>
      <section id="overview" className="page-intro">
        <div>
          <h1>Overall Dashboard</h1>
          <p>Review crowd counts and tracking from your latest completed video analysis.</p>
        </div>
        {stats && <span className="snapshot-label">{stats.total_frames.toLocaleString('en-US')} frames · {stats.resolution}</span>}
      </section>

      <div className="metric-grid">
        {metrics.map(({ label, value, icon: Icon, tone, detail }) => (
          <article key={label} className="panel metric-card">
            <span className={`metric-icon tone-${tone}`}><Icon size={19} aria-hidden="true" /></span>
            <h2>{label}</h2>
            <div className="metric-value">{value ?? '—'}</div>
            <p>{detail}</p>
          </article>
        ))}
      </div>

      <div className="analytics-grid">
        <LiveChart key={latest?.job_id ?? 'empty'} frameStatsUrl={latest?.frame_stats_url} id="analytics" />
        <section className="panel risk-panel" id="risk">
          <div className="panel-header">
            <div><h2>Crowd Risk Level</h2><p>Recorded video analysis</p></div><ShieldAlert size={20} className="panel-icon" />
          </div>
          <div className="risk-summary">
            <span className={risk?.score == null ? 'tag' : 'risk-badge risk-' + risk.classification.toLowerCase()}>
              {risk?.score == null ? 'Unavailable' : risk.classification + ' · ' + risk.score.toFixed(2) + '/100'}
            </span>
            <p>Final frame · Review risk notifications below.</p>
          </div>
        </section>
      </div>

      <CameraGrid demoClips={demoClips} />

      <div className="details-grid">
        <section className="panel" id="density">
          <div className="panel-header"><div><h2>Crowd Density</h2><p>Relative frequency of detections</p></div><Activity size={19} className="panel-icon" /></div>
          {latest?.heatmap_url ? (
            <a href={latest.heatmap_url} target="_blank" rel="noreferrer" className="text-link">Open recording heatmap <ArrowRight size={15} /></a>
          ) : <p className="notice">{latest ? 'No people were detected in the recording.' : 'Analyze a recording to generate a density heatmap.'}</p>}
        </section>

        <section className="panel" id="alerts">
          <div className="panel-header"><div><h2>Alerts &amp; Notifications</h2><p>Recorded risk notifications</p></div><Bell size={19} className="panel-icon" /></div>
          {alerts.length ? (
            <ul className="alert-list">
              {alerts.slice(-3).reverse().map((alert, index) => (
                <li key={`${alert.video_time_sec}-${index}`}>
                  <span className={'alert-icon ' + (alert.level === 'CRITICAL' ? 'risk-high' : 'risk-medium')}><CircleAlert size={17} /></span>
                  <AlertDetails event={alert} />
                  <time dateTime={`PT${alert.video_time_sec}S`}>{alert.video_time_sec.toFixed(1)} s</time>
                </li>
              ))}
            </ul>
          ) : <p className="notice mb-3">{latest ? 'No notifications in this recording.' : 'Alerts appear here after a recording is analyzed.'}</p>}
          <Link href="/dashboard#notifications" className="text-link">Configure analysis notifications <ArrowRight size={15} /></Link>
        </section>
      </div>

      <section className="panel zone-panel" id="zones">
        <div className="panel-header"><div><h2>Zone Monitoring</h2><p>Uploaded recordings are analyzed across the entire frame.</p></div><MapPin size={19} className="panel-icon" /></div>
      </section>
    </WorkspaceShell>
  );
}
