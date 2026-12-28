// Run with node --experimental-strip-types --test dashboard.test.mjs (Node 22+).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { cameraRequest, uploadVideo, getSamples, listAnalyses, getJobStatus } from './lib/api.ts';
import { timelineRow } from './lib/timeline.ts';

test('chart keeps zero readings, falling growth and over-capacity zones', () => {
  const point = timelineRow({
    video_time_sec: 8, people_count: 3, risk: { score: 0 },
    zones: [{ occupancy_pct: 25 }, { occupancy_pct: 150 }],
    analytics: { density: 1.5, growth_per_sec: -1, mean_speed: 0, speed_samples: 3,
      slow_ids: [1], fast_ids: [2], opposing_ids: [], congested: false },
  });
  assert.deepEqual(point, { video_time_sec: 8, people_count: 3, risk_score: 0, density: 1.5,
    occupancy: 150, growth: -1, speed: 0, anomalies: 2, direction: 0, congestion: 0 });
});

test('insufficient observations stay gaps', () => {
  const point = timelineRow({ video_time_sec: 0, people_count: 0, risk: { score: null }, zones: [],
    analytics: { density: 0, growth_per_sec: null, mean_speed: null, speed_samples: 0,
      slow_ids: null, fast_ids: null, opposing_ids: null, congested: null } });
  for (const key of ['risk_score', 'growth', 'speed', 'occupancy', 'anomalies', 'direction', 'congestion'])
    assert.equal(point[key], null);
});

test('history requests local midnight through next midnight with risk and pagination', async t => {
  const signal = new AbortController().signal;
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(options.signal, signal);
    const params = new URL(url).searchParams;
    assert.deepEqual(Object.fromEntries(params), {
      offset: '8', limit: '9', start: String(new Date(2026, 2, 8).getTime() / 1000),
      end: String(new Date(2026, 2, 9).getTime() / 1000), risk: 'HIGH',
    });
    return Response.json([]);
  });
  assert.deepEqual(await listAnalyses(8, 9, signal, '2026-03-08', 'HIGH'), []);
});

test('timeline loads remaining pages including last sample', async t => {
  const samples = Array.from({ length: 1001 }, (_, i) => ({ video_time_sec: i }));
  t.mock.method(globalThis, 'fetch', async url => {
    const { pathname, searchParams } = new URL(url);
    assert.equal(pathname, '/api/analyses/abc/analytics');
    const start = Number(searchParams.get('offset'));
    assert.ok(start === 0 || start === 1000);
    return Response.json({ samples: samples.slice(start, start + Number(searchParams.get('limit'))) });
  });
  assert.deepEqual(await getSamples('abc', new AbortController().signal), samples);
});

test('API errors are distinct from empty results', async t => {
  t.mock.method(globalThis, 'fetch', async () => new Response(null, { status: 503 }));
  const signal = new AbortController().signal;
  await assert.rejects(getSamples('abc', signal), /analytics/);
  await assert.rejects(listAnalyses(0, 1, signal), /history/);
  await assert.rejects(getJobStatus('abc', signal), /status/);
});

test('upload defaults to standard and forwards dense mode with zones', async t => {
  const requests = [];
  t.mock.method(globalThis, 'fetch', async (_, options) => {
    requests.push(JSON.parse(options.body.get('config')));
    return Response.json({ job_id: 'ok' });
  });
  const file = new File(['test'], 'clip.mp4');
  const zones = [{ name: 'Gate', capacity: 20, points: [[0, 0], [1, 0], [1, 1]] }];
  await uploadVideo(file);
  await uploadVideo(file, { detection_mode: 'dense', confidence: .2, zones });
  assert.equal(requests[0].detection_mode, 'standard');
  assert.equal(requests[1].detection_mode, 'dense');
  assert.equal(requests[1].confidence, .2);
  assert.deepEqual(requests[1].zones, zones);
});

test('camera controls send addresses in request bodies and disable caching', async t => {
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(new URL(url).pathname, '/api/cameras/abc/connect');
    assert.equal(new URL(url).search, '');
    assert.equal(options.cache, 'no-store');
    assert.equal(options.headers['X-CrowdShield'], 'live');
    assert.equal(options.method, 'POST');
    assert.equal(JSON.parse(options.body).url, 'rtsp://camera.invalid/path');
    return Response.json({ ok: true });
  });
  await cameraRequest('/abc/connect', 'POST', { url: 'rtsp://camera.invalid/path' });
});

test('camera service errors never produce a count', async t => {
  t.mock.method(globalThis, 'fetch', async () => Response.json({ detail: 'Camera unavailable' }, { status: 503 }));
  await assert.rejects(cameraRequest(), /Camera unavailable/);
});
