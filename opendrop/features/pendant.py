from typing import NamedTuple, Optional, Tuple
import math

import cv2
import numpy as np

from opendrop.geometry import Rect2, Vector2
from opendrop.utility.misc import rotation_mat2d


__all__ = ('PendantFeatures', 'extract_pendant_features', 'find_pendant_apex')


# Math constants.
PI = math.pi

RotatedRect = Tuple[Vector2[float], Vector2[float], Vector2[float], Vector2[float]]


class PendantFeatures(NamedTuple):
    labels: np.ndarray

    drop_points: np.ndarray = np.empty((2, 0), dtype=int)

    drop_apex: Optional[Vector2[int]] = None
    drop_radius: Optional[float] = None
    drop_rotation: Optional[float] = None

    needle_rect: Optional[RotatedRect] = None
    needle_diameter: Optional[float] = None
    # Which measurement produced ``needle_diameter``: 'medicao' (direct, over the
    # whole row band), 'ajuste' (edge fit) or 'caixa' (width inside the crop).
    needle_source: Optional[str] = None

    def __eq__(self, other: 'PendantFeatures') -> bool:
        if not isinstance(other, PendantFeatures):
            return False

        for v1, v2 in zip(self, other):
            if isinstance(v1, np.ndarray):
                if not (v1 == v2).all():
                    return False
            else:
                if not (v1 == v2):
                    return False
        else:
            return True



def _expand_needle_region(region: Rect2[int], image_shape) -> Rect2[int]:
    """Grow the needle box so there are enough rows and room for both edges."""
    height, width = image_shape[:2]

    y0, y1 = int(region.y0), int(region.y1)
    x0, x1 = int(region.x0), int(region.x1)

    # Height first: the fit needs a run of rows.
    rows = y1 - y0 + 1
    target_rows = max(60, int(1.5 * rows))

    extra = target_rows - rows
    if extra > 0:
        y0 -= extra // 2
        y1 += extra - extra // 2

    # Width matters more, and this is what was failing: a box 65 px wide on a
    # needle 175 px wide contains only one of its two edges, so the fit has
    # nothing to measure. The crop grows to at least three times the drawn width
    # (and 240 px), which is enough for the shaft plus the background on both
    # sides; the fit itself then finds the edges inside that crop.
    drawn_width = x1 - x0
    target_width = max(240, int(3 * drawn_width))
    pad_x = max(10, (target_width - drawn_width) // 2)

    x0 -= pad_x
    x1 += pad_x

    x0 = max(0, min(x0, width - 3))
    x1 = max(x0 + 2, min(x1, width - 1))
    y0 = max(0, min(y0, height - 3))
    y1 = max(y0 + 2, min(y1, height - 1))

    return Rect2(x0=x0, y0=y0, x1=x1, y1=y1)



def _measure_needle_diameter(gray, region):
    """Measure the width of the needle shaft across the whole row band.

    The crop handed to the edge fit is only as wide as the box drawn by the
    user (grown a little), and on these photographs the shaft is wider than
    that box: the measured "diameter" then follows the halo around the needle,
    or fills the crop, giving 230-790 px for a shaft of 56 px and pixel scales
    in the thousands. The row band is therefore profiled over the full width of
    the image, where both edges of the shaft are always inside the measured
    line, and the dark run that crosses the middle of the box is the needle.

    Returns ``(width_px, left, right, y0, y1)``, or ``None`` when the band has
    no consistent dark run.
    """
    try:
        height, width = gray.shape[:2]

        y0 = max(0, int(region.y0))
        y1 = min(height - 1, int(region.y1))
        if y1 - y0 < 4:
            return None

        band = gray[y0:y1 + 1, :].astype(np.float32)
        profile = np.median(band, axis=0)
        profile = cv2.GaussianBlur(
            profile.reshape(1, -1), ksize=(5, 1), sigmaX=0).ravel()

        background = float(np.percentile(profile, 90))
        shaft = float(np.percentile(profile, 5))
        if background - shaft < 10.0:
            return None

        # Half-way between the background and the darkest level: the edge of a
        # blurred line sits at 50 % of the step, while an Otsu threshold drifts
        # into the halo below it and a fraction of the median includes it.
        threshold = 0.5 * (background + shaft)

        columns = np.nonzero(profile < threshold)[0]
        if columns.size < 3:
            return None

        runs = np.split(columns, np.where(np.diff(columns) != 1)[0] + 1)
        centre = 0.5 * (float(region.x0) + float(region.x1))

        # The box is not always centred on the shaft, so take the nearest run
        # instead of demanding that the centre itself be dark.
        def distance(run):
            return max(run[0] - centre, centre - run[-1], 0.0)

        run = min(runs, key=distance)
        left, right = int(run[0]), int(run[-1])

        # Widths row by row, restricted to the run found in the profile: a drop
        # neck or a reflection in the same rows must not join the median.
        widths = []
        for row in band < threshold:
            row_columns = np.nonzero(row)[0]
            if row_columns.size < 3:
                continue

            row_runs = np.split(row_columns, np.where(np.diff(row_columns) != 1)[0] + 1)
            near = [r for r in row_runs if r[-1] >= left - 2 and r[0] <= right + 2]
            if not near:
                continue

            row_run = min(near, key=lambda r: abs(
                0.5 * (r[0] + r[-1]) - 0.5 * (left + right)))
            widths.append(int(row_run[-1] - row_run[0] + 1))

        if len(widths) < 5:
            return None

        widths = np.array(widths, dtype=float)
        median = float(np.median(widths))
        kept = np.abs(widths - median) <= 0.2 * median

        # Most rows of the band have to agree: the box may catch the pipette
        # tip or the neck at one end, and that must not move the median.
        if kept.sum() < max(5, int(0.6 * widths.size)):
            return None

        width_px = float(np.median(widths[kept]))
        if not (2.0 <= width_px <= 0.5 * width):
            return None

        return width_px, left, right, y0, y1
    except Exception:
        return None


def _measure_shaft_width(crop) -> 'Optional[float]':
    """Width of the dark run that crosses the centre of the needle crop."""
    try:
        blurred = cv2.GaussianBlur(crop, (5, 5), 0)
        threshold = np.median(blurred) * 0.75
        dark = blurred < threshold

        centre = dark.shape[1] // 2
        widths = []

        for row in dark:
            columns = np.nonzero(row)[0]
            if columns.size < 3:
                continue

            runs = np.split(columns, np.where(np.diff(columns) != 1)[0] + 1)

            if row[centre]:
                hits = [run for run in runs if run[0] <= centre <= run[-1]]
                if not hits:
                    continue
                run = hits[0]
            else:
                run = max(runs, key=len)

            widths.append(int(run[-1] - run[0] + 1))

        if len(widths) < 5:
            return None

        width = float(np.median(widths))

        # A "shaft" wider than most of the crop is the background, not the needle.
        if not (2.0 <= width <= 0.9 * crop.shape[1]):
            return None

        return width
    except Exception:
        return None


def extract_pendant_features(
        image,
        drop_region: Optional[Rect2[int]] = None,
        needle_region: Optional[Rect2[int]] = None,
        exclude_region: Optional[Rect2[int]] = None,
        *,
        thresh1: float = 80.0,
        thresh2: float = 160.0,
        labels: bool = False,
) -> PendantFeatures:
    from opendrop.fit import needle_fit

    # The user can paint out a region (a reflection inside the drop, for example)
    # and it must not take part in the contour search.
    if exclude_region is not None:
        image = np.array(image, copy=True)
        y0 = max(0, int(exclude_region.y0))
        y1 = min(image.shape[0], int(exclude_region.y1) + 1)
        x0 = max(0, int(exclude_region.x0))
        x1 = min(image.shape[1], int(exclude_region.x1) + 1)
        image[y0:y1, x0:x1] = int(np.median(image))

    if drop_region is not None:
        drop_image = image[drop_region.y0:drop_region.y1+1, drop_region.x0:drop_region.x1+1]
    else:
        drop_image = None

    if needle_region is not None:
        # Measure the shaft on the *drawn* box, before the crop is expanded: the
        # measurement profiles the whole row band, so it does not depend on how
        # wide the box was drawn (see _measure_needle_diameter).
        drawn_needle_region = needle_region

        if len(image.shape) > 2:
            needle_gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        else:
            needle_gray = image

        measured_needle = _measure_needle_diameter(needle_gray, drawn_needle_region)

        # A small box is not enough for the needle fit: it needs a run of rows to
        # fit both edges, plus room on each side for those edges to be inside the
        # crop. Rather than asking the user to draw it bigger (a box 30 px tall
        # was failing and the pixel scale stayed empty), the box is expanded here
        # and clamped to the picture.
        needle_region = _expand_needle_region(needle_region, image.shape)

        needle_image = image[needle_region.y0:needle_region.y1+1, needle_region.x0:needle_region.x1+1]
    else:
        drawn_needle_region = None
        measured_needle = None
        needle_image = None

    drop_points = np.empty((2, 0), dtype=int)
    drop_apex = None
    drop_radius = None
    drop_rotation = None

    if drop_image is not None:
        if len(drop_image.shape) > 2:
            drop_image = cv2.cvtColor(drop_image, cv2.COLOR_RGB2GRAY)

        drop_points = _extract_drop_edge(drop_image, thresh1, thresh2)

        # There shouldn't be more points than the perimeter of the image.
        if drop_points.shape[1] < 2*(image.shape[0] + image.shape[1]):
            ans = find_pendant_apex(drop_points)
            if ans is not None:
                drop_apex, drop_radius, drop_rotation = ans

    needle_points = np.empty((2, 0), dtype=int)
    needle_rect = None
    needle_diameter = None
    needle_source = None

    if needle_image is not None:
        if len(needle_image.shape) > 2:
            needle_image = cv2.cvtColor(needle_image, cv2.COLOR_RGB2GRAY)

        # The direct measurement is what the pixel scale is derived from, so it
        # wins over the edge fit, which follows the halo around the shaft when
        # the crop is narrower than the needle (see _measure_needle_diameter).
        if measured_needle is not None:
            needle_diameter, run_left, run_right, run_y0, run_y1 = measured_needle
            needle_source = 'medicao'

            base = needle_region.position
            needle_rect = (
                Vector2(run_left, run_y0) - base,
                Vector2(run_right, run_y0) - base,
                Vector2(run_left, run_y1) - base,
                Vector2(run_right, run_y1) - base,
            )

        blur = cv2.GaussianBlur(needle_image, ksize=(5, 5), sigmaX=0)
        dx = cv2.Scharr(blur, cv2.CV_16S, dx=1, dy=0)
        dy = cv2.Scharr(blur, cv2.CV_16S, dx=0, dy=1)

        # Use magnitude of gradient squared to get sharper edges.
        mask = (dx.astype(float)**2 + dy.astype(float)**2)
        mask = (mask/mask.max() * (2**8 - 1)).astype(np.uint8)
        cv2.adaptiveThreshold(
            mask,
            maxValue=1,
            adaptiveMethod=cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            thresholdType=cv2.THRESH_BINARY,
            blockSize=5,
            C=0,
            dst=mask
        )

        # Hack: Thin edges using cv2.Canny()
        needle_edges = cv2.Canny(dx=mask*dx, dy=mask*dy, threshold1=0.0, threshold2=0.0)

        needle_points = np.array(needle_edges.nonzero()[::-1])

        # Use left and right-most points only for fitting.
        needle_outer_points = np.block([
            [np.argmax(needle_edges, axis=1),
             (needle_edges.shape[1] - 1) - np.argmax(needle_edges[:, ::-1], axis=1)],
            [np.arange(needle_edges.shape[0]),
             np.arange(needle_edges.shape[0])],
        ])

        needle_fit_result = needle_fit(needle_outer_points)
        if needle_fit_result is not None:
            needle_residuals = np.abs(needle_fit_result.residuals)
            needle_lmask = needle_fit_result.lmask
            needle_rmask = ~needle_lmask
            needle_lpoints = needle_outer_points[:, (needle_residuals < 1.0) & needle_lmask]
            needle_rpoints = needle_outer_points[:, (needle_residuals < 1.0) & needle_rmask]
            n_lpoints = needle_lpoints.shape[1]
            n_rpoints = needle_rpoints.shape[1]

            # Make sure there's an even number of points on the left and right sides, otherwise probably a bad
            # fit.
            if n_lpoints > 0 and n_rpoints > 0 and abs(n_lpoints - n_rpoints)/(n_lpoints + n_rpoints) < 0.33:
                needle_rho = needle_fit_result.rho
                needle_radius = needle_fit_result.radius
                needle_rotation = needle_fit_result.rotation

                needle_rotation_mat = rotation_mat2d(needle_rotation)
                needle_perp = needle_rotation_mat @ [1, 0]
                needle_lpoints_z = (needle_rotation_mat.T @ needle_lpoints)[1]
                needle_rpoints_z = (needle_rotation_mat.T @ needle_rpoints)[1]
                needle_min_z = min(needle_lpoints_z.min(), needle_rpoints_z.min())
                needle_max_z = max(needle_lpoints_z.max(), needle_rpoints_z.max())
                needle_tip1 = needle_rotation_mat @ [needle_rho, needle_min_z]
                needle_tip2 = needle_rotation_mat @ [needle_rho, needle_max_z]

                if needle_diameter is None:
                    needle_rect = (
                        Vector2(needle_tip1 - needle_perp*needle_radius),
                        Vector2(needle_tip1 + needle_perp*needle_radius),
                        Vector2(needle_tip2 - needle_perp*needle_radius),
                        Vector2(needle_tip2 + needle_perp*needle_radius),
                    )
                    needle_diameter = 2 * needle_radius
                    needle_source = 'ajuste'

        # Fallback: the model fit above demands symmetric edges and rejects thin
        # needles outright (58 px in one of these photographs, against 175 px in
        # another), leaving the pixel scale empty. Measuring the dark run that
        # crosses the middle of the crop is far less demanding and is exact for a
        # straight shaft.
        if needle_diameter is None:
            needle_diameter = _measure_shaft_width(needle_image)
            if needle_diameter is not None:
                needle_source = 'caixa'


    if drop_region is not None:
        drop_points += np.reshape(drop_region.position, (2, 1))
        if drop_apex is not None:
            drop_apex += drop_region.position

    if needle_region is not None:
        needle_points += np.reshape(needle_region.position, (2, 1))
        if needle_rect is not None:
            needle_rect = (
                needle_region.position + needle_rect[0],
                needle_region.position + needle_rect[1],
                needle_region.position + needle_rect[2],
                needle_region.position + needle_rect[3],
            )

    if labels:
        labels_array = np.zeros(image.shape[:2], dtype=np.uint8)
        labels_array[tuple(drop_points)[::-1]] = 1
        labels_array[tuple(needle_points)[::-1]] = 2
    else:
        labels_array = None

    return PendantFeatures(
        labels=labels_array,

        drop_points=drop_points,
        drop_apex=drop_apex,
        drop_radius=drop_radius,
        drop_rotation=drop_rotation,

        needle_rect = needle_rect,
        needle_diameter = needle_diameter,
        needle_source = needle_source,
    )


def _extract_drop_edge(gray: np.ndarray, thresh1: float, thresh2: float) -> np.ndarray:
    blur = cv2.GaussianBlur(gray, ksize=(5, 5), sigmaX=0)
    dx = cv2.Scharr(blur, cv2.CV_16S, dx=1, dy=0)
    dy = cv2.Scharr(blur, cv2.CV_16S, dx=0, dy=1)

    # Use magnitude of gradient squared to get sharper edges.
    grad = dx.astype(float)**2 + dy.astype(float)**2
    grad /= grad.max()
    grad = (grad * (2**8 - 1)).astype(np.uint8)

    cv2.adaptiveThreshold(
        grad,
        maxValue=255,
        adaptiveMethod=cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        thresholdType=cv2.THRESH_BINARY,
        blockSize=5,
        C=0,
        dst=grad
    )

    # Hack: Use cv2.Canny() to do non-max suppression edge thinning.
    mask = _largest_connected_component(grad)
    edges = cv2.Canny(dx*mask, dy*mask, thresh1, thresh2)
    points = np.array(edges.nonzero()[::-1])

    return points


def _largest_connected_component(gray: np.ndarray) -> np.ndarray:
    mask: np.ndarray

    # Values returned are n_labels, labels, stats, centroids.
    _, labels, stats, _ = cv2.connectedComponentsWithStats(gray, connectivity=4)
    
    ix = np.argsort(stats[:, cv2.CC_STAT_WIDTH] * stats[:, cv2.CC_STAT_HEIGHT])[::-1]
    if len(ix) > 1:
        if ix[0] == 0:
            # Label 0 is the background.
            biggest_label = ix[1]
        else:
            biggest_label = ix[0]

        mask = (labels == biggest_label)
    else:
        mask = np.ones(gray.shape, dtype=bool)
    
    return mask


def find_pendant_apex(data: Tuple[np.ndarray, np.ndarray]) -> Optional[tuple]:
    from opendrop.fit import circle_fit

    x, y = data

    if len(x) == 0 or len(y) == 0:
        return None

    xc = x.mean()
    yc = y.mean()
    radius = np.hypot(x - xc, y - yc).mean()

    # Fit a circle to the most circular part of the data.
    circle_fit_result = circle_fit(
        data,
        loss='arctan',
        f_scale=radius/100,
    )
    if circle_fit_result is None:
        return None

    xc, yc = circle_fit_result.center
    radius = circle_fit_result.radius
    resids = np.abs(circle_fit_result.residuals)
    resids_50ptile = np.quantile(resids, 0.5)

    # The somewhat circular-ish part of the drop profile.
    bowl_mask = resids < 10*resids_50ptile
    bowl_x = x[bowl_mask]
    bowl_y = y[bowl_mask]

    if len(bowl_x) == 0:
        return None

    # Don't need these variables anymore.
    del resids, resids_50ptile

    # Find the symmetry axis of bowl.
    Ixx, Iyy, Ixy = _calculate_inertia(bowl_x, bowl_y)

    # Eigenvector calculation for a symmetric 2x2 matrix.
    rotation = 0.5 * np.arctan2(2 * Ixy, Ixx - Iyy)
    unit_r = np.array([ np.cos(rotation), np.sin(rotation)])
    unit_z = np.array([-np.sin(rotation), np.cos(rotation)])

    bowl_r = unit_r @ [bowl_x - xc, bowl_y - yc]
    bowl_z = unit_z @ [bowl_x - xc, bowl_y - yc]
    bowl_r_ix = np.argsort(bowl_r)
    bowl_z_ix = np.argsort(bowl_z)

    # Calculate "asymmetry" along each axis. We define this to be the squared difference between the left and
    # right points, integrated along the axis.
    ma_kernel = np.ones(max(1, len(bowl_r)//10))
    ma_kernel /= len(ma_kernel)
    asymm_r = (np.convolve((bowl_z - bowl_z.mean())[bowl_r_ix], ma_kernel, mode='valid')**2).sum()
    asymm_z = (np.convolve((bowl_r - bowl_r.mean())[bowl_z_ix], ma_kernel, mode='valid')**2).sum()
    if asymm_z > asymm_r:
        # Swap axes so z is the symmetry axis.
        rotation -= PI/2
        unit_r, unit_z = -unit_z, unit_r
        bowl_r, bowl_z = -bowl_z, bowl_r
        bowl_r_ix, bowl_z_ix = bowl_z_ix[::-1], bowl_r_ix

    # No longer useful variables (and potentially incorrect after axes swapping).
    del asymm_r, asymm_z

    bowl_z_hist, _ = np.histogram(bowl_z, bins=2 + len(bowl_z)//10)
    if bowl_z_hist.argmax() > len(bowl_z_hist)/2:
        # Rotate by 180 degrees since points are accumulating (where dz/ds ~ 0) at high z, i.e. drop apex is
        # not on the bottom.
        rotation += PI
        unit_r *= -1
        unit_z *= -1
        bowl_r *= -1
        bowl_z *= -1
        bowl_r_ix = bowl_r_ix[::-1]
        bowl_z_ix = bowl_z_ix[::-1]

    bowl_z_ix_apex_arc_stop = np.searchsorted(np.abs(bowl_r), 0.3*radius, side='right', sorter=bowl_z_ix)
    apex_arc_ix = bowl_z_ix[:bowl_z_ix_apex_arc_stop]
    apex_arc_x = bowl_x[apex_arc_ix]
    apex_arc_y = bowl_y[apex_arc_ix]

    if len(apex_arc_ix) > 10:
        # Fit another circle to a smaller arc around the apex. Points within 0.3 radians of the apex should
        # have roughly constant curvature across typical Bond values.
        circle_fit_result = circle_fit(
            np.array([apex_arc_x, apex_arc_y]),
            xc=xc,
            yc=yc,
        )
        if circle_fit_result is not None:
            xc, yc = circle_fit_result.center
            radius = circle_fit_result.radius

    apex_x, apex_y = [xc, yc] - radius * unit_z

    # Restrict rotation to [-pi, pi].
    rotation = (rotation + PI) % (2*PI) - PI

    return Vector2(apex_x, apex_y), radius, rotation


def _calculate_inertia(x: np.ndarray, y: np.ndarray) -> Tuple[float, float, float]:
    x = x - x.mean()
    y = y - y.mean()
    
    Ixx = (y**2).sum()
    Iyy = (x**2).sum()
    Ixy = -(x @ y)
    
    return Ixx, Iyy, Ixy


def _circle_residues(params, x, y):
    xc, yc, radius = params
    r = np.hypot(x - xc, y - yc)
    return r - radius


def _circle_jac(params, x, y):
    jac = np.empty((len(x), 3))

    xc, yc, radius = params
    dist_x = x - xc
    dist_y = y - yc
    r = np.hypot(dist_x, dist_y)

    jac[:, 0] = -dist_x/r
    jac[:, 1] = -dist_y/r
    jac[:, 2] = -1

    return jac
