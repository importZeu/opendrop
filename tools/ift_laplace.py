"""Interfacial tension from a pendant-drop image, independent of OpenDrop's fit.

Pipeline
  1. segment the drop (dark on light), fill its holes (the specular reflection
     inside the drop must not become part of the outline);
  2. measure the half-width r(z) of the silhouette, z measured from the apex;
  3. integrate the Young-Laplace profile for candidate parameters and fit
     (Bond, R0, apex offset) to that r(z) with a bounded least-squares;
  4. gamma = drho * g * R0^2 / B, with R0 in metres.

Usage:
    python ift_laplace.py <image> [<image> ...] --px_per_mm 237.8 \
        --drop-density 1098 --medium-density 1.2
"""

import argparse
import json
import os
import sys

import cv2
import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import least_squares

G = 9.81


# --------------------------------------------------------------------------- #
# Silhouette

def drop_silhouette(image: np.ndarray) -> np.ndarray:
    """Filled mask of the drop.

    Neither Otsu nor two-means works on these photographs: the background is a
    broad gradient that holds most of the pixels, so both put the split inside the
    background and the "drop" comes out as the whole frame. Instead the threshold
    is swept over the dark end of the histogram and the candidate is accepted only
    if it looks like a drop — a compact object that does not span the frame.
    """
    blurred = cv2.GaussianBlur(image, (7, 7), 0)

    height, width = blurred.shape[:2]
    total = float(height * width)

    low = float(np.percentile(blurred, 0.5))
    high = float(np.percentile(blurred, 30))

    kernel = np.ones((5, 5), np.uint8)

    best = None

    for split in np.linspace(low + 1.0, max(low + 2.0, high), 14):
        _, mask = cv2.threshold(blurred, split, 255, cv2.THRESH_BINARY_INV)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        if not contours:
            continue

        contour = max(contours, key=cv2.contourArea)
        area = float(cv2.contourArea(contour))

        if not (0.002 * total < area < 0.5 * total):
            continue

        # The drop hangs from the needle, so the two are one object that spans
        # the frame height — rejecting tall blobs threw the drop away and kept the
        # bare needle. What distinguishes the drop is that it is *wide*: take the
        # candidate whose widest row is the widest, and let the profile cutting
        # above deal with the needle.
        candidate_mask = np.zeros(mask.shape, np.uint8)
        cv2.drawContours(candidate_mask, [contour], -1, 255, -1)

        # The background is a blob too: it runs along every border of the frame.
        # The drop only touches the top, where the needle leaves the picture.
        touches = candidate_mask > 0
        if (touches[:, -3:].any() or touches[:, :3].any()
                or touches[-3:, :].any()):
            continue

        rows_with_pixels = candidate_mask.any(axis=1)
        widest_row = int(np.max(candidate_mask.sum(axis=1))) // 255

        if rows_with_pixels.sum() < 0.05 * height:
            continue

        if best is None or widest_row > best[0]:
            best = (widest_row, contour)

    if best is None:
        raise RuntimeError('no drop found')

    filled = np.zeros(blurred.shape, np.uint8)
    cv2.drawContours(filled, [best[1]], -1, 255, -1)   # fills the reflection

    return filled


def half_width_profile(mask: np.ndarray):
    """z (px, upwards from the apex) and half width r (px) for each row."""
    ys, xs = np.nonzero(mask)
    apex_row = int(ys.max())

    rows = []
    half = []

    for row in range(ys.min(), apex_row + 1):
        cols = xs[ys == row]
        if cols.size < 2:
            continue
        rows.append(row)
        half.append(0.5 * float(cols.max() - cols.min()))

    rows = np.asarray(rows, dtype=float)
    half = np.asarray(half, dtype=float)

    z = apex_row - rows          # grows upwards from the apex
    keep = z >= 0
    return z[keep], half[keep], apex_row


# --------------------------------------------------------------------------- #
# Young-Laplace profile

_PROFILE_CACHE = {}


def yl_unit_profile(bond: float):
    """Dimensionless Young-Laplace profile for a Bond number: (r, z, s).

    The shape depends on the Bond number only — R0 is a plain scale on both axes —
    so it is integrated once per bond and reused while fitting, which is what
    makes the fit fast enough to run on a whole folder.
    """
    key = round(float(bond), 5)
    if key in _PROFILE_CACHE:
        return _PROFILE_CACHE[key]

    def rhs(s, y):
        x, z, phi = y
        curvature = 2.0 - bond * z - np.sin(phi) / max(x, 1e-12)
        return [np.cos(phi), np.sin(phi), curvature]

    # The apex is singular (x = 0): start just after it with the series solution.
    s0 = 1e-5
    sol = solve_ivp(rhs, (s0, 12.0), [s0, 0.5 * s0 ** 2, s0],
                    rtol=1e-7, atol=1e-9, dense_output=True, max_step=0.05)

    if not sol.success:
        _PROFILE_CACHE[key] = None
        return None

    s_samples = np.linspace(s0, sol.t[-1], 1500)
    x, z, _ = sol.sol(s_samples)

    keep = (x > 0) & (z >= 0)
    x, z = x[keep], z[keep]

    # Only the part before the widest point: after that it is the neck.
    if x.size:
        widest = int(np.argmax(x))
        x, z = x[:widest + 1], z[:widest + 1]

    result = np.column_stack([x, z])
    _PROFILE_CACHE[key] = result
    return result


def yl_profile(bond: float, r0: float):
    """Theoretical profile in pixels for a Bond number and an apex radius R0."""
    unit = yl_unit_profile(bond)
    if unit is None or len(unit) < 10:
        return None
    return unit * float(r0)


def fit_profile(z_obs: np.ndarray, r_obs: np.ndarray):
    """Fit (bond, R0) to the measured half widths.

    R0 scales the profile on both axes, so for a candidate bond the best R0 has a
    closed form (least squares through the origin): r_obs ≈ R0 * r_unit(z_obs/R0).
    The outer search is therefore one-dimensional in bond, which is fast and
    robust — no seed lottery, no local minima to fall into.
    """
    z_max = float(np.max(z_obs))

    def cost_for(bond: float):
        unit = yl_unit_profile(bond)
        if unit is None or len(unit) < 10:
            return None

        r_unit, z_unit = unit[:, 0], unit[:, 1]
        order = np.argsort(z_unit)
        z_unit, r_unit = z_unit[order], r_unit[order]

        best = None

        for r0 in np.linspace(0.3 * r_obs.max(), 2.0 * r_obs.max(), 25):
            r_interp = np.interp(z_obs / r0, z_unit, r_unit, left=np.nan, right=np.nan)
            resid = r0 * r_interp - r_obs

            if np.isnan(resid).any():
                continue

            rms = float(np.sqrt(np.mean(resid ** 2)))
            if best is None or rms < best[0]:
                best = (rms, r0)

        return best

    best = None
    for bond in np.linspace(0.02, 1.6, 40):
        found = cost_for(bond)
        if found is None:
            continue
        if best is None or found[0] < best[0]:
            best = (found[0], bond, found[1])

    if best is None:
        return None

    rms, bond, r0 = best

    # Refine around the coarse winner.
    for _ in range(3):
        span = max(0.05 * bond, 0.005)
        for candidate in np.linspace(max(0.005, bond - span), bond + span, 15):
            found = cost_for(candidate)
            if found is None:
                continue
            if found[0] < rms:
                rms, bond, r0 = found[0], candidate, found[1]

    return {'bond': float(bond), 'r0_px': float(r0), 'rms_px': float(rms)}


def analyse(path, px_per_mm, drop_density, medium_density, crop=None, downscale=1.0):
    image = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise RuntimeError('cannot read {}'.format(path))

    if downscale != 1.0:
        image = cv2.resize(image, None, fx=downscale, fy=downscale,
                           interpolation=cv2.INTER_AREA)

    if crop:
        x0, y0, x1, y1 = crop
        image = image[y0:y1, x0:x1]

    mask = drop_silhouette(image)
    z, r, apex_row = half_width_profile(mask)

    # Use the profile between a little above the apex and the widest part.
    widest_r = r.max()
    widest_z = float(z[int(np.argmax(r))])

    # Above the widest point the outline runs into the shoulder and then the
    # needle: stop where the width has fallen well below the equator.
    neck_rows = (z > widest_z) & (r < 0.5 * widest_r)
    if neck_rows.any():
        z_top = float(z[neck_rows].min())
    else:
        z_top = float(z.max())

    z = z[z <= z_top]
    r = r[:z.size]
    # Keep everything from just above the apex up to the top of the silhouette:
    # the deviation from a sphere over the whole height is what fixes the Bond
    # number. Cutting at the widest row throws that information away and makes
    # bond and R0 trade off against each other (bond came out +40% on a known
    # synthetic drop).
    use = (z > 2) & (r > 0.05 * widest_r)
    z_fit, r_fit = z[use], r[use]

    fit = fit_profile(z_fit, r_fit)
    if fit is None:
        raise RuntimeError('fit failed')

    px_size_m = 1.0 / (px_per_mm * 1000.0)
    r0_m = fit['r0_px'] * px_size_m
    delta_rho = abs(drop_density - medium_density)
    gamma = delta_rho * G * r0_m ** 2 / fit['bond']

    return {
        'image': os.path.basename(path),
        'height_px': float(z.max()),
        'max_diameter_px': float(2 * widest_r),
        'r0_px': fit['r0_px'],
        'bond': fit['bond'],
        'rms_px': fit['rms_px'],
        'ift_mN_m': 1e3 * gamma,
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('images', nargs='+')
    parser.add_argument('--px_per_mm', type=float, required=True)
    parser.add_argument('--drop-density', type=float, default=1098.0)
    parser.add_argument('--medium-density', type=float, default=1.2)
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--downscale', type=float, default=0.5)
    args = parser.parse_args(argv)

    results = []
    for path in args.images:
        try:
            results.append(analyse(path, args.px_per_mm * args.downscale,
                                   args.drop_density, args.medium_density,
                                   downscale=args.downscale))
        except Exception as error:
            results.append({'image': os.path.basename(path), 'error': str(error)})

    if args.json:
        print(json.dumps(results, indent=2))
        return 0

    print('{:<18} {:>9} {:>9} {:>7} {:>7} {:>10}'.format(
        'image', 'altura', 'De', 'R0', 'bond', 'IFT mN/m'))
    for item in results:
        if 'error' in item:
            print('{:<18} {}'.format(item['image'], item['error']))
            continue
        print('{:<18} {:>9.0f} {:>9.0f} {:>7.1f} {:>7.3f} {:>10.2f}'.format(
            item['image'], item['height_px'], item['max_diameter_px'],
            item['r0_px'], item['bond'], item['ift_mN_m']))

    return 0


if __name__ == '__main__':
    sys.exit(main())
