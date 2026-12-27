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
  const [rows, setRows] = useState<SavedAnalysis[]>([]);
  const [opening, setOpening] = useState('');
  const [error, setError] = useState('');
  useEffect(() => {
    const request = new AbortController();
    setError('');
    listAnalyses(offset, pageSize + 1, request.signal).then(data => {
      if (!request.signal.aborted) setRows(data);
    }).catch(() => {
      if (!request.signal.aborted) setError('Recording history is unavailable.');
    });
    return () => request.abort();
  }, [offset]);

  useEffect(() => {
    if (!opening) return;
    let active = true;
    getJobStatus(opening).then(saved => {
      if (!active) return;
      if (saved.status !== 'done') throw new Error();
      setOpening('');
      onOpen(saved);
    }).catch(() => {
      if (active) {
        setError('Could not open this recording.');
        setOpening('');
      }
    });
    return () => { active = false; };
  }, [opening, onOpen]);

  return (
    <section className="panel">
      <div className="panel-header"><h2>Previous analyses</h2><History size={18} className="panel-icon" /></div>
      {error && <p className="notice">{error}</p>}
      {!error && !rows.length && <p className="text-sm text-slate-600">Completed recordings will appear here.</p>}
      {rows.slice(0, pageSize).map(row => (
        <button key={row.job_id} type="button" className="block w-full border-b py-2 text-left text-sm hover:text-blue-700"
          disabled={!!opening || selected === row.job_id} onClick={() => { setError(''); setOpening(row.job_id); }}>
          <strong className="block truncate">{row.filename}</strong>
          <span className="text-xs text-slate-600">{new Date(row.created_at * 1000).toLocaleString()}
            {selected === row.job_id ? ' · Open' : opening === row.job_id ? ' · Loading…' : ''}</span>
        </button>
      ))}
      <div className="mt-2 flex justify-between">
        {offset > 0 && <button className="text-link" onClick={() => setOffset(offset - pageSize)}>Newer</button>}
        {rows.length > pageSize && <button className="text-link" onClick={() => setOffset(offset + pageSize)}>Older</button>}
      </div>
    </section>
  );
}
