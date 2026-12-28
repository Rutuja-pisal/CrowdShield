'use client';

import { useState } from 'react';
import { Download } from 'lucide-react';
import { detectionModes, getPreviewUrl, type AnalysisResult, type CrowdCounts } from '@/lib/api';
import { ZoneReadings } from './ZoneEditor';
import { AlertBanner } from './AlertBanner';
import { AnalyticsPanel } from './AnalyticsPanel';
import { LiveChart } from './LiveChart';
import { RiskPanel } from './RiskPanel';
import { StatsPanel } from './StatsPanel';

export function crowdMetrics(counts: CrowdCounts) {
  return [
    ['Current people count', counts.people_count],
    ['Peak crowd count', counts.peak_people_count],
    ['Average crowd count', counts.average_people_count.toFixed(2)],
    ['Unique people tracked', counts.unique_people_tracked],
  ] as const;
}

function VideoResult({ src, jobId }: { src?: string; jobId: string }) {
  const [fallback, setFallback] = useState(false);
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);
  return (
    <section className="panel" id="video">
      <div className="panel-header">
        <div><h2>Annotated video</h2><p>Person bounding boxes and ByteTrack IDs</p></div>
      </div>
      {!src || failed ? (
        <p className="notice">{src ? 'Preview unavailable. Download the MP4 in Reports.' : 'Annotated video unavailable.'}</p>
      ) : (
        <>
          {!loaded && <p className="notice mb-2" role="status">{fallback ? 'Preparing browser preview…' : 'Loading video…'}</p>}
          <video className="analysis-media" src={fallback ? getPreviewUrl(jobId) : src} controls playsInline preload="metadata"
            aria-label="Annotated crowd analysis video" onLoadedMetadata={() => setLoaded(true)}
            onError={() => { setLoaded(false); if (fallback) setFailed(true); else setFallback(true); }} />
        </>
      )}
    </section>
  );
}

export function AnalysisResults({ result, overview = false }: { result: AnalysisResult; overview?: boolean }) {
  const [imageFailed, setImageFailed] = useState(false);
  const metrics = result.frame_data?.analytics;
  const { stats, job_id: jobId } = result;
  const exports = [
    { name: 'Annotated video (MP4)', url: result.annotated_video_url && result.annotated_video_url + '?attachment=true' },
    { name: 'All results (ZIP)', url: result.zip_url },
    { name: 'Frame statistics CSV', url: result.frame_stats_url },
    { name: 'Zone statistics CSV', url: result.zone_stats_url },
    { name: 'Alert log CSV', url: result.alerts_url },
  ].filter(file => file.url);

  return (
    <div className="analysis-stack" aria-label="Analysis results">
      {!overview && <section className="panel">
        <div className="panel-header flex-wrap">
          <div><h2>Analysis complete</h2>
            {stats?.detection_mode && <p>{detectionModes[stats.detection_mode]}</p>}<p>{stats?.total_frames ?? result.total_frames} frames{stats && ` · ${stats.duration_sec.toFixed(1)} s · ${stats.resolution}`}</p></div>
          <a className="button button-primary" href="#reports"><Download size={15} /> Reports</a>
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
      </section>}
      <div className={overview ? 'details-grid' : 'analysis-stack'}>
        <LiveChart jobId={jobId} frameStatsUrl={result.frame_stats_url} />
        <RiskPanel risk={result.frame_data?.risk} final />
        <VideoResult src={result.annotated_video_url} jobId={jobId} />
        <section className="panel" id="density">
          <div className="panel-header flex-wrap">
            <div><h2>Crowd Density</h2>
              <p>{metrics ? Number(metrics.density.toPrecision(4)) + ' ' + metrics.density_unit + ' · Final frame' : 'Density unavailable'}</p>
            </div>
            {result.heatmap_url && !imageFailed &&
              <a className="text-link" href={result.heatmap_url} target="_blank" rel="noreferrer">Open PNG <Download size={14} /></a>}
          </div>
          {result.heatmap_url && !imageFailed ? (
            <>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img className="analysis-media" src={result.heatmap_url} onError={() => setImageFailed(true)}
                alt="Heatmap of person detections across the recording" />
              <p className="mt-2 text-xs text-slate-600">Warmer colors indicate more frequent detections across the recording.</p>
            </>
          ) : <p className="notice">{stats?.peak_people_count === 0 ? 'No people detected.' : 'Heatmap unavailable.'}</p>}
        </section>
        <ZoneReadings rows={result.frame_data?.zones} final />
        <AlertBanner result={result} />
      </div>
      <AnalyticsPanel metrics={metrics} final />
      <section className="panel" id="reports">
        <div className="panel-header"><h2>Reports</h2></div>
        {!result.annotated_video_url && <p className="notice mb-2">Annotated MP4 unavailable.</p>}
        {!result.frame_stats_url && <p className="notice mb-2">Frame statistics CSV unavailable.</p>}
        <div className="flex flex-wrap gap-2">{exports.map(file =>
          <a key={file.name} className="button" href={file.url} download><Download size={14} /> {file.name}</a>)}</div>
      </section>
    </div>
  );
}
