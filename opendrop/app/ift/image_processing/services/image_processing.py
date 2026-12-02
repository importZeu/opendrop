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


from typing import Optional

from injector import inject, singleton
from opendrop.app.common.services.acquisition import ImageAcquisitionService
from opendrop.app.common.image_processing.rotation import ImageRotationModel
from opendrop.app.common.image_processing.plugins.define_region import (
    DefineRegionPluginModel,
)
from opendrop.app.ift.services.features import (
    PendantFeaturesParamsFactory,
    PendantFeaturesService,
)
from opendrop.app.ift.services.quantities import PendantPhysicalParamsFactory
from opendrop.utility.bindable import AccessorBindable, VariableBindable
from opendrop.utility.bindable.gextension import GObjectPropertyBindable
from opendrop.utility.rotation import rotate_rect_by_angle, zoom_rect
from opendrop.geometry import Rect2

from .plugins import ToolID
from .plugins.edge_detection import EdgeDetectionPluginModel
from .plugins.preview import IFTPreviewPluginModel


@singleton
class IFTImageProcessingModel:
    @inject
    def __init__(
            self, *,
            image_acquisition: ImageAcquisitionService,
            features_params_factory: PendantFeaturesParamsFactory,
            features_service: PendantFeaturesService,
            physical_params_factory: PendantPhysicalParamsFactory,
    ) -> None:
        self._image_acquisition = image_acquisition
        self._features_params_factory = features_params_factory
        self._physical_params_factory = physical_params_factory

        self.bn_active_tool = VariableBindable(ToolID.DROP_REGION)

        # Snapshot of the regions/scale before the first zoom, so "Reset zoom"
        # can put everything back exactly.
        self._zoom_roi_backup = None

        self.rotation = ImageRotationModel(
            image_acquisition=image_acquisition,
            on_rotate=self._hdl_images_rotated,
            on_zoom=self._hdl_images_zoomed,
            get_zoom_anchor=self._get_zoom_anchor,
            on_index_changed=self._hdl_index_changed,
            on_zoom_reset=self._hdl_zoom_reset,
        )

        region_clip = AccessorBindable(
            getter=self._get_region_clip
        )

        self.drop_region_plugin = DefineRegionPluginModel(
            in_region=GObjectPropertyBindable(features_params_factory, 'drop-region'),
            in_clip=region_clip,
        )

        self.needle_region_plugin = DefineRegionPluginModel(
            in_region=GObjectPropertyBindable(features_params_factory, 'needle-region'),
            in_clip=region_clip,
        )

        self.preview_plugin = IFTPreviewPluginModel(
            image_acquisition=image_acquisition,
            features_params_factory=features_params_factory,
            physical_params_factory=physical_params_factory,
            features_service=features_service,
        )

    def _hdl_images_rotated(self, degrees: float, height: int, width: int) -> None:
        """Move the regions of interest into the new coordinate frame.

        ``height`` and ``width`` are the dimensions of the image *before* the
        rotation, so the regions stay over the same part of the drop.
        """
        for prop_name in ('drop-region', 'needle-region'):
            region = self._features_params_factory.get_property(prop_name)
            if region is None:
                continue

            self._features_params_factory.set_property(
                prop_name,
                rotate_rect_by_angle(region, degrees, height, width),
            )

    def _hdl_index_changed(self) -> None:
        """Regions are per image: tell the factory which image is on screen."""
        acquirer = self._image_acquisition.bn_acquirer.get()
        index = getattr(acquirer, 'bn_current_index', None)
        if index is None:
            return

        self._features_params_factory.set_current_index(index.get())

    def _hdl_zoom_reset(self, factor: float) -> None:
        """Put the regions and the pixel scale back to the pre-zoom state."""
        if self._zoom_roi_backup is None:
            return

        drop_region, needle_region, pixel_scale = self._zoom_roi_backup
        self._zoom_roi_backup = None

        self._features_params_factory.set_property('drop-region', drop_region)
        self._features_params_factory.set_property('needle-region', needle_region)

        if pixel_scale:
            self._physical_params_factory.pixel_scale = pixel_scale

    def _get_zoom_anchor(self):
        """Magnify about the drop region, falling back to the image centre."""
        region = self._features_params_factory.get_property('drop-region')
        if region is None:
            return None

        return ((region.x0 + region.x1) / 2.0, (region.y0 + region.y1) / 2.0)

    def _hdl_images_zoomed(self, factor: float, height: int, width: int, anchor) -> None:
        """Keep the regions and the physical scale consistent with the zoom.

        The image size does not change, so regions scale linearly about the same
        anchor, and the pixel scale is multiplied by the magnification — the same
        physical sample now spans ``factor`` times more pixels.
        """
        if self._zoom_roi_backup is None:
            self._zoom_roi_backup = (
                self._features_params_factory.get_property('drop-region'),
                self._features_params_factory.get_property('needle-region'),
                self._physical_params_factory.pixel_scale,
            )

        for prop_name in ('drop-region', 'needle-region'):
            region = self._features_params_factory.get_property(prop_name)
            if region is None:
                continue

            self._features_params_factory.set_property(
                prop_name,
                zoom_rect(region, factor, anchor, height, width),
            )

        pixel_scale = self._physical_params_factory.pixel_scale
        if pixel_scale:
            self._physical_params_factory.pixel_scale = pixel_scale * factor

    def _get_region_clip(self) -> Optional[Rect2[int]]:
        image_size_hint = self._image_acquisition.get_image_size_hint()
        if image_size_hint is None:
            return None

        return Rect2(
            position=(0, 0),
            size=image_size_hint,
        )
