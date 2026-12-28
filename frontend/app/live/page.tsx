'use client';

import { useEffect, useState, type FormEvent } from 'react';
import { Camera, CameraOff, Plus } from 'lucide-react';
import { WorkspaceShell } from '@/components/WorkspaceShell';
import { ZoneEditor, ZoneReadings } from '@/components/ZoneEditor';
import { AlertDetails } from '@/components/AlertBanner';
import { AnalyticsPanel } from '@/components/AnalyticsPanel';
import { RiskPanel } from '@/components/RiskPanel';
import { cameraRequest, type CameraHistory, type CameraKind, type LiveCamera, type Zone } from '@/lib/api';

const kinds = { webcam: 'Laptop webcam', ip: 'IP camera · HTTP / MJPEG', rtsp: 'RTSP stream' };
const input = 'mt-1 block w-full min-w-0 rounded-lg border bg-white p-2 text-sm font-normal';
const time = (seconds: number) => new Date(seconds * 1000).toLocaleString();
const explain = (error: unknown) => error instanceof Error ? error.message : 'Camera service unavailable.';

function StreamAddress({ kind, required = true }: { kind: CameraKind; required?: boolean }) {
  return <label>Stream URL{!required && ' · Leave blank to reuse'}
    <input type="password" autoComplete="off" className={input} name="url" required={required}
      placeholder={kind === 'rtsp' ? 'rtsp://camera/stream' : 'http://camera/video'} />
  </label>;
}

function AddCamera({ refresh }: { refresh: () => void }) {
  const [kind, setKind] = useState<CameraKind>('webcam');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const capacity = Number(fields.get('capacity'));
    const zones = capacity ? [{ name: 'Full view', capacity, points: [[0,0],[1,0],[1,1],[0,1]] }] : [];
    setBusy(true);
    setError('');
    try {
      await cameraRequest('', 'POST', { name: fields.get('name'), kind, zones,
        ...(kind === 'webcam' ? { device: Number(fields.get('device')) } : { url: fields.get('url') }) });
      form.reset();
      setKind('webcam');
      refresh();
    } catch (err) { setError(explain(err)); }
    finally { setBusy(false); }
  }

  return (
    <form className="panel" onSubmit={submit}>
      <div className="panel-header"><div><h2>Add camera</h2>
        <p>Use a webcam on the backend computer or a direct camera stream. An address must be re-entered after a service restart.</p>
      </div><Camera size={19} /></div>
      <fieldset disabled={busy} className="grid gap-3 text-sm font-semibold sm:grid-cols-2 xl:grid-cols-4">
        <label>Camera name<input className={input} name="name" required maxLength={60} placeholder="North entrance" /></label>
        <label>Input<select className={input} value={kind} onChange={e => setKind(e.target.value as CameraKind)}>
          {Object.entries(kinds).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
        {kind === 'webcam' ? <label>Device index<input className={input} required name="device" type="number" min="0" max="32" defaultValue="0" /></label>
          : <StreamAddress key={kind} kind={kind} />}
        <label>Full-view capacity · Optional<input className={input} type="number" min="1" name="capacity" placeholder="People" /></label>
      </fieldset>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button disabled={busy} className="button button-primary"><Plus size={16} /> Add camera</button>
        <p className="text-xs text-slate-600">Connect after adding. Set a capacity or draw zones on a connected feed to enable risk scoring.</p>
      </div>
      {error && <p className="notice notice-error mt-3" role="alert">{error}</p>}
    </form>
  );
}

function RecentActivity({ id }: { id: string }) {
  const [history, setHistory] = useState<CameraHistory>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const result = await cameraRequest<CameraHistory>('/' + id + '/history');
        if (active) { setHistory(result); setFailed(false); }
      } catch { if (active) setFailed(true); }
      if (active) timer = setTimeout(load, 5000);
    }
    void load();
    return () => { active = false; clearTimeout(timer); };
  }, [id]);
  if (failed || !history) return <p className="notice">{failed ? 'Camera history unavailable.' : 'Loading history…'}</p>;
  return <div className="mt-3 space-y-3">
    <h3>Recent alerts</h3>
    {!history.alerts.length && <p className="notice">No saved alerts.</p>}
    <ul className="alert-list max-h-56 overflow-y-auto">
      {history.alerts.map(event => <li key={event.captured_at} className="flex-wrap">
        <strong>{event.level} · {time(event.captured_at)}</strong><AlertDetails event={event} />
      </li>)}
    </ul>
    <h3>Latest measurements</h3>
    {!history.samples.length ? <p className="notice">No saved measurements.</p> :
      <div className="table-scroll max-h-56"><table className="zone-table">
        <thead><tr><th>Captured</th><th>People</th><th>Risk</th></tr></thead>
        <tbody>{history.samples.map(row => <tr key={row.captured_at}><td>{time(row.captured_at)}</td>
          <td>{row.people_count}</td><td>{row.risk.score?.toFixed(1)} {row.risk.classification}</td></tr>)}</tbody>
      </table></div>}
  </div>;
}

function CameraCard({ camera, refresh }: { camera: LiveCamera; refresh: () => void }) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState<{ name: string; zones: Zone[]; snapshot?: string }>();
  const [drawing, setDrawing] = useState(false);
  const [history, setHistory] = useState(false);
  const reading = camera.reading;
  const image = reading && 'data:image/jpeg;base64,' + reading.preview;
  const risk = reading?.risk;
  const alert = reading?.active_alert;

  async function change(action: string, body = {}) {
    setBusy(true);
    setError('');
    try {
      await cameraRequest('/' + camera.id + action, action ? 'POST' : 'PUT', body);
      setDraft(undefined);
      setDrawing(false);
      refresh();
    } catch (err) { setError(explain(err)); }
    finally { setBusy(false); }
  }

  return (
    <section className="panel space-y-3">
      <div className="panel-header flex-wrap">
        <div className="min-w-0 break-words"><h2>{camera.name}</h2>
          <p>{kinds[camera.kind]}{camera.device != null && ' · ' + camera.device}</p></div>
        <span className={'tag capitalize ' + (reading ? 'risk-low' : camera.connected ? 'risk-medium' : '')}>{camera.status}</span>
      </div>
      <form className="form-grid" onSubmit={e => {
        e.preventDefault();
        const url = new FormData(e.currentTarget).get('url');
        void change(camera.connected ? '/disconnect' : '/connect', url ? { url } : {});
      }}>
        {!camera.connected && camera.kind !== 'webcam' && <StreamAddress kind={camera.kind} required={!camera.configured} />}
        <div className="flex flex-wrap gap-2">
          <button disabled={busy} className={camera.connected ? 'button' : 'button button-primary'}>
            {camera.connected ? 'Disconnect' : 'Connect'}
          </button>
          <button type="button" className="button" disabled={busy || !!draft}
            onClick={() => setDraft({ name: camera.name, zones: camera.zones, snapshot: image || undefined })}>Edit camera</button>
        </div>
      </form>
      {error && <p className="notice notice-error" role="alert">{error}</p>}
      {draft && <div className="form-grid">
        <label>Camera name<input className={input} value={draft.name} maxLength={60}
          onChange={e => setDraft({ ...draft, name: e.target.value })} /></label>
        {draft.snapshot ? <ZoneEditor snapshot={draft.snapshot} zones={draft.zones} locked={busy}
          onEditing={setDrawing} onChange={zones => setDraft({ ...draft, zones })} /> :
          <p className="notice">Connect and reopen the editor to draw zones.</p>}
        <div className="flex flex-wrap gap-2">
          <button className="button button-primary" disabled={busy || drawing || !draft.name.trim()}
            onClick={() => change('', { name: draft.name, zones: draft.zones })}>Apply changes</button>
          <button className="button" onClick={() => { setDraft(undefined); setDrawing(false); }}>Cancel</button>
        </div>
      </div>}
      {image && reading ? (
        <>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img className="analysis-media" alt={'Live annotated view of ' + camera.name} src={image} />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <strong className="text-xl">{reading.people_count} people</strong>
            <span className={risk?.score == null ? 'tag' : 'risk-badge risk-' + risk.classification.toLowerCase()}>
              {risk?.score == null ? 'Risk unavailable' : risk.classification + ' · ' + risk.score.toFixed(1) + '/100'}
            </span>
          </div>
          <p className="text-xs text-slate-600">Captured {time(reading.captured_at)}</p>
          {alert && <div role="alert" className={'rounded-lg p-3 text-sm ' + (alert.level === 'CRITICAL' ? 'risk-high' : 'risk-medium')}>
            <strong>{alert.level} · {time(alert.captured_at)}</strong><AlertDetails event={alert} />
          </div>}
          {reading.zones.length ? <ZoneReadings rows={reading.zones} /> :
            <p className="notice">No capacity configured. Edit camera to add a zone.</p>}
          {risk?.score == null && <p className="notice">Risk alerts paused until all six measurements are available.</p>}
          <details><summary className="cursor-pointer text-sm font-semibold">Risk and crowd parameters</summary>
            <RiskPanel risk={risk} /><AnalyticsPanel metrics={reading.analytics} />
          </details>
        </>
      ) : <div className="media-empty justify-items-center gap-2 rounded-lg bg-slate-50 p-3" role="status">
        <CameraOff size={22} />{camera.message || (camera.connected ? 'Waiting for annotated frames…' : 'Camera offline')}
      </div>}
      <button className="text-link" aria-expanded={history} onClick={() => setHistory(!history)}>
        {history ? 'Hide camera history' : 'View camera history'}
      </button>
      {history && <RecentActivity id={camera.id} />}
    </section>
  );
}

export default function LivePage() {
  const [cameras, setCameras] = useState<LiveCamera[]>();
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const refresh = () => setRevision(value => value + 1);
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      let delay = 2500;
      try {
        const rows = await cameraRequest<LiveCamera[]>();
        if (!active) return;
        setCameras(rows);
        setError('');
        if (rows.some(c => c.connected)) delay = 300;
      } catch (err) {
        if (!active) return;
        setError(explain(err));
        setCameras(undefined);
      }
      timer = setTimeout(poll, delay);
    }
    void poll();
    return () => { active = false; clearTimeout(timer); };
  }, [revision]);

  return <WorkspaceShell live>
    <section className="page-intro"><div><h1>Live CCTV Monitoring</h1>
      <p>Counts are separate for each view. Overlapping cameras may see the same person.</p>
      <p>Connected cameras keep monitoring until you disconnect them or stop the backend.</p>
    </div></section>
    <AddCamera refresh={refresh} />
    {error ? <p role="alert" className="notice notice-error">Camera service unavailable. {error} Retrying…</p> :
      !cameras ? <p className="notice" role="status">Loading cameras…</p> :
      !cameras.length ? <p className="panel media-empty">Add a camera to begin monitoring.</p> :
      <div className="grid min-w-0 items-start gap-4 xl:grid-cols-2">{cameras.map(camera =>
        <CameraCard key={camera.id} camera={camera} refresh={refresh} />)}</div>}
  </WorkspaceShell>;
}
