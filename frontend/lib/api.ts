const BACKEND = process.env.NEXT_PUBLIC_BACKEND_URL || 'http://localhost:8000';

export const latestAnalysisKey = 'crowdshield.latestAnalysis';

export type Zone = { name: string; capacity: number; points: [number, number][] };
export type ZoneReading = Omit<Zone, 'points'> & { people_count: number; occupancy_pct: number };
export interface RiskReading {
  score: number | null;
  classification: 'LOW' | 'MEDIUM' | 'HIGH' | 'UNAVAILABLE';
  basis: 'calibrated' | 'pixel estimate' | null;
  contributions: Record<'density' | 'occupancy' | 'growth' | 'speed' | 'direction' | 'congestion', number | null>;
}
export interface CrowdMetrics {
  density: number;
  density_unit: string;
  ground_area_m2: number | null;
  growth_5s: number | null;
  growth_per_sec: number | null;
  mean_speed: number | null;
  speed_unit: string;
  speed_samples: number;
  slow_ids: number[] | null;
  fast_ids: number[] | null;
  opposing_ids: number[] | null;
  congested: boolean | null;
  compression: boolean | null;
  bottleneck: boolean | null;
}

export interface CrowdCounts {
  people_count: number;
  peak_people_count: number;
  average_people_count: number;
  unique_people_tracked: number;
}

export interface AnalysisResult {
  job_id: string;
  status: 'queued' | 'processing' | 'done' | 'error';
  progress: number;
  total_frames: number;
  processed_frames: number;
  fps: number;
  stats?: (CrowdCounts & {
    total_alerts: number;
    duration_sec: number;
    resolution: string;
    source_fps: number;
    total_frames: number;
  }) | null;
  alerts?: Array<{
    timestamp: string;
    video_time_sec: number;
    type: string;
    level: string;
    value?: number;
    threshold?: number;
    severity?: 'HIGH' | 'MEDIUM';
    risk_score?: number;
    zone?: string;
    basis?: string;
    contributions?: string;
  }> | null;
  active_alert?: NonNullable<AnalysisResult['alerts']>[number] | null;
  unavailable_frames?: number;
  frame_stats_url?: string;
  zone_stats_url?: string;
  alerts_url?: string;
  annotated_video_url?: string;
  heatmap_url?: string;
  preview_frame?: string | null;
  frame_data?: (CrowdCounts & { fps: number; zones?: ZoneReading[]; analytics?: CrowdMetrics; risk?: RiskReading }) | null;
  error?: string | null;
}

export async function uploadVideo(
  file: File,
  config: {
    confidence?: number;
    zones?: Zone[];
    calibration?: { width_m: number; depth_m: number };
    cooldown_sec?: number;
    sustained_sec?: number;
    email_enabled?: boolean;
    email_from?: string;
    email_password?: string;
    email_to?: string;
  } = {},
  signal?: AbortSignal,
): Promise<{ job_id: string }> {
  const form = new FormData();
  form.append('video', file);
  form.append('config', JSON.stringify({
    zones: config.zones,
    calibration: config.calibration,
    confidence: config.confidence ?? 0.4,
    cooldown_sec: config.cooldown_sec ?? 30,
    sustained_sec: config.sustained_sec ?? 3,
    email_enabled: config.email_enabled ?? false,
    email_from: config.email_enabled ? config.email_from ?? '' : '',
    email_password: config.email_enabled ? config.email_password ?? '' : '',
    email_to: config.email_enabled ? config.email_to ?? '' : '',
  }));

  const response = await fetch(`${BACKEND}/api/analyze`, { method: 'POST', body: form, signal });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new Error(typeof error?.detail === 'string' ? error.detail : 'Video upload failed.');
  }
  return response.json();
}

export type SavedAnalysis = { job_id: string; filename: string; created_at: number };

export async function listAnalyses(offset: number, limit: number, signal: AbortSignal): Promise<SavedAnalysis[]> {
  const response = await fetch(BACKEND + '/api/analyses?offset=' + offset + '&limit=' + limit,
    { cache: 'no-store', signal });
  if (!response.ok) throw new Error('Could not load recording history.');
  return response.json();
}

export async function getJobStatus(jobId: string): Promise<AnalysisResult> {
  const response = await fetch(`${BACKEND}/api/status/${jobId}`, { cache: 'no-store' });
  if (!response.ok) throw new Error('Failed to fetch job status.');
  return response.json();
}

export function streamJobUpdates(
  jobId: string,
  onUpdate: (data: AnalysisResult) => void,
  onDone: (data: AnalysisResult) => void,
  onError: (error: string) => void,
  onDisconnect: () => void = () => onError('Connection to processing server lost.'),
): () => void {
  const events = new EventSource(`${BACKEND}/api/stream/${jobId}`);
  events.onmessage = event => {
    let data: AnalysisResult;
    try {
      data = JSON.parse(event.data);
    } catch {
      return;
    }
    if (data.status === 'done') {
      events.close();
      onDone(data);
    } else if (data.status === 'error') {
      events.close();
      onError(data.error || 'Processing failed.');
    } else {
      onUpdate(data);
    }
  };
  events.onerror = () => {
    events.close();
    onDisconnect();
  };
  return () => events.close();
}

export async function checkBackendHealth(): Promise<boolean> {
  try {
    const response = await fetch(`${BACKEND}/health`, { signal: AbortSignal.timeout(5000), cache: 'no-store' });
    return response.ok;
  } catch {
    return false;
  }
}

export function getDownloadUrl(jobId: string, file: 'video' | 'heatmap' | 'csv' | 'zip'): string {
  return `${BACKEND}/api/download/${jobId}/${file}`;
}
