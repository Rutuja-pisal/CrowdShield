'use client';

import { useEffect, useState } from 'react';
import { History } from 'lucide-react';
import { getJobStatus, listAnalyses, type AnalysisResult, type SavedAnalysis } from '@/lib/api';

const pageSize = 8;

export function AnalysisHistory({ selected, onOpen }: {
  selected?: string;
  onOpen: (result: AnalysisResult) => void;
}) {
  const [offset, setOffset] = useState(0);
  const [date, setDate] = useState('');
  const [risk, setRisk] = useState('');
  const [retry, setRetry] = useState(0);
  const [loading, setLoading] = useState(true);
  const [rows, setRows] = useState<SavedAnalysis[]>([]);
  const [opening, setOpening] = useState('');
  const [error, setError] = useState('');
  useEffect(() => {
    const request = new AbortController();
    setError('');
    setRows([]);
    setLoading(true);
    listAnalyses(offset, pageSize + 1, request.signal, date, risk).then(data => {
      if (!request.signal.aborted) setRows(data);
    }).catch(() => {
      if (!request.signal.aborted) setError('Recording history is unavailable.');
    }).finally(() => { if (!request.signal.aborted) setLoading(false); });
    return () => request.abort();
  }, [offset, date, risk, retry]);

  useEffect(() => {
    if (!opening) return;
    const request = new AbortController();
    getJobStatus(opening, request.signal).then(saved => {
      if (request.signal.aborted) return;
      if (saved.status !== 'done') throw new Error();
      setOpening('');
      onOpen(saved);
    }).catch(() => {
      if (!request.signal.aborted) {
        setError('Could not open this recording.');
        setOpening('');
      }
    });
    return () => request.abort();
  }, [opening, onOpen]);

  return (
    <section className="panel" id="history">
      <div className="panel-header"><h2>Historical Analytics</h2><History size={18} className="panel-icon" /></div>
      <fieldset className="mb-3 flex flex-wrap items-end gap-3 text-xs" disabled={!!opening}>
        <label>Analysis date
          <input type="date" className="mt-1 block rounded-lg border p-2" value={date}
            onChange={e => { setDate(e.target.value); setOffset(0); }} />
        </label>
        <label>Final risk level
          <select className="mt-1 block rounded-lg border bg-white p-2" value={risk}
            onChange={e => { setRisk(e.target.value); setOffset(0); }}>
            <option value="">All levels</option>
            {['LOW', 'MEDIUM', 'HIGH', 'UNAVAILABLE'].map(level => <option key={level}>{level}</option>)}
          </select>
        </label>
        {(date || risk) && <button className="text-link" onClick={() => { setDate(''); setRisk(''); setOffset(0); }}>Clear filters</button>}
      </fieldset>
      {error && <p role="alert" className="notice">{error} {!rows.length && <button className="text-link" onClick={() => setRetry(retry + 1)}>Retry</button>}</p>}
      {loading && <p role="status" className="notice">Loading recordings…</p>}
      {!loading && !error && !rows.length && <p className="notice">{date || risk ? 'No matching recordings.' : 'No completed recordings.'}</p>}
      {rows.slice(0, pageSize).map(row => (
        <button key={row.job_id} type="button" className="block w-full border-b py-2 text-left text-sm hover:text-blue-700"
          disabled={!!opening || selected === row.job_id} onClick={() => { setError(''); setOpening(row.job_id); }}>
          <strong className="block truncate">{row.filename}</strong>
          <span className={'risk-badge mr-2 risk-' + row.risk_level.toLowerCase()}>{row.risk_level}</span>
          <span className="text-xs text-slate-600">{new Date(row.created_at * 1000).toLocaleString()}
            {selected === row.job_id ? ' · Open' : opening === row.job_id ? ' · Loading…' : ''}</span>
        </button>
      ))}
      <div className="mt-2 flex justify-between">
        {offset > 0 && <button className="text-link" disabled={!!opening || loading} onClick={() => setOffset(offset - pageSize)}>Newer</button>}
        {rows.length > pageSize && <button className="text-link" disabled={!!opening || loading} onClick={() => setOffset(offset + pageSize)}>Older</button>}
      </div>
    </section>
  );
}
