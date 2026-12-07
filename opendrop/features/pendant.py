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

    if drop_region is not None:
        drop_image = image[drop_region.y0:drop_region.y1+1, drop_region.x0:drop_region.x1+1]
    else:
        drop_image = None

    if needle_region is not None:
        needle_image = image[needle_region.y0:needle_region.y1+1, needle_region.x0:needle_region.x1+1]
    else:
        needle_image = None

    drop_points = np.empty((2, 0), dtype=int)
    drop_apex = None
    drop_radius = None
    drop_rotation = None

    if drop_image is not None and exclude_region is not None:
        drop_image = _flatten_excluded(drop_image, drop_region, exclude_region)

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

    if needle_image is not None:
        if len(needle_image.shape) > 2:
            needle_image = cv2.cvtColor(needle_image, cv2.COLOR_RGB2GRAY)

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

                needle_rect = (
                    Vector2(needle_tip1 - needle_perp*needle_radius),
                    Vector2(needle_tip1 + needle_perp*needle_radius),
                    Vector2(needle_tip2 - needle_perp*needle_radius),
                    Vector2(needle_tip2 + needle_perp*needle_radius),
                )
                needle_diameter = 2 * needle_radius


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
    )



def _flatten_excluded(drop_image: np.ndarray, drop_region, exclude_region) -> np.ndarray:
    """Replace the excluded area with the intensity around it.

    Whatever sits inside the excluded box — a specular reflection in the drop, a
    bubble, a shadow — must not leave an edge for the contour to follow. The fill
    value is the median of a ring just outside the box, so the patch blends with
    its own surroundings instead of with the whole image.
    """
    out = np.array(drop_image, copy=True)

    x0 = max(int(exclude_region.x0) - int(drop_region.x0), 0)
    y0 = max(int(exclude_region.y0) - int(drop_region.y0), 0)
    x1 = min(int(exclude_region.x1) - int(drop_region.x0), out.shape[1] - 1)
    y1 = min(int(exclude_region.y1) - int(drop_region.y0), out.shape[0] - 1)

    if x1 <= x0 or y1 <= y0:
        return out

    mask = np.zeros(out.shape[:2], np.uint8)
    mask[y0:y1 + 1, x0:x1 + 1] = 255

    ring = cv2.dilate(mask, np.ones((31, 31), np.uint8)) & cv2.bitwise_not(mask)
    neighbours = out[ring > 0]

    if neighbours.size == 0:
        neighbours = out[mask == 0]

    if neighbours.size == 0:
        return out

    out[mask > 0] = float(np.median(neighbours))

    return out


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


def _segment_drop_contour(gray: np.ndarray) -> Optional[np.ndarray]:
    """Outline of the drop, taken as the region that differs from the background.

    The background level comes from a ring around the box; Otsu then separates
    "differs from the background" from "is the background". A bright specular
    highlight inside the drop differs from the background as well, so it lands in
    the same blob as the drop instead of being mistaken for it — the failure mode
    of splitting the image into "dark" and "bright", where a three-level image
    (background, drop, highlight) gets grouped wrong.
    """
    if gray.size == 0:
        return None

    height, width = gray.shape[:2]

    border_pixels = np.concatenate((
        gray[:3].ravel(), gray[-3:].ravel(),
        gray[:, :3].ravel(), gray[:, -3:].ravel(),
    ))
    if border_pixels.size == 0:
        return None

    border_level = float(np.median(border_pixels))

    difference = np.abs(gray.astype(np.float32) - border_level)
    if difference.max() <= 4:
        return None

    scaled = np.clip(difference / difference.max() * 255.0, 0, 255).astype(np.uint8)
    scaled = cv2.GaussianBlur(scaled, ksize=(9, 9), sigmaX=0)

    _, mask = cv2.threshold(scaled, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    kernel = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    # Anything the background can reach is still background (a gradient or
    # vignetting inside the box would otherwise come along); the rest is the drop.
    flood_mask = np.zeros((height + 2, width + 2), np.uint8)
    for seed in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)):
        if mask[seed[1], seed[0]] == 255:
            cv2.floodFill(mask, flood_mask, seed, 0)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return None

    contour = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(contour)
    if area < 0.03 * gray.size or area > 0.9 * gray.size:
        return None

    points = contour[:, 0, :].T

    # Running into the sides or the bottom means the box is cutting the drop;
    # leave that to the gradient detector and its warning.
    if (points[0].min() <= 2 or points[0].max() >= width - 3
            or points[1].max() >= height - 3):
        return None

    return points.astype(int)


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
    """Locate the drop apex and the radius of curvature there.

    The apex is found from the geometry of the outline itself: the silhouette is
    symmetric about a nearly straight axis, so the axis is fitted through the
    midpoint of each row, and the apex is the end of that axis where the drop is
    widest (a pendant drop is narrow at the neck and round at the apex). The
    radius comes from a trimmed circle fit around that end only.

    The previous implementation fitted a circle to the whole outline and then
    guessed which part of it was the "bowl"; with a closed or lopsided contour
    that guess landed on the wrong place, which seeded the Young-Laplace fit with
    a bad apex and radius — the fit then converged somewhere else entirely.
    """
    x = np.asarray(data[0], dtype=float)
    y = np.asarray(data[1], dtype=float)

    if x.size < 20 or y.size < 20:
        return None

    # Symmetry axis: midpoint between the leftmost and rightmost outline point of
    # each row, fitted with a straight line (trimmed, so stray points do not pull
    # the axis away).
    row = np.round(y).astype(np.int64)
    midpoints = []
    levels = []

    for level in np.unique(row):
        sel = row == level
        if sel.sum() >= 2:
            midpoints.append(0.5 * (x[sel].min() + x[sel].max()))
            levels.append(float(level))

    if len(midpoints) < 8:
        return None

    midpoints = np.asarray(midpoints)
    levels = np.asarray(levels)

    slope, intercept = np.polyfit(levels, midpoints, 1)
    for _ in range(3):
        residual = np.abs(midpoints - (slope * levels + intercept))
        spread = np.median(residual)
        keep = residual <= max(1.5, 2.5 * spread)
        if keep.sum() < 8:
            break
        slope, intercept = np.polyfit(levels[keep], midpoints[keep], 1)

    origin_x, origin_y = intercept, 0.0
    norm = math.hypot(slope, 1.0)
    along = np.array([slope, 1.0]) / norm      # down the axis
    across = np.array([1.0, -slope]) / norm    # perpendicular to it

    s = (x - origin_x) * along[0] + (y - origin_y) * along[1]
    r = (x - origin_x) * across[0] + (y - origin_y) * across[1]

    span = s.max() - s.min()
    if span <= 4:
        return None

    # Which end is the apex: for a pendant drop the widest part of the silhouette
    # sits nearer the apex than the neck, so take the end closer to it.
    widest_index = int(np.argmax(np.abs(r)))
    widest_s = s[widest_index]

    if abs(s.max() - widest_s) > abs(s.min() - widest_s):
        along = -along
        across = -across
        s = -s

    # Only the rounded cap around the apex: taking a fraction of the drop's
    # *height* instead would include the straight flanks, and a nearly straight
    # arc fits a circle of enormous radius — which is exactly the seed that made
    # the Young-Laplace fit diverge (bond numbers of 6, negative volumes).
    half_width = float(np.abs(r).max())
    if half_width <= 1:
        return None

    apex_band = (s >= s.max() - 1.2 * half_width) & (np.abs(r) <= 0.9 * half_width)
    if apex_band.sum() < 10:
        return None

    arc_r = r[apex_band]
    arc_s = s[apex_band]

    center_r, center_s, radius = _fit_circle_trimmed(arc_r, arc_s)
    if radius is None or not np.isfinite(radius) or radius <= 1:
        return None

    # An apex radius larger than the drop itself is not a drop any more.
    if radius > 3.0 * half_width:
        radius = half_width

    # 'along' points from the neck towards the apex, so the apex is the point of
    # that circle furthest along the axis, not the nearest.
    apex_x = origin_x + (center_s + radius) * along[0]
    apex_y = origin_y + (center_s + radius) * along[1]

    rotation = math.atan2(slope, 1.0)

    return Vector2(apex_x, apex_y), float(radius), float(rotation)


def _fit_circle_trimmed(r: np.ndarray, s: np.ndarray):
    """Algebraic circle fit, repeated on the closest 80% of the points."""
    keep = np.ones(len(r), dtype=bool)

    center_r = center_s = 0.0
    radius = 0.0

    for _ in range(3):
        rr = r[keep]
        ss = s[keep]
        if len(rr) < 8:
            return None, None, None

        matrix = np.column_stack((rr, ss, np.ones_like(rr)))
        solution, *_ = np.linalg.lstsq(matrix, rr ** 2 + ss ** 2, rcond=None)

        center_r = solution[0] / 2.0
        center_s = solution[1] / 2.0
        radius = math.sqrt(max(solution[2] + center_r ** 2 + center_s ** 2, 1e-12))

        deviation = np.abs(np.hypot(r - center_r, s - center_s) - radius)
        limit = np.quantile(deviation, 0.8)
        keep = deviation <= max(limit, 1e-6)

    return center_r, center_s, radius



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
