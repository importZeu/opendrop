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

"""Image adjustment controls (rotation and contrast) shared by the IFT and
contact angle experiments.

Adjustments are applied to the pixels of the loaded image sequence, so the whole
analysis (preview, feature extraction, fits) sees the adjusted image. "Apply as
new image" bakes the adjustment into the image data: it becomes the new image,
and images loaded afterwards receive the same correction.
"""

from typing import Callable, Optional

from gi.repository import Gtk

from opendrop.app.common.services.acquisition import ImageAcquisitionService, ImageSequenceAcquirer
from opendrop.utility.bindable import AccessorBindable
from opendrop.utility.misc import clamp

CONTRAST_STEP = 0.1
CONTRAST_MIN = 0.2
CONTRAST_MAX = 4.0


class ImageRotationModel:
    def __init__(
            self,
            image_acquisition: ImageAcquisitionService,
            on_rotate: Optional[Callable[[float, int, int], None]] = None,
    ) -> None:
        """
        :param on_rotate: Called as ``on_rotate(degrees, height, width)`` after
            the images have been rotated, with the size of the image *before*
            the rotation. Used by experiments that need to move their regions of
            interest into the new coordinate frame.
        """
        self._image_acquisition = image_acquisition
        self._on_rotate = on_rotate

        self.bn_rotation = AccessorBindable(getter=self._get_rotation)
        self.bn_contrast = AccessorBindable(getter=self._get_contrast)
        self.bn_sensitive = AccessorBindable(getter=self._get_sensitive)

        self.__event_connections = (
            image_acquisition.bn_acquirer.on_changed.connect(self._hdl_acquirer_changed),
        )

    def _get_acquirer(self) -> Optional[ImageSequenceAcquirer]:
        acquirer = self._image_acquisition.bn_acquirer.get()
        if isinstance(acquirer, ImageSequenceAcquirer):
            return acquirer
        else:
            return None

    def _get_rotation(self) -> float:
        acquirer = self._get_acquirer()
        if acquirer is None:
            return 0.0

        return acquirer.get_rotation()

    def _get_contrast(self) -> float:
        acquirer = self._get_acquirer()
        if acquirer is None:
            return 1.0

        return acquirer.get_contrast()

    def _get_sensitive(self) -> bool:
        acquirer = self._get_acquirer()
        if acquirer is None:
            return False

        return len(acquirer.bn_images.get()) > 0

    def rotate(self, quarters: int) -> None:
        """Rotate the loaded images clockwise by ``quarters`` quarter turns."""
        self.rotate_degrees(90.0 * quarters)

    def rotate_degrees(self, degrees: float) -> None:
        """Rotate the loaded images clockwise by ``degrees`` degrees."""
        acquirer = self._get_acquirer()
        if acquirer is None:
            return

        images = acquirer.bn_images.get()
        if len(images) == 0:
            return

        height, width = images[0].shape[:2]

        acquirer.rotate_degrees(degrees)

        if self._on_rotate is not None:
            self._on_rotate(degrees, height, width)

        self.poke()

    def nudge_contrast(self, delta: float) -> None:
        """Change the contrast by ``delta`` (e.g. +0.1), keeping it in range."""
        acquirer = self._get_acquirer()
        if acquirer is None:
            return

        if len(acquirer.bn_images.get()) == 0:
            return

        acquirer.set_contrast(clamp(acquirer.get_contrast() + delta, CONTRAST_MIN, CONTRAST_MAX))
        self.poke()

    def reset(self) -> None:
        """Undo the adjustments that have not been applied yet."""
        acquirer = self._get_acquirer()
        if acquirer is None:
            return

        acquirer.reset_adjustments()
        self.poke()

    def apply(self) -> None:
        """Bake the current adjustments into the image data."""
        acquirer = self._get_acquirer()
        if acquirer is None:
            return

        acquirer.apply_adjustments()
        self.poke()

    def poke(self) -> None:
        self.bn_sensitive.poke()
        self.bn_rotation.poke()
        self.bn_contrast.poke()

    def _hdl_acquirer_changed(self) -> None:
        self.poke()

    def destroy(self) -> None:
        for conn in self.__event_connections:
            conn.disconnect()


class RotationBar(Gtk.Box):
    """Strip of controls that rotate the loaded images and change contrast."""

    def __init__(self, model: ImageRotationModel, **kwargs) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=2, **kwargs)

        self._model = model

        self._buttons = []

        # Rotation row
        rotate_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        rotate_row.pack_start(Gtk.Label(label='Rotate:', xalign=0), False, False, 0)
        rotate_row.pack_start(self._make_button('Rotate 90° anticlockwise', '\u21ba 90°',
                                                lambda: model.rotate(-1)), False, False, 0)
        rotate_row.pack_start(self._make_button('Rotate 90° clockwise', '\u21bb 90°',
                                                lambda: model.rotate(1)), False, False, 0)
        rotate_row.pack_start(self._make_button('Rotate 1° anticlockwise', '\u2212 1°',
                                                lambda: model.rotate_degrees(-1.0)), False, False, 0)
        rotate_row.pack_start(self._make_button('Rotate 0.1° anticlockwise', '\u2212 0.1°',
                                                lambda: model.rotate_degrees(-0.1)), False, False, 0)
        rotate_row.pack_start(self._make_button('Rotate 0.1° clockwise', '+ 0.1°',
                                                lambda: model.rotate_degrees(0.1)), False, False, 0)
        rotate_row.pack_start(self._make_button('Rotate 1° clockwise', '+ 1°',
                                                lambda: model.rotate_degrees(1.0)), False, False, 0)

        self._rotation_status = Gtk.Label(xalign=0, label='0.0°')
        rotate_row.pack_start(self._rotation_status, False, False, 6)

        rotate_row.pack_start(self._make_button('Undo the adjustments that are not applied yet', 'Reset',
                                                lambda: model.reset()), False, False, 0)

        self.pack_start(rotate_row, False, False, 0)

        # Contrast row
        contrast_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        contrast_row.pack_start(Gtk.Label(label='Contrast:', xalign=0), False, False, 0)
        contrast_row.pack_start(self._make_button('Decrease contrast', '\u2212',
                                                  lambda: model.nudge_contrast(-CONTRAST_STEP)), False, False, 0)
        contrast_row.pack_start(self._make_button('Increase contrast', '+',
                                                  lambda: model.nudge_contrast(CONTRAST_STEP)), False, False, 0)

        self._contrast_status = Gtk.Label(xalign=0, label='1.00\u00d7')
        contrast_row.pack_start(self._contrast_status, False, False, 6)

        self.pack_start(contrast_row, False, False, 0)

        self._btn_apply = self._make_button(
            'Bake the rotation and contrast into the image. The analysis uses these pixels, '
            'and images loaded afterwards get the same correction.',
            'Apply as new image',
            lambda: model.apply(),
        )
        contrast_row.pack_start(self._btn_apply, False, False, 10)

        self._event_connections = (
            model.bn_rotation.on_changed.connect(self._update),
            model.bn_contrast.on_changed.connect(self._update),
            model.bn_sensitive.on_changed.connect(self._update),
        )

        self._update()
        self.show_all()

    def _make_button(self, tooltip: str, label: str, on_click: Callable[[], None]) -> Gtk.Button:
        button = Gtk.Button(label=label, tooltip_text=tooltip, relief=Gtk.ReliefStyle.NORMAL)
        button.connect('clicked', lambda *_: on_click())
        self._buttons.append(button)

        return button

    def _update(self) -> None:
        sensitive = self._model.bn_sensitive.get()
        for button in self._buttons:
            button.set_sensitive(sensitive)

        self._rotation_status.set_text('{:.1f}°'.format(self._model.bn_rotation.get()))
        self._contrast_status.set_text('{:.2f}\u00d7'.format(self._model.bn_contrast.get()))

    def disconnect(self) -> None:
        for conn in self._event_connections:
            conn.disconnect()
