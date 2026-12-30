"""
Track geometry.

A circuit is authored as a *spine*: an ordered sequence of straights and
constant-radius arcs. Everything else -- the map you see on screen, the
curvature profile the lap-time solver consumes, sector boundaries, corner
apex locations -- is integrated from that spine.

Why not store an outline of x/y coordinates? Because the lap-time model needs
curvature, and differentiating a hand-drawn polyline twice produces noise that
swamps the signal. Authoring in curvature space and integrating *up* to
position is numerically stable and gives an exact, analytic kappa(s).

    Straight:  kappa = 0,      length = L
    Arc:       kappa = 1/R,    length = R * |theta|

Integration (planar, arc-length parameterised):

    dpsi/ds = kappa(s)
    dx/ds   = cos(psi)
    dy/ds   = sin(psi)

Real circuits do not close perfectly under this idealisation -- authored radii
are approximations and elevation is ignored -- so a closure correction spreads
the residual gap smoothly along the lap (see `_apply_closure_correction`).
The correction is a rigid-body-preserving translation field, so it never
changes curvature and therefore never changes the physics.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Literal, Sequence

import numpy as np

SegmentKind = Literal["STRAIGHT", "ARC"]
CornerKind = Literal["SLOW", "MEDIUM", "FAST", "KINK"]


@dataclass(frozen=True)
class SpineSegment:
    """One authored piece of track."""

    kind: SegmentKind
    length_m: float = 0.0  # STRAIGHT only
    radius_m: float = 0.0  # ARC only, always positive
    angle_deg: float = 0.0  # ARC only, signed: positive = left-hand turn
    corner_number: int | None = None
    corner_name: str | None = None
    elevation_change_m: float = 0.0

    @property
    def arc_length_m(self) -> float:
        if self.kind == "STRAIGHT":
            return self.length_m
        return self.radius_m * abs(math.radians(self.angle_deg))

    @property
    def curvature(self) -> float:
        """Signed curvature, 1/m. Positive = turning left."""
        if self.kind == "STRAIGHT" or self.radius_m <= 0.0:
            return 0.0
        return math.copysign(1.0 / self.radius_m, self.angle_deg)


def straight(length_m: float, elevation_change_m: float = 0.0) -> SpineSegment:
    return SpineSegment(
        kind="STRAIGHT", length_m=length_m, elevation_change_m=elevation_change_m
    )


def arc(
    radius_m: float,
    angle_deg: float,
    corner_number: int | None = None,
    corner_name: str | None = None,
    elevation_change_m: float = 0.0,
) -> SpineSegment:
    return SpineSegment(
        kind="ARC",
        radius_m=radius_m,
        angle_deg=angle_deg,
        corner_number=corner_number,
        corner_name=corner_name,
        elevation_change_m=elevation_change_m,
    )


@dataclass(frozen=True)
class Corner:
    """A named corner, resolved to a position along the lap."""

    number: int
    name: str
    entry_distance_m: float
    apex_distance_m: float
    exit_distance_m: float
    radius_m: float
    angle_deg: float
    direction: Literal["LEFT", "RIGHT"]
    kind: CornerKind

    @property
    def length_m(self) -> float:
        return self.exit_distance_m - self.entry_distance_m


@dataclass(frozen=True)
class Zone:
    """A distance-bounded region of the lap (DRS zone, pit lane, sector)."""

    name: str
    start_m: float
    end_m: float
    detection_m: float | None = None  # DRS detection point


@dataclass
class TrackGeometry:
    """
    The integrated circuit: sampled centreline plus everything derived from it.

    All arrays are sampled uniformly in arc length at `sample_spacing_m` and
    share the same length. `distance` is the arc-length coordinate in metres,
    starting at the start/finish line.
    """

    circuit_id: str
    distance_m: np.ndarray  # (N,)
    x_m: np.ndarray  # (N,)
    y_m: np.ndarray  # (N,)
    heading_rad: np.ndarray  # (N,)
    curvature: np.ndarray  # (N,) signed, 1/m
    elevation_m: np.ndarray  # (N,)
    corners: list[Corner]
    sector_boundaries_m: tuple[float, float]
    drs_zones: list[Zone]
    pit_entry_m: float
    pit_exit_m: float
    pit_lane_length_m: float
    sample_spacing_m: float

    @property
    def length_m(self) -> float:
        return float(self.distance_m[-1] + self.sample_spacing_m)

    @property
    def n_samples(self) -> int:
        return int(self.distance_m.size)

    def sector_of(self, distance_m: float | np.ndarray):
        """Sector index (1, 2 or 3) for a distance along the lap."""
        s1, s2 = self.sector_boundaries_m
        return np.where(distance_m < s1, 1, np.where(distance_m < s2, 2, 3))

    def in_drs_zone(self, distance_m: float | np.ndarray) -> np.ndarray:
        d = np.asarray(distance_m, dtype=float)
        mask = np.zeros(d.shape, dtype=bool)
        for zone in self.drs_zones:
            mask |= (d >= zone.start_m) & (d <= zone.end_m)
        return mask

    def position_at(self, distance_m: float) -> tuple[float, float]:
        """Interpolated (x, y) at an arbitrary distance, wrapping the lap."""
        d = float(distance_m) % self.length_m
        x = float(np.interp(d, self.distance_m, self.x_m))
        y = float(np.interp(d, self.distance_m, self.y_m))
        return x, y

    def bounds(self) -> tuple[float, float, float, float]:
        return (
            float(self.x_m.min()),
            float(self.y_m.min()),
            float(self.x_m.max()),
            float(self.y_m.max()),
        )

    def nearest_corner(self, distance_m: float) -> Corner | None:
        if not self.corners:
            return None
        d = float(distance_m) % self.length_m
        return min(self.corners, key=lambda c: abs(c.apex_distance_m - d))


# --------------------------------------------------------------------------
# Integration
# --------------------------------------------------------------------------


def _classify_corner(radius_m: float, angle_deg: float) -> CornerKind:
    """
    Provisional corner taxonomy from geometry alone.

    Used only until a lap has been solved. Radius on its own is a poor
    classifier for a high-downforce car -- a 210 m radius is a slow corner for a
    road car and flat out for this one -- so the loader replaces these labels
    with `classify_by_apex_speed` as soon as the speed profile exists.
    """
    if abs(angle_deg) < 26.0 and radius_m > 200.0:
        return "KINK"
    if radius_m < 85.0:
        return "SLOW"
    if radius_m < 250.0:
        return "MEDIUM"
    return "FAST"


def classify_by_apex_speed(apex_speed_kph: float) -> CornerKind:
    """
    Corner taxonomy from the speed the car actually carries through it.

    This is the classification that means something. What makes a corner slow
    is not its radius but the gear you take it in, and for a car generating
    multiples of its own weight in downforce those two come apart completely:
    a long-radius corner can be flat while a tighter one with less entry speed
    is a genuine braking event.

    Thresholds correspond to the gear the vehicle model selects:
        < 120 km/h   second or third gear, heavy braking event
        < 200 km/h   fourth or fifth, a real corner
        < 280 km/h   sixth or seventh, a committed high-speed corner
        >= 280 km/h  barely a lift -- a kink
    """
    if apex_speed_kph < 120.0:
        return "SLOW"
    if apex_speed_kph < 200.0:
        return "MEDIUM"
    if apex_speed_kph < 280.0:
        return "FAST"
    return "KINK"


def _apply_closure_correction(
    x: np.ndarray, y: np.ndarray, distance: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """
    Close the lap by distributing the endpoint gap along the track.

    The correction applied at arc length s is

        delta(s) = -gap * (s / L)

    i.e. a translation that grows linearly from zero at the start/finish line
    to exactly the closure error at the end of the lap. This shifts positions
    only; curvature -- and therefore every physical quantity the lap-time
    solver derives -- is untouched. It is a cosmetic fix to a cosmetic problem.
    """
    total = distance[-1] if distance[-1] > 0 else 1.0
    gap_x = x[-1] - x[0]
    gap_y = y[-1] - y[0]
    t = distance / total
    return x - gap_x * t, y - gap_y * t


def normalise_to_length(
    spine: Sequence[SpineSegment], target_length_m: float
) -> list[SpineSegment]:
    """
    Scale straight lengths so the integrated lap matches a published distance.

    Corner radii and angles are the physically meaningful part of the spine --
    they set every corner speed the vehicle model computes -- so they are held
    fixed. The remaining error is absorbed entirely by a single multiplicative
    factor on straight lengths:

        k = (target - sum(arc lengths)) / sum(straight lengths)

    This keeps the authored cornering sequence exact while making lap distance
    agree with the published figure, which matters because fuel burn, tyre
    energy and lap time all scale with it. If the arcs alone already exceed the
    target the spine is returned untouched and the caller keeps the integrated
    length -- silently shrinking corners would corrupt the physics.
    """
    arc_total = sum(s.arc_length_m for s in spine if s.kind == "ARC")
    straight_total = sum(s.length_m for s in spine if s.kind == "STRAIGHT")
    remaining = target_length_m - arc_total
    if straight_total <= 0.0 or remaining <= 0.0:
        return list(spine)

    k = remaining / straight_total
    return [
        (
            SpineSegment(
                kind="STRAIGHT",
                length_m=s.length_m * k,
                elevation_change_m=s.elevation_change_m,
            )
            if s.kind == "STRAIGHT"
            else s
        )
        for s in spine
    ]


def build_geometry(
    circuit_id: str,
    spine: Sequence[SpineSegment],
    *,
    sector_fractions: tuple[float, float] = (0.33, 0.66),
    drs_zones: Sequence[tuple[str, float, float]] = (),
    pit_entry_fraction: float = 0.94,
    pit_exit_fraction: float = 0.055,
    pit_lane_length_m: float = 380.0,
    sample_spacing_m: float = 4.0,
    start_heading_deg: float = 90.0,
) -> TrackGeometry:
    """
    Integrate an authored spine into a sampled TrackGeometry.

    `drs_zones` are given as (name, start_fraction, end_fraction) of lap
    distance so a circuit definition stays readable; they are resolved to
    metres here once the true lap length is known.
    """
    if not spine:
        raise ValueError(f"circuit {circuit_id!r} has an empty spine")

    total_length = sum(seg.arc_length_m for seg in spine)
    n_samples = max(64, int(round(total_length / sample_spacing_m)))
    ds = total_length / n_samples
    distance = np.arange(n_samples, dtype=float) * ds

    # Resolve curvature and elevation gradient as functions of arc length by
    # walking the spine once and filling the sample array.
    curvature = np.zeros(n_samples, dtype=float)
    elevation_gradient = np.zeros(n_samples, dtype=float)
    corner_spans: list[tuple[SpineSegment, float, float]] = []

    cursor = 0.0
    for seg in spine:
        seg_len = seg.arc_length_m
        if seg_len <= 0.0:
            continue
        start_idx = int(math.floor(cursor / ds))
        end_idx = int(math.ceil((cursor + seg_len) / ds))
        idx = slice(max(0, start_idx), min(n_samples, end_idx))
        curvature[idx] = seg.curvature
        elevation_gradient[idx] = seg.elevation_change_m / seg_len
        if seg.kind == "ARC" and seg.corner_number is not None:
            corner_spans.append((seg, cursor, cursor + seg_len))
        cursor += seg_len

    # Integrate heading, then position. Midpoint (trapezoidal) integration of
    # heading keeps the closure error an order of magnitude below the naive
    # forward-Euler version, which matters for long, gentle radii.
    heading0 = math.radians(start_heading_deg)
    heading = heading0 + np.concatenate(([0.0], np.cumsum(curvature[:-1] * ds)))
    heading_mid = heading + 0.5 * curvature * ds

    x = np.concatenate(([0.0], np.cumsum(np.cos(heading_mid[:-1]) * ds)))
    y = np.concatenate(([0.0], np.cumsum(np.sin(heading_mid[:-1]) * ds)))
    x, y = _apply_closure_correction(x, y, distance)

    # A lap must end at the height it started. The authored changes do not quite
    # add up, so spread the difference over the lap instead of leaving a cliff
    # at the finish line.
    elevation_gradient -= elevation_gradient.mean()
    elevation = np.concatenate(([0.0], np.cumsum(elevation_gradient[:-1] * ds)))
    elevation = elevation - elevation.mean()

    corners: list[Corner] = []
    for seg, start_m, end_m in corner_spans:
        corners.append(
            Corner(
                number=int(seg.corner_number or 0),
                name=seg.corner_name or f"Turn {seg.corner_number}",
                entry_distance_m=start_m,
                apex_distance_m=0.5 * (start_m + end_m),
                exit_distance_m=end_m,
                radius_m=seg.radius_m,
                angle_deg=seg.angle_deg,
                direction="LEFT" if seg.angle_deg > 0 else "RIGHT",
                kind=_classify_corner(seg.radius_m, seg.angle_deg),
            )
        )
    corners.sort(key=lambda c: c.apex_distance_m)

    zones = [
        Zone(
            name=name,
            start_m=start_f * total_length,
            end_m=end_f * total_length,
            detection_m=max(0.0, start_f * total_length - 0.028 * total_length),
        )
        for name, start_f, end_f in drs_zones
    ]

    return TrackGeometry(
        circuit_id=circuit_id,
        distance_m=distance,
        x_m=x,
        y_m=y,
        heading_rad=heading,
        curvature=curvature,
        elevation_m=elevation,
        corners=corners,
        sector_boundaries_m=(
            sector_fractions[0] * total_length,
            sector_fractions[1] * total_length,
        ),
        drs_zones=zones,
        pit_entry_m=pit_entry_fraction * total_length,
        pit_exit_m=pit_exit_fraction * total_length,
        pit_lane_length_m=pit_lane_length_m,
        sample_spacing_m=ds,
    )


# --------------------------------------------------------------------------
# Derived circuit characteristics
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class CircuitCharacteristics:
    """
    Analytical fingerprints computed from geometry and the vehicle model.

    These are MODEL OUTPUT, not editorial ratings: each one is a documented
    function of curvature, speed and distance. Two engineers reading the same
    definitions would compute the same numbers.
    """

    full_throttle_fraction: float  # share of lap distance above 95% throttle
    high_speed_fraction: float  # share of lap distance above 250 km/h
    braking_energy_index: float  # 0-1, normalised sum of m*(v1^2-v2^2)/2
    tyre_energy_index: float  # 0-1, normalised integral of lateral force
    downforce_demand: float  # 0-1, curvature-weighted cornering share
    overtaking_index: float  # 0-1, DRS length + braking-zone availability
    corner_count: int
    slow_corners: int
    medium_corners: int
    fast_corners: int
    elevation_range_m: float


def _normalise(value: float, low: float, high: float) -> float:
    """Clamp a raw index onto 0-1 against documented reference bounds."""
    if high <= low:
        return 0.0
    return float(min(1.0, max(0.0, (value - low) / (high - low))))
