'use client';

import { useEffect, useRef, useState, type PointerEvent } from 'react';
import type { Zone, ZoneReading } from '@/lib/api';

const colors = ['#22d3ee', '#fbbf24', '#a78bfa', '#34d399', '#fb7185'];

function newZone(saved: Zone[]): Zone {
  const names = new Set(saved.map(zone => zone.name.toLowerCase()));
  let n = saved.length + 1;
  while (names.has('zone ' + n)) n++;
  return { name: 'Zone ' + n, capacity: 10, points: [] };
}

export function ZoneReadings({ rows, final }: { rows?: ZoneReading[]; final?: boolean }) {
  if (!rows?.length && !final) return null;
  return (
    <section className="panel" id={final ? "zones" : undefined}>
      <div className="panel-header"><div><h2>Zone Monitoring</h2>
        <p>People / capacity · Occupancy{final && ' · Final frame'}</p></div></div>
      {!rows?.length && <p className="notice">No zone readings. Define zones and capacities before analysis.</p>}
      {rows?.map(row => (
        <div key={row.name} className="flex flex-wrap items-center gap-3 border-b py-3 text-sm last:border-0">
          <strong className="mr-auto break-all">{row.name}</strong>
          <span>{row.people_count} / {row.capacity} people</span>
          <strong className="text-blue-700">{row.occupancy_pct}%</strong>
        </div>
      ))}
    </section>
  );
}

type Props = {
  file?: File;
  snapshot?: string;
  zones: Zone[];
  onChange: (zones: Zone[]) => void;
  onEditing: (editing: boolean) => void;
  locked: boolean;
};

export function ZoneEditor({ file, snapshot, zones, onChange, onEditing, locked }: Props) {
  const video = useRef<HTMLVideoElement>(null);
  const drag = useRef<number | null>(null);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const [index, setIndex] = useState(-1);
  const [draft, setDraft] = useState<Zone | null>(null);

  useEffect(() => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    if (video.current) video.current.src = url;
    return () => URL.revokeObjectURL(url);
  }, [file]);

  function edit(i: number) {
    video.current?.pause();
    setIndex(i);
    setDraft(zones[i] ?? newZone(zones));
    onEditing(true);
  }

  function close() {
    drag.current = null;
    setDraft(null);
    setIndex(-1);
    onEditing(false);
  }

  function point(event: PointerEvent<SVGSVGElement>): [number, number] {
    const rect = event.currentTarget.getBoundingClientRect();
    const clamp = (v: number) => Math.max(0, Math.min(1, v));
    return [clamp((event.clientX - rect.left) / rect.width), clamp((event.clientY - rect.top) / rect.height)];
  }

  const invalid = draft && (!draft.name.trim() || !Number.isSafeInteger(draft.capacity) || draft.capacity < 1 ||
    zones.some((z, i) => i !== index && z.name.toLowerCase() === draft.name.trim().toLowerCase()));
  const shapes = [...zones];
  if (draft) shapes[index] = draft;

  function save(addAnother: boolean) {
    if (!draft || invalid || draft.points.length < 3) return;
    const saved = [...zones];
    saved[index] = { ...draft, name: draft.name.trim() };
    onChange(saved);
    if (!addAnother) return close();
    drag.current = null;
    setIndex(saved.length);
    setDraft(newZone(saved));
  }

  return (
    <fieldset disabled={locked} className="my-4 space-y-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3>Occupancy zones <span className="font-normal text-slate-500" aria-live="polite">· {zones.length ? zones.length + ' saved' : 'Optional'}</span></h3>
        {!draft && !zones.length && <button className="button" type="button" disabled={!ready || failed} onClick={() => edit(0)}>Add zone</button>}
      </div>
      <div className="relative overflow-hidden rounded-lg bg-slate-950">
        {snapshot ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img className="block w-full" src={snapshot} alt="Camera snapshot for zone editing"
            onLoad={() => setReady(true)} onError={() => setFailed(true)} />
        ) : <video ref={video} controls={!draft} playsInline muted preload="auto" aria-label="Recording preview"
          className="block w-full" onLoadedData={() => setReady(true)} onError={() => setFailed(true)} />}
        <svg className="absolute inset-0 h-full w-full" aria-label="Zone outlines"
          style={{ pointerEvents: draft ? 'auto' : 'none', touchAction: 'none', cursor: 'crosshair' }}
          onPointerDown={event => {
            if (!draft || !event.isPrimary || event.button !== 0) return;
            const handle = (event.target as SVGElement).getAttribute('data-vertex');
            if (handle === null) {
              setDraft({ ...draft, points: [...draft.points, point(event)] });
            } else {
              drag.current = Number(handle);
              event.currentTarget.setPointerCapture(event.pointerId);
            }
          }}
          onPointerMove={event => {
            if (!draft || drag.current === null || !event.isPrimary) return;
            const points = [...draft.points];
            points[drag.current] = point(event);
            setDraft({ ...draft, points });
          }}
          onLostPointerCapture={() => { drag.current = null; }}>
          {shapes.map((zone, i) => (
            <g key={i}>
              <svg width="100%" height="100%" viewBox="0 0 1000 1000" preserveAspectRatio="none"><polygon points={zone.points.map(([x,y]) => x * 1000 + ',' + y * 1000).join(' ')}
                fill={colors[i % colors.length]} fillOpacity=".14" stroke={colors[i % colors.length]} strokeWidth="2"
                vectorEffect="non-scaling-stroke" /></svg>
              {zone.points.length > 0 && <text x={zone.points[0][0]*100 + '%'} y={zone.points[0][1]*100 + '%'}
                dx="8" dy="-7" fill="white" stroke="black" strokeWidth="3" paintOrder="stroke">{zone.name}</text>}
            </g>
          ))}
          {draft?.points.map(([x,y], i) => <circle key={i} data-vertex={i} cx={x*100 + '%'} cy={y*100 + '%'}
            r="7" fill="white" stroke="#2563eb" strokeWidth="3" style={{ cursor: 'grab' }} />)}
        </svg>
      </div>
      {failed && <p className="notice">This browser cannot preview this recording. Full-frame analysis is still available.</p>}
      {draft ? (
        <>
          <p className="text-slate-600">Click the preview to add at least three corners. Drag a corner to adjust it.</p>
          <div className="flex flex-wrap gap-3">
            <label className="flex-1">Zone name
              <input className="mt-1 block w-full rounded-lg border p-2" maxLength={40} value={draft.name}
                onChange={e => setDraft({ ...draft, name: e.target.value })} />
            </label>
            <label>Capacity
              <input type="number" min="1" step="1" className="mt-1 block w-28 rounded-lg border p-2" value={draft.capacity || ''}
                onChange={e => setDraft({ ...draft, capacity: e.target.valueAsNumber || 0 })} />
            </label>
          </div>
          {invalid && <p role="alert">Enter a unique name and a positive whole-number capacity.</p>}
          <div className="flex flex-wrap gap-2">
            <button className="button button-primary" type="button" disabled={!!invalid || draft.points.length < 3}
              onClick={() => save(false)}>Save zone</button>
            <button className="button" type="button" disabled={!!invalid || draft.points.length < 3}
              onClick={() => save(true)}>Save &amp; add another zone</button>
            <button className="button" type="button" disabled={!draft.points.length}
              onClick={() => setDraft({ ...draft, points: draft.points.slice(0,-1) })}>Undo point</button>
            <button className="button" type="button" onClick={close}>Cancel</button>
          </div>
        </>
      ) : zones.map((z, i) => (
        <div key={z.name} className="flex flex-wrap items-center gap-3">
          <span className="h-3 w-3 rounded-full" style={{ backgroundColor: colors[i % colors.length] }} aria-hidden="true" />
          <span className="mr-auto break-all">{z.name} · Capacity {z.capacity}</span>
          <button className="text-link" type="button" onClick={() => edit(i)}>Edit</button>
          <button className="text-link" type="button" onClick={() => onChange(zones.filter((_, j) => i !== j))}>Delete</button>
        </div>
      ))}
      {!draft && zones.length > 0 && (
        <button className="button" type="button" disabled={!ready || failed} onClick={() => edit(zones.length)}>
          + Add another zone
        </button>
      )}
    </fieldset>
  );
}

