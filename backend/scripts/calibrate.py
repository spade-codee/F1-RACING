"""
Fit the vehicle model's global grip calibration against published lap records.

Why this exists
---------------
A quasi-steady-state lap simulation with a perfect driver on approximate
geometry is systematically optimistic. That bias is real and it is known: the
solver drives an ideal line at the exact limit with no transient losses, and
the authored circuit geometry is smoother than the real thing.

Rather than leave the model 4% fast and hope nobody checks, this script fits
ONE global scalar -- `VehicleParameters.grip_calibration` -- by minimising the
RMS relative error between the modelled qualifying lap and the published lap
record across the whole circuit library.

What this is not
----------------
It is not a per-circuit correction. A per-circuit factor would guarantee a
good-looking table while hiding the fact that the geometry for one circuit is
worse than another. One scalar for five circuits means the residuals that
remain are informative: they tell you which circuit's authored geometry is
least faithful. Those residuals are reported here and surfaced through the API
so the UI can show the model's validation error rather than conceal it.

Usage:
    python -m scripts.calibrate            # report residuals at current value
    python -m scripts.calibrate --fit      # fit and print the optimal scalar
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.data.circuits.definitions import ALL_CIRCUITS  # noqa: E402
from app.data.circuits.loader import load_circuit  # noqa: E402
from app.models import parameters as P  # noqa: E402


def modelled_qualifying_times(calibration: float) -> dict[str, float]:
    """Solve a qualifying lap at every circuit for a given calibration value."""
    P.REFERENCE_CAR = replace(P.REFERENCE_CAR, grip_calibration=calibration)
    load_circuit.cache_clear()
    return {c.id: load_circuit(c.id).qualifying_lap_time_s for c in ALL_CIRCUITS}


def residuals(calibration: float) -> list[tuple[str, float, float, float]]:
    """(circuit_id, modelled, published, relative error) for each circuit."""
    modelled = modelled_qualifying_times(calibration)
    rows = []
    for c in ALL_CIRCUITS:
        if c.lap_record_s is None:
            continue
        m = modelled[c.id]
        rows.append((c.short_name, m, c.lap_record_s, (m - c.lap_record_s) / c.lap_record_s))
    return rows


def rms_error(calibration: float) -> float:
    rows = residuals(calibration)
    return float(np.sqrt(np.mean([r[3] ** 2 for r in rows]))) if rows else 0.0


def fit() -> float:
    """
    Golden-section search on the calibration scalar.

    The objective is smooth and unimodal in this range -- more grip is
    monotonically faster -- so a bracketed line search converges reliably and
    needs no derivatives.
    """
    lo, hi = 0.78, 1.05
    phi = (np.sqrt(5.0) - 1.0) / 2.0
    a, b = hi - phi * (hi - lo), lo + phi * (hi - lo)
    fa, fb = rms_error(a), rms_error(b)

    for _ in range(24):
        if fa < fb:
            hi, b, fb = b, a, fa
            a = hi - phi * (hi - lo)
            fa = rms_error(a)
        else:
            lo, a, fa = a, b, fb
            b = lo + phi * (hi - lo)
            fb = rms_error(b)
        if hi - lo < 1e-4:
            break
    return 0.5 * (lo + hi)


def report(calibration: float) -> None:
    rows = residuals(calibration)
    print(f"\ngrip_calibration = {calibration:.4f}")
    print(f"{'Circuit':<14}{'Modelled':>11}{'Published':>11}{'Error':>10}")
    print("-" * 46)
    for name, modelled, published, error in rows:
        print(f"{name:<14}{modelled:>10.3f}s{published:>10.3f}s{error:>9.2%}")
    print("-" * 46)
    print(f"{'RMS error':<14}{'':>22}{rms_error(calibration):>9.2%}")
    print(
        f"{'Mean bias':<14}{'':>22}"
        f"{np.mean([r[3] for r in rows]):>9.2%}\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fit", action="store_true", help="fit the optimal scalar")
    args = parser.parse_args()

    if args.fit:
        best = fit()
        print(f"\nOptimal grip_calibration: {best:.4f}")
        report(best)
        print(
            "Set VehicleParameters.grip_calibration to this value in "
            "app/models/parameters.py\n"
        )
    else:
        report(P.REFERENCE_CAR.grip_calibration)


if __name__ == "__main__":
    main()
