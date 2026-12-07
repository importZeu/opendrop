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


import math

from gi.repository import GObject


GRAVITY = 9.81


class PendantPhysicalParams:
    """Variables are in SI units."""

    def __init__(
            self,
            drop_density: float,
            continuous_density: float,
            needle_diameter: float,
            pixel_scale: float,
            gravity: float
    ) -> None:
        self.drop_density = drop_density
        self.continuous_density = continuous_density
        self.needle_diameter = needle_diameter
        self.pixel_scale = pixel_scale
        self.gravity = gravity


class PendantPhysicalParamsFactory(GObject.GObject):
    _drop_density: float = math.nan
    _continuous_density: float = math.nan
    _needle_diameter: float = math.nan
    _pixel_scale: float = math.nan
    _gravity: float = GRAVITY

    def __init__(self) -> None:
        super().__init__()

        # The pixel scale belongs to the image it was calibrated on: a zoom, a
        # different framing or a different camera distance changes it, and using
        # one value for the whole batch scaled every volume and IFT wrongly.
        self._pixel_scale_by_index = {}  # type: dict
        self._current_index = 0

        # A value typed once and applied to the whole batch. Images with their
        # own value keep it; the rest fall back to this one.
        self._pixel_scale_all = math.nan

    @property
    def current_index(self) -> int:
        """Index of the image whose parameters are on screen."""
        return self._current_index

    def set_pixel_scale_for_all(self, pixel_scale: float) -> None:
        """Use one pixel scale for every image of the batch.

        Typing the value by hand is the quick way out when the needle
        measurement is unreliable, and with 40+ images nobody types it 40 times:
        the per-image values are dropped and this one answers for all of them.
        """
        try:
            pixel_scale = float(pixel_scale)
        except (TypeError, ValueError):
            return

        if not math.isfinite(pixel_scale) or pixel_scale <= 0:
            return

        self._pixel_scale_by_index = {}
        self._pixel_scale_all = pixel_scale
        self.pixel_scale = pixel_scale

    def set_current_index(self, index: int) -> None:
        """Show the pixel scale of the image being displayed."""
        try:
            index = int(index)
        except (TypeError, ValueError):
            return

        if index < 0 or index == self._current_index:
            return

        self._pixel_scale_by_index[self._current_index] = self._pixel_scale
        self._current_index = index

        pixel_scale = self._pixel_scale_by_index.get(index, self._pixel_scale_all)
        if pixel_scale != self._pixel_scale:
            # Assign through the property so the form's binding is notified.
            self.pixel_scale = pixel_scale

    def params_for_index(self, index: int) -> 'PendantPhysicalParams':
        """Physical parameters to use when analysing one specific image."""
        self._pixel_scale_by_index[self._current_index] = self._pixel_scale

        try:
            pixel_scale = self._pixel_scale_by_index.get(
                int(index), self._pixel_scale_all)
        except (TypeError, ValueError):
            pixel_scale = self._pixel_scale_all

        return PendantPhysicalParams(
            drop_density=self._drop_density,
            continuous_density=self._continuous_density,
            needle_diameter=self._needle_diameter,
            pixel_scale=pixel_scale,
            gravity=self._gravity,
        )

    def export_state(self) -> dict:
        """Per-image pixel scale, in a form that can be written to JSON."""
        self._pixel_scale_by_index[self._current_index] = self._pixel_scale

        scales = {}
        for index, scale in self._pixel_scale_by_index.items():
            if isinstance(scale, (int, float)) and math.isfinite(float(scale)):
                scales[str(index)] = float(scale)

        return {
            'pixel_scale_by_index': scales,
            'pixel_scale_all': (float(self._pixel_scale_all)
                                if math.isfinite(float(self._pixel_scale_all)) else None),
            'current_index': int(self._current_index),
        }

    def import_state(self, state: dict) -> None:
        scales = {}

        for key, value in (state.get('pixel_scale_by_index') or {}).items():
            try:
                scales[int(key)] = float(value)
            except (TypeError, ValueError):
                continue

        self._pixel_scale_by_index = scales

        pixel_scale_all = state.get('pixel_scale_all')
        if pixel_scale_all is None:
            pixel_scale_all = math.nan
        else:
            try:
                pixel_scale_all = float(pixel_scale_all)
                if not math.isfinite(pixel_scale_all) or pixel_scale_all <= 0:
                    pixel_scale_all = math.nan
            except (TypeError, ValueError):
                pixel_scale_all = math.nan

        self._pixel_scale_all = pixel_scale_all

        self._current_index = int(state.get('current_index') or 0)
        self._pixel_scale = math.nan
        self.pixel_scale = scales.get(self._current_index, self._pixel_scale_all)

    def create(self) -> PendantPhysicalParams:
        return PendantPhysicalParams(
            drop_density=self._drop_density,
            continuous_density=self._continuous_density,
            needle_diameter=self._needle_diameter,
            pixel_scale=self._pixel_scale,
            gravity=self._gravity,
        )

    @GObject.Signal
    def changed(self) -> None:
        """Emitted when parameters are changed."""

    @GObject.Property
    def drop_density(self) -> float:
        return self._drop_density

    @drop_density.setter
    def drop_density(self, density: float) -> None:
        self._drop_density = density
        self.changed.emit()

    @GObject.Property
    def continuous_density(self) -> float:
        return self._continuous_density

    @continuous_density.setter
    def continuous_density(self, density: float) -> None:
        self._continuous_density = density
        self.changed.emit()

    @GObject.Property
    def needle_diameter(self) -> float:
        return self._needle_diameter

    @needle_diameter.setter
    def needle_diameter(self, diameter: float) -> None:
        self._needle_diameter = diameter
        self.changed.emit()

    @GObject.Property
    def pixel_scale(self) -> float:
        return self._pixel_scale

    @pixel_scale.setter
    def pixel_scale(self, pixel_scale: float) -> None:
        self._pixel_scale = pixel_scale
        self._pixel_scale_by_index[self._current_index] = pixel_scale
        self.changed.emit()
    
    @GObject.Property
    def gravity(self) -> float:
        return self._gravity

    @gravity.setter
    def gravity(self, gravity: float) -> None:
        self._gravity = gravity
        self.changed.emit()
