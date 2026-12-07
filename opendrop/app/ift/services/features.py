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
from concurrent.futures.process import ProcessPoolExecutor
from injector import inject
from typing import Optional

from gi.repository import GObject
import numpy as np

from opendrop.utility.bindable import VariableBindable
from opendrop.geometry import Rect2
from opendrop.features.pendant import PendantFeatures, extract_pendant_features


__all__ = (
    'PendantFeaturesParams',
    'PendantFeatures',
    'PendantFeaturesParamsFactory',
    'PendantFeaturesService',
)


def _region_from_list(values) -> Optional[Rect2[int]]:
    """Rebuild a rectangle saved as ``[x0, y0, x1, y1]``."""
    if not values or len(values) != 4:
        return None

    x0, y0, x1, y1 = (int(v) for v in values)

    return Rect2(
        x0=min(x0, x1), y0=min(y0, y1),
        x1=max(x0, x1), y1=max(y0, y1),
    )


class PendantFeaturesParamsFactory(GObject.Object):
    _drop_region: Optional[Rect2[int]] = None
    _needle_region: Optional[Rect2[int]] = None
    _exclude_region: Optional[Rect2[int]] = None
    _thresh1 = 80.0
    _thresh2 = 160.0

    def __init__(self) -> None:
        super().__init__()

        # Regions are per image: index -> (drop_region, needle_region). The
        # properties below always show the entry of the image being displayed.
        self._regions_by_index = {}  # type: dict
        self._excludes_by_index = {}  # type: dict
        self._current_index = 0

    def set_current_index(self, index: int) -> None:
        """Show the regions belonging to ``index`` (called as the user navigates)."""
        try:
            index = int(index)
        except (TypeError, ValueError):
            return

        if index < 0 or index == self._current_index:
            return

        self._remember_current_regions()
        self._current_index = index
        self._restore_current_regions()

        from opendrop.utility.diagnostics import log
        log('regiões: trocou para o índice {}'.format(index))

    def _remember_current_regions(self) -> None:
        self._regions_by_index[self._current_index] = (
            self._drop_region, self._needle_region, self._exclude_region)

    def _restore_current_regions(self) -> None:
        drop_region, needle_region, exclude_region = self._regions_by_index.get(
            self._current_index, (None, None, None),
        )

        if (drop_region is self._drop_region and needle_region is self._needle_region
                and exclude_region is self._exclude_region):
            return

        # Assign through the properties, not the private attributes: the drawn
        # rectangles in the canvas are bound to the property notifications, so
        # writing '_drop_region' alone cleared nothing on screen.
        self.drop_region = drop_region
        self.needle_region = needle_region
        self.exclude_region = exclude_region
        self.exclude_regions = tuple(exclude_regions or ())

        from opendrop.utility.diagnostics import log
        log('regiões: índice {} -> gota={} agulha={} excluir={}'.format(
            self._current_index, drop_region, needle_region, exclude_region,
        ))

    def add_exclude_region(self, region: Optional[Rect2[int]]) -> None:
        """Accumulate one more box to ignore in the current image."""
        if region is None:
            return

        boxes = self._excludes_by_index.setdefault(self._current_index, [])
        boxes.append(region)

        self.changed.emit()

    def clear_exclude_regions(self) -> None:
        """Forget every box to ignore in the current image."""
        if self._excludes_by_index.pop(self._current_index, None) is None:
            return

        self._exclude_region = None
        self.changed.emit()

    def exclude_regions_for_current(self):
        return tuple(self._excludes_by_index.get(self._current_index, ()))

    def export_state(self) -> dict:
        """Regions and thresholds, in a form that can be written to JSON."""
        self._remember_current_regions()

        regions = {}
        for index, (drop_region, needle_region, exclude_region) in self._regions_by_index.items():
            if drop_region is None and needle_region is None and exclude_region is None:
                continue
            regions[str(index)] = {
                'drop': None if drop_region is None else [
                    int(drop_region.x0), int(drop_region.y0),
                    int(drop_region.x1), int(drop_region.y1),
                ],
                'needle': None if needle_region is None else [
                    int(needle_region.x0), int(needle_region.y0),
                    int(needle_region.x1), int(needle_region.y1),
                ],
                'exclude': None if exclude_region is None else [
                    int(exclude_region.x0), int(exclude_region.y0),
                    int(exclude_region.x1), int(exclude_region.y1),
                ],
            }

        return {
            'regions': regions,
            'thresh1': float(self._thresh1),
            'thresh2': float(self._thresh2),
            'excludes': {
                str(index): [
                    [int(box.x0), int(box.y0), int(box.x1), int(box.y1)]
                    for box in boxes
                ]
                for index, boxes in self._excludes_by_index.items()
            },
            'current_index': int(self._current_index),
        }

    def import_state(self, state: dict) -> None:
        """Put back regions and thresholds saved by :meth:`export_state`."""
        regions = {}

        for key, value in (state.get('regions') or {}).items():
            try:
                index = int(key)
            except (TypeError, ValueError):
                continue

            regions[index] = (
                _region_from_list(value.get('drop')),
                _region_from_list(value.get('needle')),
                _region_from_list(value.get('exclude')),
            )

        self._regions_by_index = regions

        excludes = {}
        for key, boxes in (state.get('excludes') or {}).items():
            try:
                index = int(key)
            except (TypeError, ValueError):
                continue
            boxes_out = []
            for values in boxes or []:
                box = _region_from_list(values)
                if box is not None:
                    boxes_out.append(box)
            if boxes_out:
                excludes[index] = boxes_out

        self._excludes_by_index = excludes
        self._current_index = int(state.get('current_index') or 0)

        if 'thresh1' in state:
            self._thresh1 = float(state['thresh1'])
        if 'thresh2' in state:
            self._thresh2 = float(state['thresh2'])

        self._drop_region, self._needle_region, self._exclude_region = (None, None, None)
        self._restore_current_regions()

    def params_for_index(self, index: int) -> 'PendantFeaturesParams':
        """Snapshot of the parameters for one image, used when analysing it."""
        self._remember_current_regions()

        drop_region, needle_region, exclude_region = self._regions_by_index.get(
            int(index), (None, None, None),
        )

        return PendantFeaturesParams(
            drop_region=drop_region,
            needle_region=needle_region,
            exclude_region=exclude_region,
            exclude_regions=self.exclude_regions_for_current(),
            thresh1=self._thresh1,
            thresh2=self._thresh2,
        )

    def create(self) -> 'PendantFeaturesParams':
        return PendantFeaturesParams(
            drop_region=self._drop_region,
            needle_region=self._needle_region,
            exclude_region=self._exclude_region,
            exclude_regions=self.exclude_regions_for_current(),
            thresh1=self._thresh1,
            thresh2=self._thresh2,
        )

    @GObject.Signal
    def changed(self) -> None:
        """Emitted when edge detection parameters are changed."""

    @GObject.Property
    def thresh1(self) -> float:
        return self._thresh1

    @thresh1.setter
    def thresh1(self, value: float) -> None:
        self._thresh1 = value
        self.changed.emit()

    @GObject.Property
    def thresh2(self) -> float:
        return self._thresh2

    @thresh2.setter
    def thresh2(self, value: float) -> None:
        self._thresh2 = value
        self.changed.emit()

    @GObject.Property
    def drop_region(self) -> Optional[Rect2[int]]:
        return self._drop_region

    @drop_region.setter
    def drop_region(self, region: Optional[Rect2[int]]) -> None:
        self._drop_region = region
        self._regions_by_index[self._current_index] = (self._drop_region, self._needle_region)
        self.changed.emit()

    @GObject.Property
    def needle_region(self) -> Optional[Rect2[int]]:
        return self._needle_region

    @needle_region.setter
    def needle_region(self, region: Optional[Rect2[int]]) -> None:
        self._needle_region = region
        self._regions_by_index[self._current_index] = (self._drop_region, self._needle_region)
        self.changed.emit()

    @GObject.Property
    def exclude_region(self) -> Optional[Rect2[int]]:
        return self._exclude_region

    @exclude_region.setter
    def exclude_region(self, region: Optional[Rect2[int]]) -> None:
        self._exclude_region = region
        self.changed.emit()


class PendantFeaturesParams:
    """Plain Old Data structure"""

    thresh1: float
    thresh2: float
    needle_region: Optional[Rect2[int]]
    drop_region: Optional[Rect2[int]]
    exclude_region: Optional[Rect2[int]]
    exclude_regions: tuple

    def __init__(
            self,
            thresh1: float,
            thresh2: float,
            needle_region: Optional[Rect2[int]],
            drop_region: Optional[Rect2[int]],
            exclude_region: Optional[Rect2[int]] = None,
            exclude_regions=(),
    ) -> None:
        self.thresh1 = thresh1
        self.thresh2 = thresh2
        self.needle_region = needle_region
        self.drop_region = drop_region
        self.exclude_region = exclude_region


class PendantFeaturesService:
    @inject
    def __init__(self, default_params_factory: PendantFeaturesParamsFactory) -> None:
        self._executor = ProcessPoolExecutor(max_workers=1)
        self._default_params_factory = default_params_factory

        #: Most recent successfully extracted features. Used e.g. to fill the
        #: pixel scale in from the detected needle diameter.
        self.bn_last_features = VariableBindable(None)

    def extract(
            self,
            image: np.ndarray,
            params: Optional[PendantFeaturesParams] = None,
            *,
            labels: bool = False,
    ) -> asyncio.Future:
        if params is None:
            params = self._default_params_factory.create()

        cfut = self._executor.submit(
            extract_pendant_features,
            image,
            params.drop_region,
            params.needle_region,
            getattr(params, 'exclude_regions', None) or getattr(params, 'exclude_region', None),
            thresh1=params.thresh1,
            thresh2=params.thresh2,
            labels=labels,
        )

        fut = asyncio.wrap_future(cfut, loop=asyncio.get_event_loop())
        fut.add_done_callback(self._hdl_extract_done)

        return fut

    def _hdl_extract_done(self, fut: asyncio.Future) -> None:
        if fut.cancelled() or fut.exception() is not None:
            return

        features = fut.result()
        if features.needle_diameter is not None:
            self.bn_last_features.set(features)

    def destroy(self) -> None:
        self._executor.shutdown()
