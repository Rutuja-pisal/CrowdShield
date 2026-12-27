'use client';

import { useEffect, useId, useRef, useState } from 'react';
import {
  AlertCircle, Check, Download, FileVideo, Settings2, Upload, Wifi, WifiOff,
} from 'lucide-react';
import { AnalysisHistory } from '@/components/AnalysisHistory';
import { AlertSettings, type AlertConfig } from '@/components/AlertSettings';
import { ZoneEditor, ZoneReadings } from '@/components/ZoneEditor';
import { AnalyticsPanel } from '@/components/AnalyticsPanel';
import { RiskPanel } from '@/components/RiskPanel';
import type { Zone } from '@/lib/api';
import { AlertBanner } from '@/components/AlertBanner';
import { LiveChart } from '@/components/LiveChart';
import { StatsPanel } from '@/components/StatsPanel';
import { WorkspaceShell } from '@/components/WorkspaceShell';
import { checkBackendHealth, getDownloadUrl, getJobStatus, latestAnalysisKey, streamJobUpdates, uploadVideo, type AnalysisResult, type CrowdCounts } from '@/lib/api';

const sliders = [
  { key: 'confidence', label: 'Detection confidence', min: 0.2, max: 0.9, step: 0.05 },
] as const;

const defaultConfig = { confidence: 0.2 };
const defaultAlerts: AlertConfig = { email_enabled: false, email_from: '', email_password: '', email_to: '', sustained_sec: 3, cooldown_sec: 30, sound_enabled: false };
const videoTypes = ['video/mp4', 'video/avi', 'video/x-msvideo', 'video/quicktime', 'video/x-matroska', 'video/webm'];
const videoFormats = [...videoTypes, '.mp4', '.avi', '.mov', '.mkv', '.webm'].join(',');
const resultFiles = ['Annotated video (MP4)', 'Crowd density heatmap (PNG)', 'Crowd count and tracking charts', 'Frame statistics and crowd alerts', 'Downloadable results (ZIP)'];

function crowdMetrics(counts: CrowdCounts) {
  return [
    ['Current people count', counts.people_count],
    ['Peak crowd count', counts.peak_people_count],
    ['Average crowd count', counts.average_people_count.toFixed(2)],
    ['Unique people tracked', counts.unique_people_tracked],
  ] as const;
}

function VideoResult({ src }: { src: string }) {
  const [failed, setFailed] = useState(false);
  return (
    <section className="panel">
      <div className="panel-header">
        <h2>Annotated video</h2>
        <a className="text-link" href={src} target="_blank" rel="noreferrer">Open MP4 <Download size={14} /></a>
      </div>
      {failed ? (
        <p className="notice">The browser could not play the preview. Open the MP4 directly or download the results ZIP.</p>
      ) : (
        <video className="analysis-media" src={src} controls playsInline preload="metadata"
          aria-label="Annotated crowd analysis video" onError={() => setFailed(true)} />
      )}
    </section>
  );
}

function AnalysisResults({ result }: { result: AnalysisResult }) {
  const { stats, job_id: jobId } = result;
  const exports = [
    { name: 'Frame statistics CSV', url: result.frame_stats_url },
    { name: 'Zone statistics CSV', url: result.zone_stats_url },
    { name: 'Alert log CSV', url: result.alerts_url },
  ].filter(file => file.url);

  return (
    <div className="analysis-stack" aria-label="Analysis results">
      <section className="panel">
        <div className="panel-header flex-wrap">
          <div><h2>Analysis complete</h2><p>{stats?.total_frames ?? result.total_frames} frames{stats && ` · ${stats.duration_sec.toFixed(1)} s · ${stats.resolution}`}</p></div>
          <a className="button button-primary" href={getDownloadUrl(jobId, 'zip')}><Download size={15} /> Download ZIP</a>
        </div>
        {stats && typeof stats.average_people_count === 'number' && (
          <>
            <StatsPanel stats={[
              ...crowdMetrics(stats),
              ['Source frame rate', `${stats.source_fps.toFixed(1)} FPS`],
              ['Alerts recorded', stats.total_alerts],
            ]} />
            <p className="mt-3 text-xs text-slate-600">
              The current count is from the final frame. Unique people are estimated from distinct ByteTrack IDs.
            </p>
          </>
        )}
        {stats && typeof stats.average_people_count !== 'number' && (
          <p className="notice">Run this recording through full-frame analysis to see crowd counts and tracking metrics.</p>
        )}
      </section>
      <RiskPanel risk={result.frame_data?.risk} final />
      <AnalyticsPanel metrics={result.frame_data?.analytics} final />
      <ZoneReadings rows={result.frame_data?.zones} final />
      {result.annotated_video_url && <VideoResult key={result.annotated_video_url} src={result.annotated_video_url} />}
      {result.heatmap_url && (
        <section className="panel">
          <div className="panel-header flex-wrap">
            <div><h2>Crowd density heatmap</h2><p>Warmer colors show areas with more frequent person detections.</p></div>
            <a className="text-link" href={result.heatmap_url} target="_blank" rel="noreferrer">Open PNG <Download size={14} /></a>
          </div>
          {/* The backend returns the URL for each completed analysis. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img className="analysis-media" src={result.heatmap_url} alt="Heatmap of person detections across the analyzed video" />
        </section>
      )}
      {result.frame_stats_url && <LiveChart key={result.frame_stats_url} frameStatsUrl={result.frame_stats_url} />}
      <AlertBanner result={result} />
      <section className="panel">
        <div className="panel-header"><h2>Data exports</h2></div>
        <div className="flex flex-wrap gap-2">{exports.map(file => <a key={file.name} className="button" href={file.url} download><Download size={14} /> {file.name}</a>)}</div>
      </section>
    </div>
  );
}

function ProcessingPreview({ result }: { result: AnalysisResult | null }) {
  const frame = result?.frame_data;
  const progress = Math.max(0, Math.min(100, Math.round(result?.progress ?? 0)));
  return (
    <section className="panel analysis-stack">
      <div className="panel-header mb-0">
        <div>
          <h2>Processing video</h2>
          <p>{result?.processed_frames ?? 0}{result?.total_frames ? ` / ${result.total_frames}` : ''} frames</p>
        </div>
        {!!result?.total_frames && <strong className="text-sm tabular-nums">{progress}%</strong>}
      </div>
      <progress className="job-progress" value={result?.total_frames ? progress : undefined} max={100} aria-label="Video analysis progress" />
      {result?.preview_frame ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img className="analysis-media" src={`data:image/jpeg;base64,${result.preview_frame}`} alt="Latest annotated frame from the processing job" />
      ) : <div className="media-empty">Waiting for the first annotated frame…</div>}
      <RiskPanel risk={frame?.risk} />
      {result && <AlertBanner result={result} processing />}
      <AnalyticsPanel metrics={frame?.analytics} />
      <ZoneReadings rows={frame?.zones} />
      {frame && typeof frame.average_people_count === 'number' && (
        <StatsPanel stats={[
          ...crowdMetrics(frame),
          ['Processing speed', `${frame.fps.toFixed(1)} FPS`],
        ]} />
      )}
    </section>
  );
}

export default function DashboardPage() {
  const [file, setFile] = useState<File | null>(null);
  const [zones, setZones] = useState<Zone[]>([]);
  const [ground, setGround] = useState({ width_m: '', depth_m: '' });
  const [editing, setEditing] = useState(false);
  const [previewKey, setPreviewKey] = useState(0);
  const [jobId, setJobId] = useState<string | null>(null);
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [state, setState] = useState<'idle' | 'uploading' | 'processing' | 'done' | 'error'>('idle');
  const [error, setError] = useState('');
  const [fileError, setFileError] = useState('');
  const [backendOnline, setBackend] = useState<boolean | null>(null);
  const [config, setConfig] = useState(defaultConfig);
  const [alerts, setAlerts] = useState(defaultAlerts);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const audio = useRef<AudioContext | null>(null);
  const heard = useRef(0);
  useEffect(() => () => { void audio.current?.close(); }, []);
  useEffect(() => {
    const events = result?.alerts ?? [];
    const ctx = audio.current;
    if (!ctx || events.length <= heard.current) return;
    const critical = events.slice(heard.current).some(event => event.level === 'CRITICAL');
    heard.current = events.length;
    if (!critical || ctx.state !== 'running') return;
    const oscillator = ctx.createOscillator();
    const gain = ctx.createGain();
    oscillator.frequency.value = 880;
    gain.gain.setValueAtTime(0.08, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.4);
    oscillator.connect(gain).connect(ctx.destination);
    oscillator.start();
    oscillator.stop(ctx.currentTime + 0.4);
  }, [result]);

  const uploadRequest = useRef<AbortController | null>(null);
  const settingsId = useId();
  const busy = state === 'uploading' || state === 'processing';

  useEffect(() => {
    let active = true;
    checkBackendHealth().then(online => { if (active) setBackend(online); });
    return () => { active = false; };
  }, []);

  useEffect(() => () => uploadRequest.current?.abort(), []);

  useEffect(() => {
    if (!jobId) return;

    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const finish = (data: AnalysisResult) => {
      if (!active) return;
      setResult(data);
      setState('done');
      try {
        window.sessionStorage.setItem(latestAnalysisKey, data.job_id);
      } catch {
        // Results remain visible if the browser blocks session storage.
      }
    };
    const fail = (message: string) => { if (active) { setError(message); setState('error'); } };

    const poll = async () => {
      try {
        const update = await getJobStatus(jobId);
        if (!active) return;
        if (update.status === 'done') finish(update);
        else if (update.status === 'error') fail(update.error || 'Processing failed.');
        else {
          setResult(update);
          timer = setTimeout(poll, 1500);
        }
      } catch {
        fail('Lost the connection to the analysis service.');
      }
    };

    const stop = streamJobUpdates(jobId, data => { if (active) setResult(data); }, finish, fail, poll);
    return () => { active = false; stop(); clearTimeout(timer); };
  }, [jobId]);

  async function refreshBackend() {
    setBackend(null);
    setBackend(await checkBackendHealth());
  }

  function chooseVideo(next: File | undefined) {
    if (busy || !next) return;
    if (!videoTypes.includes(next.type) && !/\.(mp4|avi|mov|mkv|webm)$/i.test(next.name)) {
      setFileError('Choose an MP4, AVI, MOV, MKV or WebM video.');
      return;
    }
    if (next.size === 0) {
      setFileError('The selected file is empty.');
      return;
    }
    setFileError('');
    setFile(next);
    if (file) setGround({ width_m: '', depth_m: '' });
    setZones([]);
    setEditing(false);
    setPreviewKey(k => k + 1);
  }

  function reset() {
    setJobId(null);
    setResult(null);
    setFile(null);
    setGround({ width_m: '', depth_m: '' });
    setZones([]);
    setEditing(false);
    setError('');
    setFileError('');
    setState('idle');
  }

  async function startAnalysis() {
    if (!file || !backendOnline || busy || uploadRequest.current) return;
    const calibration = ground.width_m || ground.depth_m
      ? { width_m: Number(ground.width_m), depth_m: Number(ground.depth_m) } : undefined;
    if (calibration && Object.values(calibration).some(v => !(v >= 0.001 && v <= 1e6))) {
      setSettingsOpen(true);
      setFileError('Provide both ground dimensions in metres or leave both blank.');
      return;
    }
    if (alerts.email_enabled && (!alerts.email_from.trim() || !alerts.email_password.trim() || !alerts.email_to.trim())) {
      setFileError('Complete the email notification fields or turn off email alerts.');
      return;
    }
    heard.current = 0;
    void audio.current?.close();
    audio.current = null;
    if (alerts.sound_enabled && window.AudioContext) {
      try {
        audio.current = new AudioContext();
        void audio.current.resume().catch(() => {});
      } catch { /* Visual notifications remain available without browser audio. */ }
    }
    const request = new AbortController();
    uploadRequest.current = request;
    setJobId(null);
    setResult(null);
    setError('');
    setFileError('');
    setState('uploading');
    try {
      const job = await uploadVideo(file, { ...config, ...alerts, zones, calibration }, request.signal);
      setState('processing');
      setJobId(job.job_id);
    } catch (err) {
      if (request.signal.aborted) return;
      setError(err instanceof Error ? err.message : 'Upload failed.');
      setState('error');
    } finally {
      uploadRequest.current = null;
    }
  }

  const status = (
    <span className={`tag ${backendOnline === false ? 'risk-high' : backendOnline ? 'risk-low' : ''}`} role="status">
      {backendOnline === false ? <WifiOff size={14} /> : <Wifi size={14} />}
      {backendOnline === null ? 'Checking service' : backendOnline ? 'Analysis service online' : 'Analysis service offline'}
    </span>
  );

  return (
    <WorkspaceShell analysis status={status}>
      <div className="page-intro">
        <div><h1>Video Upload &amp; Analysis</h1><p>Count and track people across the full frame of a recording.</p></div>
        {state === 'done' && <button className="button" type="button" onClick={reset}><Upload size={15} /> New video</button>}
      </div>
      <div className="analysis-grid">
        <div className="analysis-stack">
          {(state === 'idle' || state === 'uploading' || state === 'error') && (
            <>
              {state === 'error' && <p className="notice notice-error" role="alert">{error}</p>}
              <section className="panel">
                <div className="panel-header flex-wrap">
                  <div><h2>Upload a recording</h2><p>Choose a video to analyze the full frame automatically.</p></div>
                  <button type="button" className="button" disabled={busy} aria-expanded={settingsOpen} aria-controls={settingsId}
                    onClick={() => setSettingsOpen(open => !open)}><Settings2 size={15} /> Analysis settings</button>
                </div>
                <div className="upload-zone" data-dragging={dragging}
                  onDragOver={event => { event.preventDefault(); if (!busy) setDragging(true); }}
                  onDragLeave={() => setDragging(false)}
                  onDrop={event => { event.preventDefault(); setDragging(false); chooseVideo(event.dataTransfer.files[0]); }}>
                  <span className="metric-icon tone-blue"><Upload size={19} /></span>
                  <div><h3>Drop a video here</h3><p>MP4, AVI, MOV, MKV or WebM</p></div>
                  <input ref={input} type="file" hidden accept={videoFormats} aria-label="Choose a video"
                    disabled={busy} onChange={event => { chooseVideo(event.target.files?.[0]); event.target.value = ''; }} />
                  <button className="button" type="button" onClick={() => input.current?.click()} disabled={busy}>Browse files</button>
                </div>
                {file && <div className="file-line"><span><strong>{file.name}</strong> · {(file.size / 1e6).toFixed(1)} MB</span><button className="text-link" type="button" onClick={reset} disabled={busy}>Remove</button></div>}
                {file && <ZoneEditor key={previewKey} file={file} zones={zones} onChange={setZones}
                  onEditing={setEditing} locked={busy} />}
                {file && !zones.length && <p className="text-xs text-slate-600">Add a zone with a capacity to include occupancy in the risk score. Full-frame analysis works without zones.</p>}
                {fileError && <p className="notice notice-error mt-3" role="alert">{fileError}</p>}
                <div className="analysis-actions">
                  <button className="button button-primary" type="button" onClick={startAnalysis} disabled={!file || !backendOnline || busy || editing}>
                    <FileVideo size={16} /> {state === 'uploading' ? 'Uploading…' : 'Start analysis'}
                  </button>
                  {backendOnline === false && <button className="button" type="button" onClick={refreshBackend}>Retry connection</button>}
                </div>
              </section>
              <section id={settingsId} className="panel" hidden={!settingsOpen}>
                <div className="panel-header"><h2>Analysis settings</h2></div>
                <fieldset className="form-grid" disabled={busy}>
                  <div className="col-span-full">
                    <h3>Ground calibration · Optional</h3>
                    <p className="mb-3 text-xs text-slate-600">For fixed overhead or rectified video, enter the ground dimensions covered by the entire frame. Leave blank for pixel estimates.</p>
                    <div className="grid grid-cols-2 gap-3">
                      {(['width_m', 'depth_m'] as const).map(key => (
                        <label key={key}>{key === 'width_m' ? 'Width (m)' : 'Depth (m)'}
                          <input type="number" min="0.001" step="any" className="block w-full rounded-lg border p-2"
                            value={ground[key]} onChange={event => setGround({ ...ground, [key]: event.target.value })} />
                        </label>
                      ))}
                    </div>
                  </div>
                  {sliders.map(({ key, label, min, max, step }) => (
                    <label key={key}>
                      <span>{label}<output>{config[key]}</output></span>
                      <input type="range" aria-label={label} min={min} max={max} step={step} value={config[key]}
                        onChange={event => setConfig(previous => ({ ...previous, [key]: event.target.valueAsNumber }))} />
                    </label>
                  ))}
                  <label>
                    <span>Medium warning delay<output>{alerts.sustained_sec} s</output></span>
                    <input type="range" aria-label="Medium warning delay" min={0} max={120} step={1} value={alerts.sustained_sec}
                      onChange={event => setAlerts(previous => ({ ...previous, sustained_sec: event.target.valueAsNumber }))} />
                  </label>
                  <label>
                    <span>Notification cooldown<output>{alerts.cooldown_sec} s</output></span>
                    <input type="range" aria-label="Notification cooldown" min={0} max={300} step={5} value={alerts.cooldown_sec}
                      onChange={event => setAlerts(previous => ({ ...previous, cooldown_sec: event.target.valueAsNumber }))} />
                  </label>
                  <p className="text-xs text-slate-600">Times use the recording clock. Escalation to high risk bypasses both timers.</p>
                </fieldset>
              </section>
            </>
          )}
          {state === 'processing' && <ProcessingPreview result={result} />}
          {state === 'done' && result && <AnalysisResults result={result} />}
        </div>
        <aside className="analysis-stack" aria-label="Video analysis options">
          {backendOnline === false && (
            <p className="notice flex items-start gap-2"><AlertCircle size={16} className="shrink-0" /> Start the FastAPI service to run an analysis. You can still select a file and adjust settings.</p>
          )}
          {!busy && backendOnline && (
            <AnalysisHistory key={result?.job_id} selected={result?.job_id} onOpen={saved => {
              void audio.current?.close();
              audio.current = null;
              setJobId(null);
              setResult(saved);
              setState('done');
              try { window.sessionStorage.setItem(latestAnalysisKey, saved.job_id); } catch { /* Storage disabled. */ }
            }} />
          )}
          <AlertSettings config={alerts} onChange={setAlerts} locked={busy} backendOnline={backendOnline === true} />
          <section className="panel">
            <div className="panel-header"><h2>Analysis outputs</h2></div>
            <ul className="analysis-side-list">
              {resultFiles.map(label => <li key={label}><Check size={15} aria-hidden="true" /> {label}</li>)}
            </ul>
          </section>
        </aside>
      </div>
    </WorkspaceShell>
  );
}
