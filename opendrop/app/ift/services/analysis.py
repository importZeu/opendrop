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


import asyncio
import math
import time
from asyncio import Future
from enum import Enum
from typing import Optional
from injector import inject, Injector

import numpy as np

from opendrop.app.common.services.acquisition import InputImage
from .features import (
    PendantFeatures,
    PendantFeaturesParamsFactory,
    PendantFeaturesService,
)
from .quantities import PendantPhysicalParamsFactory
from .younglaplace import YoungLaplaceFitService, YoungLaplaceFitResult

from opendrop.utility.bindable import AccessorBindable, VariableBindable
from opendrop.geometry import Vector2


PI = math.pi


class PendantAnalysisService:
    @inject
    def __init__(self, *, injector: Injector) -> None:
        self._injector = injector

    def analyse(self, image: InputImage, features_params=None, physical_params=None) -> 'PendantAnalysisJob':
        return self._injector.create_object(
            PendantAnalysisJob,
            {
                'input_image': image,
                'features_params': features_params,
                'physical_params': physical_params,
            },
        )


class PendantAnalysisJob:
    class Status(Enum):
        WAITING_FOR_IMAGE = ('Waiting for image', False)
        EXTRACTING_FEATURES = ('Extracting features', False)
        FITTING = ('Fitting', False)
        FINISHED = ('Finished', True)
        CANCELLED = ('Cancelled', True)

        def __init__(self, display_name: str, is_terminal: bool) -> None:
            self.display_name = display_name
            self.is_terminal = is_terminal

        def __str__(self) -> str:
            return self.display_name

    @inject
    def __init__(
            self,
            input_image: InputImage,
            features_params=None,
            physical_params=None,
            *,
            physical_params_factory: PendantPhysicalParamsFactory,
            features_params_factory: PendantFeaturesParamsFactory,
            features_service: PendantFeaturesService,
            ylfit_service: YoungLaplaceFitService,
    ) -> None:
        self._loop = asyncio.get_event_loop()

        self._features_params = features_params
        self._physical_params = physical_params
        self._features_params_factory = features_params_factory
        self._physical_params_factory = physical_params_factory

        self._features_service = features_service
        self._ylfit_service = ylfit_service

        self._time_start = time.time()
        self._time_end = math.nan

        self._input_image = input_image

        #: Path of the image file this analysis was made from, if applicable.
        self.source_path = getattr(input_image, 'source_path', None)

        self._status = self.Status.WAITING_FOR_IMAGE
        self.bn_status = AccessorBindable(
            getter=self._get_status,
            setter=self._set_status,
        )

        self._image = None  # type: Optional[np.ndarray]
        # The time (in Unix time) that the image was captured.
        self._image_timestamp = math.nan  # type: float

        self.bn_image = AccessorBindable(self._get_image)
        self.bn_image_timestamp = AccessorBindable(self._get_image_timestamp)

        # Attributes from YoungLaplaceFitter
        self.bn_bond_number = VariableBindable(math.nan)
        self.bn_apex_coords_px = VariableBindable(Vector2(math.nan, math.nan))
        self.bn_apex_radius_px = VariableBindable(math.nan)
        self.bn_rotation = VariableBindable(math.nan)
        self.bn_drop_profile_fit = VariableBindable(None)
        self.bn_residuals = VariableBindable(None)
        self.bn_arclengths = VariableBindable(None)

        # Attributes from PhysicalPropertiesCalculator
        self.bn_interfacial_tension = VariableBindable(math.nan)
        self.bn_volume = VariableBindable(math.nan)
        self.bn_surface_area = VariableBindable(math.nan)
        self.bn_apex_radius = VariableBindable(math.nan)
        self.bn_worthington = VariableBindable(math.nan)

        # Attributes from FeatureExtractor
        self.bn_drop_region = VariableBindable(None)
        self.bn_needle_region = VariableBindable(None)
        self.bn_canny_min = VariableBindable(None)
        self.bn_canny_max = VariableBindable(None)
        self.bn_drop_profile_extract = VariableBindable(None)
        self.bn_needle_width_px = VariableBindable(math.nan)

        self.bn_is_done = AccessorBindable(getter=self._get_is_done)
        self.bn_is_cancelled = AccessorBindable(getter=self._get_is_cancelled)
        self.bn_progress = AccessorBindable(self._get_progress)
        self.bn_time_start = AccessorBindable(self._get_time_start)
        self.bn_time_est_complete = AccessorBindable(self._get_time_est_complete)

        self.bn_status.on_changed.connect(self.bn_is_done.poke)
        self.bn_status.on_changed.connect(self.bn_progress.poke)

        self._loop.create_task(self._input_image.read()).add_done_callback(self._input_image_read_done)

        self._features = None
        self._ylfit = None

    def _input_image_read_done(self, read_task: Future) -> None:
        if read_task.cancelled():
            self.cancel()
            return

        if self.bn_is_done.get():
            return

        image, image_timestamp = read_task.result()
        self._image_ready(image, image_timestamp)

    def _image_ready(self, image: np.ndarray, image_timestamp: float) -> None:
        assert self._image is None

        self._image = image
        self._image_timestamp = image_timestamp

        # Set given image to be readonly to prevent introducing some accidental bugs.
        self._image.flags.writeable = False

        features_params = self._features_params or self._features_params_factory.create()
        self._used_features_params = features_params
        self.bn_drop_region.set(features_params.drop_region)
        self.bn_needle_region.set(features_params.needle_region)
        self.bn_canny_max.set(features_params.thresh2)
        self.bn_canny_min.set(features_params.thresh1)

        from opendrop.utility.diagnostics import log
        log('job: drop_region={} needle_region={} thresh=({}, {})'.format(
            features_params.drop_region, features_params.needle_region,
            features_params.thresh1, features_params.thresh2,
        ))

        self._features = self._features_service.extract(image, features_params)
        self._features.add_done_callback(self._features_done)

        self.bn_image.poke()
        self.bn_image_timestamp.poke()

        self.bn_status.set(self.Status.EXTRACTING_FEATURES)

    def _write_dump(self, suffix: str, features, extra: dict) -> None:
        """Save the outline and the numbers so the calculation can be audited."""
        try:
            import os as _os

            from opendrop.utility import dump

            name = _os.path.basename(getattr(self, 'source_path', None) or 'image')
            physical = self._physical_params or self._physical_params_factory.create()

            payload = dump.analysis_payload(
                index=0,
                image_name=name,
                drop_points=getattr(self, '_used_drop_points', None),
                features=features,
                features_params=getattr(self, '_used_features_params', None),
                physical=physical,
                extra=extra,
            )
            dump.write(name + suffix, payload)
        except Exception:
            pass

    def _estimate_from_outline(self, points: np.ndarray):
        """Bond, R0 and tension from the outline alone (own fit, see laplace_fit)."""
        from opendrop.app.ift.services.laplace_fit import interfacial_tension
        from opendrop.utility.diagnostics import log

        try:
            physical = self._physical_params or self._physical_params_factory.create()
            pixel_scale = float(physical.pixel_scale or 0.0)
            pixel_size = 1.0 / pixel_scale if pixel_scale > 0 else float('nan')
            delta_density = abs(float(physical.drop_density) - float(physical.continuous_density))

            estimate = interfacial_tension(
                points, pixel_size, delta_density, float(physical.gravity),
            )
        except Exception:
            return None

        if estimate is None:
            log('job: estimativa pelo contorno não se aplicou')
            return None

        log('job: estimativa própria — bond={:.4f} R0={:.1f}px rms={:.2f}px IFT={:.2f} mN/m'.format(
            estimate['bond'], estimate['r0_px'], estimate['rms_px'], 1e3 * estimate['ift']))

        self.bn_bond_number.set(estimate['bond'])
        self.bn_interfacial_tension.set(estimate['ift'])

        return estimate

    def _features_done(self, fut: asyncio.Future) -> None:
        features: PendantFeatures

        if fut.cancelled():
            self.cancel()
            return
        try:
            features = fut.result()
        except Exception as e:
            raise e

        self.bn_drop_profile_extract.set(features.drop_points.T)
        self.bn_needle_width_px.set(features.needle_diameter)

        from opendrop.utility.diagnostics import log
        try:
            pts = features.drop_points
            log('job: {} pontos de contorno, x=[{:.0f},{:.0f}] y=[{:.0f},{:.0f}] apex={} raio={}'.format(
                pts.shape[1],
                pts[0].min(), pts[0].max(), pts[1].min(), pts[1].max(),
                features.drop_apex, features.drop_radius,
            ))

            # A contour that runs into the edge of the box means the box is
            # cutting the drop, which is the classic cause of a nonsense fit.
            region = getattr(self, '_used_features_params', None)
            region = getattr(region, 'drop_region', None)
            if region is not None and pts.shape[1] > 0:
                hits = (
                    (pts[0] <= region.x0 + 1) | (pts[0] >= region.x1 - 1) |
                    (pts[1] <= region.y0 + 1) | (pts[1] >= region.y1 - 1)
                )
                if hits.any():
                    log('aviso: contorno encostando na borda da caixa -> caixa cortando a gota')
        except Exception:
            log('job: não consegui resumir o contorno')

        self._used_drop_points = features.drop_points

        self._own_estimate = self._estimate_from_outline(features.drop_points)

        self._write_dump('', features, {
            'estimate': self._own_estimate,
            'contour_points_count': int(features.drop_points.shape[1]),
        })

        fit_points = _clean_contour(features.drop_points)
        try:
            log('contorno para o ajuste: {} de {} pontos'.format(
                fit_points.shape[1], features.drop_points.shape[1]))
        except Exception:
            pass

        try:
            self._ylfit = self._ylfit_service.fit(fit_points)
            self._ylfit.add_done_callback(self._ylfit_done)
        except Exception as error:
            log('job: ajuste original falhou ({}); usando a estimativa do contorno'.format(error))
            self.bn_status.set(self.Status.FINISHED)

        self.bn_status.set(self.Status.FITTING)

    def _ylfit_done(self, fut: asyncio.Future) -> None:
        result: YoungLaplaceFitResult

        if fut.cancelled():
            self.cancel()
            return
        try:
            result = fut.result()
        except Exception as e:
            raise e

        physical_params = self._physical_params or self._physical_params_factory.create()
        drop_density = physical_params.drop_density
        continuous_density = physical_params.continuous_density
        needle_diameter = physical_params.needle_diameter
        pixel_scale = physical_params.pixel_scale or np.nan
        gravity = physical_params.gravity

        radius_px = result.radius
        bond = float(result.bond)


        apex_x = result.apex_x
        apex_y = result.apex_y
        rotation = result.rotation
        residuals = result.residuals
        closest = result.closest
        arclengths = result.arclengths
        surface_area_px = result.surface_area
        volume_px = result.volume

        # Keep rotation angle between -90 to 90 degrees.
        rotation = (rotation + np.pi/2) % np.pi - np.pi/2

        needle_diameter_px = self.bn_needle_width_px.get()

        from opendrop.utility.diagnostics import log
        log('job: needle_px={} pixel_scale={} bond={} radius_px={}'.format(
            needle_diameter_px, pixel_scale, result.bond, radius_px,
        ))

        # A needle width that is not a plausible number of pixels is worse than
        # no calibration at all: it multiplies every result by a garbage factor.
        if needle_diameter_px is not None and (
                not np.isfinite(needle_diameter_px) or needle_diameter_px < 2):
            log('job: needle_px inválido ({}), ignorando'.format(needle_diameter_px))
            needle_diameter_px = None

        if needle_diameter_px is not None or np.isfinite(pixel_scale):
            if np.isfinite(pixel_scale):
                px_size = 1/pixel_scale
            else:
                px_size = needle_diameter/needle_diameter_px

            delta_density = abs(drop_density - continuous_density)

            radius = radius_px * px_size
            surface_area = surface_area_px * px_size**2
            volume = volume_px * px_size**3
            ift = delta_density * gravity * radius**2 / bond
            
            if needle_diameter is not None:
                worthington = (delta_density * gravity * volume) / (PI * ift * needle_diameter)
            else:
                worthington = math.nan
        else:
            radius = math.nan
            surface_area = math.nan
            volume = math.nan
            ift = math.nan
            worthington = math.nan

        if getattr(self, '_own_estimate', None) is None:
            self.bn_bond_number.set(bond)
        self.bn_apex_coords_px.set(Vector2(apex_x, apex_y))
        self.bn_apex_radius_px.set(radius_px)
        self.bn_rotation.set(rotation)
        self.bn_residuals.set(residuals)
        self.bn_arclengths.set(arclengths)
        self.bn_drop_profile_fit.set(closest.T[np.argsort(arclengths)])

        self.bn_apex_radius.set(radius)
        self.bn_surface_area.set(surface_area)
        self.bn_volume.set(volume)
        if getattr(self, '_own_estimate', None) is None:
            self.bn_interfacial_tension.set(ift)
        self.bn_worthington.set(worthington)

        self._write_dump('-fit', self._features if self._features is not None else None, {
            'stock': {
                'bond': float(bond),
                'radius_px': float(radius_px),
                'apex': [float(apex_x), float(apex_y)],
                'rotation': float(rotation),
                'objective': float(result.objective),
                'volume_px3': float(volume_px),
                'surface_area_px2': float(surface_area_px),
                'ift_mN_m': float(1e3 * ift) if np.isfinite(ift) else None,
            },
            'estimate': getattr(self, '_own_estimate', None),
        })

        self.bn_status.set(self.Status.FINISHED)

    def cancel(self) -> None:
        if self.bn_status.get().is_terminal:
            # This is already at the end of its life.
            return

        if self.bn_status.get() is self.Status.WAITING_FOR_IMAGE:
            self._input_image.cancel()

        if self._features is not None:
            self._features.cancel()

        if self._ylfit is not None:
            self._ylfit.cancel()

        self.bn_status.set(self.Status.CANCELLED)

    def _get_status(self) -> Status:
        return self._status

    def _set_status(self, new_status: Status) -> None:
        self._status = new_status
        self.bn_is_cancelled.poke()

        if new_status.is_terminal:
            self._time_end = time.time()

    def _get_image(self) -> Optional[np.ndarray]:
        return self._image

    def _get_image_timestamp(self) -> float:
        return self._image_timestamp

    def _get_is_done(self) -> bool:
        return self.bn_status.get().is_terminal

    def _get_is_cancelled(self) -> bool:
        return self.bn_status.get() is self.Status.CANCELLED

    def _get_progress(self) -> float:
        if self.bn_is_done.get():
            return 1
        else:
            return 0

    def _get_time_start(self) -> float:
        return self._time_start

    def _get_time_est_complete(self) -> float:
        if self._input_image is None:
            return math.nan

        return self._input_image.est_ready

    def calculate_time_elapsed(self) -> float:
        time_start = self._time_start

        if math.isfinite(self._time_end):
            time_elapsed = self._time_end - time_start
        else:
            time_now = time.time()
            time_elapsed = time_now - time_start

        return time_elapsed

    def calculate_time_remaining(self) -> float:
        if self.bn_is_done.get():
            return 0

        time_est_complete = self.bn_time_est_complete.get()
        time_now = time.time()
        time_remaining = time_est_complete - time_now

        return time_remaining

    @property
    def is_image_replicated(self) -> bool:
        return self._input_image.is_replicated


def _trim_to_shoulder(points: np.ndarray) -> np.ndarray:
    """Drop the neck (and whatever the box cut above it) from the profile.

    The fit describes a pendant drop from its apex up both flanks. The neck — the
    narrow part where the drop hangs from the needle — is not part of that
    profile, and neither is the closure of a contour that the box cut across the
    top; including them drags the optimiser to a straight line with bond ~20.

    Trimming at the widest row instead is worse: the bottom cap alone is matched
    almost perfectly by a sphere, so the bond number collapses to ~0 and the
    interfacial tension explodes. So the cut is only made when there really is a
    narrow neck above the equator, and then it is placed just below it.
    """
    x, y = points

    if x.size == 0:
        return points

    rows = np.round(y).astype(np.int64)
    widths = {}

    for row in np.unique(rows):
        widths[int(row)] = float(np.ptp(x[rows == row]))

    if not widths:
        return points

    widest_row = max(widths, key=widths.get)
    widest_width = widths[widest_row]

    if widest_width <= 0:
        return points

    above = [(row, width) for row, width in widths.items() if row < widest_row]
    if not above:
        return points

    neck_row, neck_width = min(above, key=lambda item: item[1])

    # Only a genuine neck is removed — a narrow band well above the widest part.
    if neck_width > 0.6 * widest_width:
        return points

    cutoff = neck_row + 0.05 * float(y.max() - neck_row)
    keep = y >= cutoff

    if keep.sum() < 0.5 * x.size:
        return points

    return np.array([x[keep], y[keep]])


def _clean_contour(points: np.ndarray) -> np.ndarray:
    """Keep only the outer silhouette of the drop, row by row.

    The edge detector also finds edges *inside* the drop — a specular reflection,
    a bubble, the needle shadow — and those extra points are what make the
    Young-Laplace fit give up (``Parameter estimation failed``) or converge to a
    nonsense shape. For every row of the box, only the leftmost and the rightmost
    edge point can belong to the outline, so everything in between is dropped.

    Rows that belong to the neck (much narrower than the widest row, above it)
    are dropped as well: they are not part of the profile between apex and
    equator.
    """
    x = np.asarray(points[0], dtype=float)
    y = np.asarray(points[1], dtype=float)

    if x.size < 10:
        return points

    rows = np.round(y).astype(np.int64)

    outline_x = []
    outline_y = []

    widths = {}

    for row in np.unique(rows):
        selected = rows == row
        row_x = x[selected]
        left = float(row_x.min())
        right = float(row_x.max())

        widths[int(row)] = right - left

        outline_x.extend((left, right))
        outline_y.extend((float(row), float(row)))

    if not widths:
        return points

    widest_row = max(widths, key=widths.get)
    widest_width = widths[widest_row]

    cleaned_x = []
    cleaned_y = []

    for px, py in zip(outline_x, outline_y):
        row = int(py)
        if row < widest_row and widths.get(row, widest_width) < 0.5 * widest_width:
            continue  # neck
        cleaned_x.append(px)
        cleaned_y.append(py)

    cleaned = np.array([cleaned_x, cleaned_y])

    if cleaned.shape[1] < 20:
        return points

    return cleaned
