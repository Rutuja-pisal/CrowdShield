"""Single-pass recorded-video analytics. Positions are detection bottom centers."""
from collections import deque
from math import hypot, isfinite

import numpy as np
from scipy.spatial import cKDTree


FIELDS = (
    "density", "density_unit", "ground_area_m2", "growth_5s", "growth_per_sec",
    "mean_speed", "speed_unit", "speed_samples", "slow_ids", "fast_ids",
    "opposing_ids", "congested", "compression", "bottleneck",
)


def validate_calibration(value):
    if value is None:
        return
    if not isinstance(value, dict) or any(
        type(value.get(k)) not in (int, float) or not 0.001 <= value[k] <= 1e6
        for k in ("width_m", "depth_m")
    ):
        raise ValueError("Provide both ground dimensions in metres, or leave both blank.")


class VideoClock:
    """Elapsed presentation time, falling back to nominal FPS on broken timestamps."""
    def __init__(self, fps):
        self.step = 1 / fps if isfinite(fps) and fps > 0 else 1 / 25
        self.origin = self.last = None

    def read(self, milliseconds):
        raw = milliseconds / 1000
        valid = isfinite(raw) and raw >= 0
        fallback = 0 if self.last is None else self.last + self.step
        if valid and self.origin is None:
            self.origin = raw - fallback
        t = raw - self.origin if valid else fallback
        self.last = fallback if self.last is not None and t <= self.last else t
        return self.last


class CrowdAnalytics:
    """One instance per recording. Thresholds are descriptive heuristics."""
    def __init__(self, width, height, calibration=None, fps=25):
        validate_calibration(calibration)
        self.area = None
        if calibration:
            w, h = calibration["width_m"], calibration["depth_m"]
            self.area = w * h
            self.scale = (w / width, h / height)
            self.slow, self.fast, self.radius = .4, 2.5, 2.
        else:
            self.scale = (1., 1.)
            # Resolution-relative defaults for uncalibrated image motion.
            self.slow, self.fast, self.radius = .01 * height, .12 * height, .12 * height
        self.megapixels = width * height / 1e6
        self.max_gap = max(.5, 1.5 / fps) if fps > 0 else .5
        self.tracks = {}
        self.history = deque()
        self.cluster_since = {}
        self.last = None

    def update(self, t, feet, ids):
        if self.last is not None and (t <= self.last or t - self.last > self.max_gap):
            self.history.clear()
            self.tracks.clear()
            self.cluster_since.clear()
        self.last = t
        n = len(feet)
        positions = np.asarray(feet, dtype=float).reshape(-1, 2) * self.scale
        velocity = np.zeros_like(positions)
        speed = np.full(n, np.nan)
        for key in list(self.tracks):
            if t - self.tracks[key][-1][0] > self.max_gap:
                del self.tracks[key]
        for i, key in enumerate(ids):
            if key is None:
                continue
            path = self.tracks.setdefault(key, deque())
            x, y = positions[i]
            path.append((t, x, y))
            while len(path) > 1 and path[1][0] <= t - 1:
                path.popleft()
            start, x0, y0 = path[0]
            dt = t - start
            if dt >= .5:
                velocity[i] = (x - x0) / dt, (y - y0) / dt
                speed[i] = hypot(*velocity[i])

        known = np.isfinite(speed)
        samples = int(known.sum())
        slow = speed < self.slow
        moving = speed >= self.slow
        conflict = np.zeros(n, dtype=bool)
        spacing = None
        sustained = bottleneck = False
        cluster_start = {}
        if n >= 2:
            # Bounded local comparisons avoid a dense all-pairs matrix.
            distances, nearby = cKDTree(positions).query(positions, k=min(n, 9))
            spacing = float(np.median(distances[:, 1]))
            local = (distances <= self.radius) & (nearby != np.arange(n)[:, None])
            dot = np.einsum("ij,ikj->ik", velocity, velocity[nearby])
            opposite = (local & moving[:, None] & moving[nearby] &
                        (dot <= -.5 * speed[:, None] * speed[nearby]))
            conflict[nearby[opposite]] = True
            conflict |= opposite.any(axis=1)
            # A slow cluster needs at least three slow neighbours within the radius.
            cluster = slow & ((local & slow[nearby]).sum(axis=1) >= 3)
            for i in np.flatnonzero(cluster):
                cluster_start[ids[i]] = self.cluster_since.get(ids[i], t)
                cluster[i] = t - cluster_start[ids[i]] >= 3 - 1e-8
            sustained = bool(cluster.any())
            # Incoming moving neighbours approaching the slow cluster.
            approach = np.einsum("ikj,ikj->ik", positions[:, None] - positions[nearby], velocity[nearby])
            bottleneck = bool((cluster[:, None] & local & moving[nearby] & (approach > 0)).any())

        self.history.append((t, n, spacing))
        while len(self.history) > 1 and self.history[1][0] <= t - 5 + 1e-8:
            self.history.popleft()
        start, prior, old_spacing = self.history[0]
        growth = n - prior if t - start >= 5 - 1e-8 else None
        compression = None
        if growth is not None and n >= 4 and prior >= 4 and old_spacing and spacing is not None:
            compression = growth >= 0 and spacing <= .8 * old_spacing
        self.cluster_since = cluster_start
        congested = None
        if samples >= 4 and growth is not None:
            congested = sustained and growth >= 0

        def selected(mask):
            return [int(ids[i]) for i in np.flatnonzero(mask)] if samples else None

        return dict(
            density=round(n / (self.area or self.megapixels), 6),
            density_unit="people/m²" if self.area else "people/MP",
            ground_area_m2=self.area, growth_5s=growth,
            growth_per_sec=None if growth is None else growth / 5,
            mean_speed=round(float(speed[known].mean()), 3) if samples else None,
            speed_unit="m/s" if self.area else "px/s", speed_samples=samples,
            slow_ids=selected(slow), fast_ids=selected(speed > self.fast),
            opposing_ids=selected(conflict) if samples >= 2 else None,
            congested=congested, compression=compression,
            bottleneck=(congested and bottleneck) if congested is not None else None,
        )


def csv_metrics(metrics):
    return {k: ("|".join(map(str, v)) or "none") if isinstance(v, list) else v for k, v in metrics.items()}
