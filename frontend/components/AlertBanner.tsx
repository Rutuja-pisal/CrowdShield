import { Bell } from 'lucide-react';
import type { AnalysisResult } from '@/lib/api';

type Event = NonNullable<AnalysisResult['alerts']>[number];

export function AlertDetails({ event }: { event: Event }) {
  if (event.risk_score == null) {
    return <div><h3>Crowd threshold reached</h3><p>{event.value} people · threshold {event.threshold}</p></div>;
  }
  return (
    <div className="min-w-0 break-words">
      <h3>{event.severity} · {event.risk_score.toFixed(2)}/100 · {event.basis}</h3>
      {event.zone && <p>Highest occupancy · {event.zone}</p>}
      <p>Points · {event.contributions}</p>
    </div>
  );
}

export function AlertBanner({ result, processing = false }: { result: AnalysisResult; processing?: boolean }) {
  const events = result.alerts ?? [];
  const active = processing && result.active_alert;
  const missing = result.frame_data?.risk?.classification === 'UNAVAILABLE';
  return (
    <section className="panel" id="alerts">
      {active && (
        <div role="alert" className={'mb-3 rounded-lg p-3 text-sm ' + (active.level === 'CRITICAL' ? 'risk-high' : 'risk-medium')}>
          <strong>Active {active.level} · triggered at {active.video_time_sec.toFixed(2)} s</strong>
          <AlertDetails event={active} />
        </div>
      )}
      {processing && missing && <p className="notice mb-3">Risk unavailable · Notifications paused until all six measurements are available.</p>}
      <div className="panel-header">
        <div><h2>Alert history</h2><p>{result.alerts ? events.length + ' notifications' : 'History unavailable'}
          {result.unavailable_frames != null && ' · ' + result.unavailable_frames + ' frames without a risk measurement'}</p></div>
        <Bell size={18} className="panel-icon" />
      </div>
      {result.alerts && !events.length && <p className="notice">No alerts recorded.</p>}
      {events.length > 0 && (
        <ul className="alert-list mb-0 max-h-64 overflow-y-auto">
          {events.slice().reverse().map((event, index) => (
            <li key={events.length - index}>
              <span className={'risk-badge ' + (event.level === 'CRITICAL' ? 'risk-high' : 'risk-medium')}>{event.level}</span>
              <AlertDetails event={event} />
              <time dateTime={'PT' + event.video_time_sec + 'S'}>{event.video_time_sec.toFixed(2)} s</time>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
