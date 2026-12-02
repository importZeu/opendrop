# Copyright © 2020, Joseph Berry, Rico Tabor (opendrop.dev@gmail.com)
# OpenDrop is released under the GNU GPL License. You are free to
# modify and distribute the code, but always under the same license
#
# If you use this software in your research, please cite the following
# journal articles:
#
# J. D. Berry, M. J. Neeson, R. R. Dagastine, D. Y. C. Chan and
# R. F. Tabor, Measurement of surface and interfacial tension using
# pendant drop tensiometry. Journal of Colloid and Interface Science 454
# (2015) 226–237. https://doi.org/10.1016/j.jcis.2015.05.012
#
# E. Huang, T. Denning, A. Skoufis, J. Qi, R. R. Dagastine, R. F. Tabor
# and J. D. Berry, OpenDrop: Open-source software for pendant drop
# tensiometry & contact angle measurements, submitted to the Journal of
# Open Source Software
#
# These citations help us not only to understand who is using and
# developing OpenDrop, and for what purpose, but also to justify
# continued development of this code and other open source resources.
#
# OpenDrop is distributed WITHOUT ANY WARRANTY; without even the
# implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR
# PURPOSE.  See the GNU General Public License for more details.  You
# should have received a copy of the GNU General Public License along
# with this software.  If not, see <https://www.gnu.org/licenses/>.

"""Image rotation and contrast adjustment.

Rotation is expressed in degrees, **clockwise**. It is split into whole quarter
turns (applied exactly, without resampling) plus a remainder smaller than 90°
which is resampled once. Image coordinates are ``(x, y)`` with ``x`` the column,
``y`` the row, and the image having shape ``(height, width)``.
"""

import math
from typing import Tuple

import cv2
import numpy as np

from opendrop.geometry import Rect2


def transpose_image(image: np.ndarray, quarters: int) -> np.ndarray:
    """Rotate by whole quarter turns, losslessly."""
    quarters = int(quarters) % 4
    if quarters == 0:
        return np.array(image, copy=True)

    # np.rot90 rotates counter-clockwise, hence the negation.
    return np.ascontiguousarray(np.rot90(image, k=-quarters))


def _warp_rotate(image: np.ndarray, degrees: float) -> np.ndarray:
    """Rotate by an arbitrary angle about the image centre, keeping the size."""
    height, width = image.shape[:2]
    centre = (width / 2.0 - 0.5, height / 2.0 - 0.5)

    # cv2 rotates anticlockwise for positive angles, we want clockwise.
    matrix = cv2.getRotationMatrix2D(centre, -degrees, 1.0)

    return cv2.warpAffine(
        image,
        matrix,
        (width, height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )


def rotate_image(image: np.ndarray, degrees: float) -> np.ndarray:
    """Rotate ``image`` clockwise by ``degrees``."""
    degrees = float(degrees)

    # Truncate, so that the remainder stays in (-90, 90).
    quarters = int(degrees / 90.0)
    remainder = degrees - 90.0 * quarters

    rotated = transpose_image(image, quarters)

    if abs(remainder) > 1e-9:
        rotated = _warp_rotate(rotated, remainder)

    return rotated


def adjust_contrast(image: np.ndarray, contrast: float) -> np.ndarray:
    """Scale contrast about mid-grey: ``contrast > 1`` increases contrast."""
    if abs(contrast - 1.0) < 1e-9:
        return np.array(image, copy=True)

    scaled = (image.astype(np.float32) - 128.0) * contrast + 128.0

    return np.clip(scaled, 0, 255).astype(image.dtype)


def adjust_image(image: np.ndarray, rotation: float = 0.0, contrast: float = 1.0) -> np.ndarray:
    """Rotate, then adjust the contrast of, ``image``."""
    adjusted = rotate_image(image, rotation)

    if abs(contrast - 1.0) > 1e-9:
        adjusted = adjust_contrast(adjusted, contrast)

    return np.ascontiguousarray(adjusted)


def _quarter_turn_point(x: float, y: float, quarters: int, height: int, width: int) -> Tuple[float, float]:
    quarters = int(quarters) % 4

    if quarters == 0:
        return x, y
    elif quarters == 1:
        return height - 1 - y, x
    elif quarters == 2:
        return width - 1 - x, height - 1 - y
    else:
        return y, width - 1 - x


def rotate_point(x: float, y: float, quarters: int, height: int, width: int) -> Tuple[float, float]:
    """Map a point of an image of shape ``(height, width)`` through whole
    quarter turns clockwise."""
    return _quarter_turn_point(x, y, quarters, height, width)


def _centre_rotate_point(x: float, y: float, degrees: float, height: int, width: int) -> Tuple[float, float]:
    """Map a point through the same centre-based rotation used for the pixels."""
    cx = width / 2.0 - 0.5
    cy = height / 2.0 - 0.5

    theta = math.radians(float(degrees))
    cos, sin = math.cos(theta), math.sin(theta)

    dx, dy = x - cx, y - cy

    return cx + dx * cos - dy * sin, cy + dx * sin + dy * cos


def rotate_rect_by_angle(rect: Rect2, degrees: float, height: int, width: int) -> Rect2:
    """Map an axis-aligned rectangle through the same rotation as the image.

    Returns the bounding box of the rotated rectangle, clamped to the new image
    bounds (the image size only changes for whole quarter turns).
    """
    degrees = float(degrees)

    quarters = int(degrees / 90.0)
    remainder = degrees - 90.0 * quarters

    quarters %= 4

    corners = [
        (rect.x0, rect.y0),
        (rect.x1, rect.y0),
        (rect.x0, rect.y1),
        (rect.x1, rect.y1),
    ]

    if quarters == 0:
        new_height, new_width = height, width
        mapped = corners
    else:
        # Quarter turns swap the image dimensions for odd numbers of turns.
        new_height, new_width = (width, height) if quarters % 2 else (height, width)
        mapped = [_quarter_turn_point(x, y, quarters, height, width) for x, y in corners]

    if abs(remainder) > 1e-9:
        mapped = [_centre_rotate_point(x, y, remainder, new_height, new_width) for x, y in mapped]

    xs = [p[0] for p in mapped]
    ys = [p[1] for p in mapped]

    # Round outwards so the box is guaranteed to contain the rotated region.
    return Rect2(
        x0=int(max(0, math.floor(min(xs)))),
        y0=int(max(0, math.floor(min(ys)))),
        x1=int(min(new_width - 1, math.ceil(max(xs)))),
        y1=int(min(new_height - 1, math.ceil(max(ys)))),
    )


def zoom_box(width: int, height: int, factor: float, anchor=None):
    """Return the crop ``(x0, y0, width, height)`` used to zoom by ``factor``.

    The crop is centred on ``anchor`` (default: the image centre), clamped so it
    stays inside the image, and then scaled back up to the original size — so a
    zoomed image keeps its dimensions and the geometry scales linearly.
    """
    factor = max(1.0, float(factor))

    box_width = max(1.0, width / factor)
    box_height = max(1.0, height / factor)

    if anchor is None:
        anchor = (width / 2.0, height / 2.0)

    x0 = min(max(0.0, anchor[0] - box_width / 2.0), width - box_width)
    y0 = min(max(0.0, anchor[1] - box_height / 2.0), height - box_height)

    return x0, y0, box_width, box_height


def zoom_image(image: np.ndarray, factor: float, anchor=None) -> np.ndarray:
    """Crop about ``anchor`` and scale up by ``factor``, keeping the image size."""
    if abs(factor - 1.0) < 1e-9:
        return np.array(image, copy=True)

    height, width = image.shape[:2]
    x0, y0, box_width, box_height = zoom_box(width, height, factor, anchor)

    ix0, iy0 = int(round(x0)), int(round(y0))
    ix1, iy1 = int(round(x0 + box_width)), int(round(y0 + box_height))

    crop = image[iy0:iy1, ix0:ix1]
    if crop.size == 0:
        return np.array(image, copy=True)

    return cv2.resize(crop, (width, height), interpolation=cv2.INTER_CUBIC)


def zoom_rect(rect: Rect2, factor: float, anchor, height: int, width: int) -> Rect2:
    """Map a rectangle through :func:`zoom_image`."""
    x0, y0, box_width, box_height = zoom_box(width, height, factor, anchor)

    scale_x = width / box_width
    scale_y = height / box_height

    return Rect2(
        x0=int(max(0, min(width - 1, round((rect.x0 - x0) * scale_x)))),
        y0=int(max(0, min(height - 1, round((rect.y0 - y0) * scale_y)))),
        x1=int(max(0, min(width - 1, round((rect.x1 - x0) * scale_x)))),
        y1=int(max(0, min(height - 1, round((rect.y1 - y0) * scale_y)))),
    )
