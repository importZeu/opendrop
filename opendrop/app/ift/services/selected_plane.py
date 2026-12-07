# Copyright © 2020, Joseph Berry, Rico Tabor (opendrop.dev@gmail.com)
# OpenDrop is released under the GNU GPL License. You are free to
# modify and distribute the code, but always under the same license
#
# Interfacial tension by the selected-plane method.
#
# The nonlinear Young-Laplace fit needs the *whole* profile and a good seed; on
# these frames it kept collapsing (bond 0.002 or 20, tensions of 6000 mN/m).
# The selected-plane method only needs two widths — the maximum diameter and the
# diameter one maximum-diameter above the apex — which come straight from the
# outline, so a rough contour still gives a sane number.

import math
from typing import Optional, Tuple

import numpy as np

#: 1/H as a function of S = Ds/De, after Andreas, Hauser & Tucker (polynomial fit
#: used for 0.401 <= S <= 1). Beyond S = 1 the method does not apply.
_S_MIN = 0.401
_S_MAX = 1.0


def one_over_h(s: float) -> Optional[float]:
    """Shape factor 1/H for a given diameter ratio S = Ds/De."""
    if not math.isfinite(s) or s < _S_MIN or s > _S_MAX:
        return None

    return (0.32720
            - 0.54244 * s
            + 1.42781 * s ** 2
            - 1.61972 * s ** 3
            + 0.79564 * s ** 4)


def selected_plane(points: np.ndarray) -> Optional[dict]:
    """Maximum diameter and the diameter one De above the apex, in pixels.

    ``points`` are contour points as ``[x, y]`` rows (pixel coordinates, y down).
    """
    x = np.asarray(points[0], dtype=float)
    y = np.asarray(points[1], dtype=float)

    if x.size < 20:
        return None

    rows = np.round(y).astype(np.int64)
    apex_row = int(rows.max())

    widths = {}
    for row in np.unique(rows):
        selected = rows == row
        widths[int(row)] = float(np.ptp(x[selected]))

    if not widths:
        return None

    widest_row = max(widths, key=widths.get)
    de = widths[widest_row]

    if de <= 0:
        return None

    # One maximum diameter above the apex (y grows downwards, so subtract).
    target_row = apex_row - de
    nearest = min(widths, key=lambda row: abs(row - target_row))
    ds = widths[nearest]

    if ds <= 0:
        return None

    return {
        'de_px': de,
        'ds_px': ds,
        's': ds / de,
        'apex_row': apex_row,
        'widest_row': widest_row,
        'ds_row': nearest,
    }


def interfacial_tension(points: np.ndarray,
                        pixel_size_m: float,
                        delta_density: float,
                        gravity: float) -> Optional[Tuple[float, dict]]:
    """Tension in N/m from the contour, plus the numbers it came from."""
    geometry = selected_plane(points)

    if geometry is None or not math.isfinite(pixel_size_m) or pixel_size_m <= 0:
        return None

    shape = one_over_h(geometry['s'])
    if shape is None:
        return None

    de_m = geometry['de_px'] * pixel_size_m
    h = 1.0 / shape

    tension = delta_density * gravity * de_m ** 2 / h

    return tension, geometry
