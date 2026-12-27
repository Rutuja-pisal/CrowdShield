"""Recorded-video risk estimates. Defaults are provisional, not validated safety limits."""
from math import expm1, fsum, isclose, isfinite

WEIGHTS = dict(density=.25, occupancy=.15, growth=.15, speed=.10, direction=.15, congestion=.20)
# Linear ramps from zero to maximum severity, in native measurement units.
THRESHOLDS = {
    "density": (.5, 4.),           # people/m²
    "pixel_density": (10., 100.),  # people/megapixel, camera dependent
    "occupancy": (50., 100.),      # maximum zone percentage
    "growth": (0., 2.),            # people/second over five seconds
    "speed": (0., .5),             # fraction of measured tracks
    "direction": (0., .5),         # fraction of measured tracks
    "congestion": (0., 1.),        # existing sustained congestion flag
}
CSV_FIELDS = ("risk_score", "risk_class", "risk_basis", *(f"risk_{k}_points" for k in WEIGHTS))


def number(value):
    return type(value) in (int, float) and isfinite(value)


def normalize(value, bounds):
    if not number(value):
        return None
    low, high = bounds
    return min(1., max(0., (value - low) / (high - low)))


def classify(score, boundaries=(30., 70.)):
    if not number(score) or not 0 <= score <= 100:
        return "UNAVAILABLE"
    return "LOW" if score < boundaries[0] else "MEDIUM" if score < boundaries[1] else "HIGH"


def measurements(metrics, zones):
    samples = metrics.get("speed_samples")

    def fraction(*names):
        groups = [metrics.get(k) for k in names]
        if type(samples) is not int or samples <= 0 or any(not isinstance(g, list) for g in groups):
            return None
        count = len(set().union(*groups))
        return count / samples if count <= samples else None

    occupancies = [zone.get("occupancy_pct") for zone in zones]
    congestion = metrics.get("congested")
    density = metrics.get("density")
    return dict(
        density=density if number(density) and density >= 0 else None,
        occupancy=max(occupancies) if occupancies and all(number(v) and v >= 0 for v in occupancies) else None,
        growth=metrics.get("growth_per_sec"),
        speed=fraction("slow_ids", "fast_ids"),
        direction=fraction("opposing_ids") if type(samples) is int and samples >= 2 else None,
        congestion=int(congestion) if isinstance(congestion, bool) else None,
    )


class RiskEngine:
    """Instantiate once per recording. Smooth each weighted contribution in video time."""

    def __init__(self, weights=None, thresholds=None, boundaries=(30., 70.), smoothing_seconds=1.5):
        self.weights = dict(WEIGHTS if weights is None else weights)
        self.thresholds = {**THRESHOLDS, **(thresholds or {})}
        self.boundaries = tuple(boundaries)
        self.tau = smoothing_seconds
        if (self.weights.keys() != WEIGHTS.keys()
                or not all(number(v) and v >= 0 for v in self.weights.values())
                or not isclose(fsum(self.weights.values()), 1, rel_tol=0, abs_tol=1e-12)):
            raise ValueError("Provide six nonnegative weights summing to one.")
        if self.thresholds.keys() != THRESHOLDS.keys() or any(
            len(pair) != 2 or not all(map(number, pair)) or pair[0] >= pair[1]
            for pair in self.thresholds.values()
        ):
            raise ValueError("Each threshold requires two increasing finite values.")
        if len(boundaries) != 2 or not 0 < boundaries[0] < boundaries[1] <= 100:
            raise ValueError("Invalid classification boundaries.")
        if not number(self.tau) or self.tau < 0:
            raise ValueError("Smoothing time must be finite and nonnegative.")
        self.previous = self.time = self.basis = None

    def update(self, seconds, metrics, zones=()):
        unit = metrics.get("density_unit")
        basis = {"people/m²": "calibrated", "people/MP": "pixel estimate"}.get(unit)
        values = measurements(metrics, zones)
        if not basis:
            values["density"] = None
        points = {}
        for key, value in values.items():
            ramp = "pixel_density" if key == "density" and basis == "pixel estimate" else key
            severity = normalize(value, self.thresholds[ramp])
            points[key] = None if severity is None else 100 * self.weights[key] * severity

        score = None
        if None in points.values() or not number(seconds):
            # Never carry a classification through a measurement gap.
            self.previous = self.time = self.basis = None
        else:
            if self.previous and self.basis == basis and seconds > self.time and self.tau:
                alpha = -expm1(-(seconds - self.time) / self.tau)
                points = {k: self.previous[k] + alpha * (v - self.previous[k]) for k, v in points.items()}
            self.previous, self.time, self.basis = points, seconds, basis
            score = min(100., max(0., fsum(points.values())))
        return dict(score=score, classification=classify(score, self.boundaries),
                    basis=basis, contributions=points)


def risk_csv(result):
    return {"risk_score": result["score"], "risk_class": result["classification"],
            "risk_basis": result["basis"],
            **{f"risk_{k}_points": v for k, v in result["contributions"].items()}}
