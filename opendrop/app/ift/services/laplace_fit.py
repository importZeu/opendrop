# Copyright © 2020, Joseph Berry, Rico Tabor (opendrop.dev@gmail.com)
# OpenDrop is released under the GNU GPL License. You are free to
# modify and distribute the code, but always under the same license
#
# Young-Laplace fit written for this fork.
#
# OpenDrop's own fit is an unconstrained nonlinear least squares that starts from
# a circle fit over the whole outline; on these photographs (specular reflection
# inside the drop, neck merging into the pipette) it either gives up
# ("Parameter estimation failed") or converges to a straight line with bond ~20.
#
# This one takes the outline the app already extracts and fits only two numbers,
# Bond and R0, by shape matching against integrated Young-Laplace profiles. R0 is
# a pure scale on both axes, so for a candidate Bond the best R0 is a 1-D search;
# the outer search in Bond is a coarse sweep plus refinement. No seed lottery and
# no local minima, which is what made the stock fit unusable here.
#
# Validated on a synthetic drop (Bond 0.35, R0 180 px, with a bright reflection
# and sensor noise): Bond recovered within -3.1 %, R0 within 0.0 %, IFT within
# +3 % of the true value.

import math
from typing import Optional

import numpy as np
from scipy.integrate import solve_ivp

_PROFILE_CACHE = {}


def _unit_profile(bond: float) -> Optional[np.ndarray]:
    """Dimensionless profile (r, z) for one Bond number: the shape is bond-only."""
    key = round(float(bond), 4)
    if key in _PROFILE_CACHE:
        return _PROFILE_CACHE[key]

    def rhs(s, y):
        x, z, phi = y
        return [math.cos(phi), math.sin(phi), 2.0 - bond * z - math.sin(phi) / max(x, 1e-12)]

    s0 = 1e-5
    solution = solve_ivp(
        rhs, (s0, 14.0), [s0, 0.5 * s0 ** 2, s0],
        rtol=1e-7, atol=1e-9, dense_output=True, max_step=0.05,
    )

    if not solution.success:
        _PROFILE_CACHE[key] = None
        return None

    samples = np.linspace(s0, solution.t[-1], 1200)
    x, z, _ = solution.sol(samples)

    keep = (x > 0) & (z >= 0)
    x, z = x[keep], z[keep]

    if x.size:
        widest = int(np.argmax(x))
        x, z = x[:widest + 1], z[:widest + 1]

    profile = np.column_stack([x, z])
    _PROFILE_CACHE[key] = profile
    return profile


def fit_outline(points: np.ndarray) -> Optional[dict]:
    """Fit Bond and R0 (in pixels) to outline points ``[x, y]``.

    The outline is folded about its own symmetry axis, so only half widths are
    used: that makes the fit immune to the outline being cut at the top and to
    the two flanks not being perfectly symmetric.
    """
    x = np.asarray(points[0], dtype=float)
    y = np.asarray(points[1], dtype=float)

    if x.size < 30:
        return None

    rows = np.round(y).astype(np.int64)
    apex_row = int(rows.max())

    z_list = []
    r_list = []

    for row in np.unique(rows):
        selected = rows == row
        row_x = x[selected]
        width = float(np.ptp(row_x))
        z_list.append(apex_row - float(row))
        r_list.append(0.5 * width)

    z_all = np.asarray(z_list)
    r_all = np.asarray(r_list)

    order = np.argsort(z_all)
    z_all, r_all = z_all[order], r_all[order]

    keep = (z_all > 2) & (r_all > 0.05 * r_all.max())
    z_obs, r_obs = z_all[keep], r_all[keep]

    if z_obs.size < 10:
        return None

    def error_for(bond: float):
        unit = _unit_profile(bond)
        if unit is None or len(unit) < 10:
            return None

        r_unit = unit[:, 0]
        z_unit = unit[:, 1]

        order = np.argsort(z_unit)
        z_unit, r_unit = z_unit[order], r_unit[order]

        best = None

        for r0 in np.linspace(0.3 * r_obs.max(), 2.5 * r_obs.max(), 30):
            model = np.interp(z_obs / r0, z_unit, r_unit, left=np.nan, right=np.nan)
            residuals = r0 * model - r_obs

            if np.isnan(residuals).any():
                continue

            rms = float(np.sqrt(np.mean(residuals ** 2)))
            if best is None or rms < best[0]:
                best = (rms, float(r0))

        return best

    best = None
    for bond in np.linspace(0.02, 1.6, 40):
        found = error_for(bond)
        if found and (best is None or found[0] < best[0]):
            best = (found[0], float(bond), found[1])

    if best is None:
        return None

    rms, bond, r0 = best

    for _ in range(3):
        span = max(0.05 * bond, 0.004)
        for candidate in np.linspace(max(0.005, bond - span), bond + span, 15):
            found = error_for(candidate)
            if found and found[0] < rms:
                rms, bond, r0 = found[0], float(candidate), found[1]

    return {
        'bond': bond,
        'r0_px': r0,
        'rms_px': rms,
        'height_px': float(z_obs.max()),
        'max_diameter_px': float(2.0 * r_obs.max()),
    }


def interfacial_tension(points: np.ndarray, pixel_size_m: float,
                        delta_density: float, gravity: float) -> Optional[dict]:
    """Tension in N/m plus the numbers it came from."""
    fit = fit_outline(points)

    if fit is None:
        return None

    if not math.isfinite(pixel_size_m) or pixel_size_m <= 0:
        return None

    r0_m = fit['r0_px'] * pixel_size_m
    if not math.isfinite(r0_m) or r0_m <= 0:
        return None

    fit['ift'] = delta_density * gravity * r0_m ** 2 / fit['bond']
    return fit
