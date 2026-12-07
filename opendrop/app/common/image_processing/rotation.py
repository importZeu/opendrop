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

"""Image adjustment controls (rotation, contrast and zoom) shared by the IFT and
contact angle experiments.

Adjustments are applied to the pixels of the loaded image sequence, so the whole
analysis (preview, feature extraction, fits) sees the adjusted image. "Apply as
new image" bakes the correction into the image data; zoom is always a permanent
change (it replaces the pixels by a magnified crop).

Rotating re-renders every image in the sequence, which is expensive, so a drag
of the rotation slider is coalesced: intermediate positions are dropped and only
the latest angle is rendered, roughly 15 times per second.
"""

import os
from typing import Callable, Optional, Tuple

from gi.repository import GLib, Gtk

from opendrop.app.common.services.acquisition import ImageAcquisitionService, ImageSequenceAcquirer
from opendrop.utility.bindable import AccessorBindable
from opendrop.utility.misc import clamp

CONTRAST_STEP = 0.1
CONTRAST_MIN = 0.2
CONTRAST_MAX = 4.0

ZOOM_STEP = 1.5
ZOOM_MAX = 12.0

ROTATION_SLIDER_RANGE = 180.0
ROTATION_RENDER_INTERVAL_MS = 60


class ImageRotationModel:
    def __init__(
            self,
            image_acquisition: ImageAcquisitionService,
            on_rotate: Optional[Callable[[float, int, int], None]] = None,
            on_zoom: Optional[Callable[[float, int, int, Optional[Tuple[float, float]]], None]] = None,
            get_zoom_anchor: Optional[Callable[[], Optional[Tuple[float, float]]]] = None,
            on_index_changed: Optional[Callable[[], None]] = None,
            on_zoom_reset: Optional[Callable[[float], None]] = None,
    ) -> None:
        """
        :param on_rotate: Called as ``on_rotate(degrees, height, width)`` after
            the images have been rotated, with the size of the image *before*
            the rotation. Used by experiments that need to move their regions of
            interest into the new coordinate frame.
        :param on_zoom: Called as ``on_zoom(factor, height, width, anchor)``
            after a zoom, with the size and anchor *before* the zoom.
        :param get_zoom_anchor: Returns the point to magnify about, or None for
            the image centre.
        """
        self._image_acquisition = image_acquisition
        self._on_rotate = on_rotate
        self._on_zoom = on_zoom
        self._get_zoom_anchor = get_zoom_anchor
        self._on_index_changed = on_index_changed
        self._on_zoom_reset = on_zoom_reset

        self.bn_rotation = AccessorBindable(getter=self._get_rotation)
        self.bn_contrast = AccessorBindable(getter=self._get_contrast)
        self.bn_contrast_scope = AccessorBindable(getter=self._get_contrast_scope)
        self.bn_contrast_override = AccessorBindable(getter=self._get_contrast_is_override)
        self.bn_zoom = AccessorBindable(getter=self._get_zoom)
        self.bn_sensitive = AccessorBindable(getter=self._get_sensitive)
        self.bn_image_name = AccessorBindable(getter=self._get_image_name)
        self.bn_can_reset_zoom = AccessorBindable(getter=self._get_can_reset_zoom)

        self._zoom = 1.0
        self._images_connection = None
        self._index_connection = None

        self._pending_rotation = None  # type: Optional[float]
        self._rotation_timer = None

        # When on, the contrast buttons change only the image on screen.
        self._contrast_scope_one = False

        #: Name of the session being edited, shown with the file name on screen.
        self._session_name = ''

        # Actions the host experiment can plug in (sessions live there).
        self._on_save_session = None  # type: Optional[Callable[[], None]]
        self._on_open_session = None  # type: Optional[Callable[[], None]]
        self._on_update = None  # type: Optional[Callable[[], None]]

        self.__event_connections = (
            image_acquisition.bn_acquirer.on_changed.connect(self._hdl_acquirer_changed),
        )

        self._connect_images()

    def set_session_actions(
            self,
            save: Optional[Callable[[], None]] = None,
            open: Optional[Callable[[], None]] = None,
            update: Optional[Callable[[], None]] = None,
    ) -> None:
        """Let the host plug in what the session buttons do."""
        self._on_save_session = save
        self._on_open_session = open
        self._on_update = update

    def save_session(self) -> None:
        if self._on_save_session is not None:
            self._on_save_session()

    def open_session(self) -> None:
        if self._on_open_session is not None:
            self._on_open_session()

    def update_and_restart(self) -> None:
        if self._on_update is not None:
            self._on_update()

    def _get_acquirer(self) -> Optional[ImageSequenceAcquirer]:
        acquirer = self._image_acquisition.bn_acquirer.get()
        if isinstance(acquirer, ImageSequenceAcquirer):
            return acquirer
        else:
            return None

    def _connect_images(self) -> None:
        """Watch the image list so the controls enable themselves once images are
        loaded (otherwise every button stays insensitive forever)."""
        if self._images_connection is not None:
            self._images_connection.disconnect()
            self._images_connection = None

        if self._index_connection is not None:
            self._index_connection.disconnect()
            self._index_connection = None

        acquirer = self._get_acquirer()
        if acquirer is not None:
            self._images_connection = acquirer.bn_images.on_changed.connect(self._hdl_images_changed)
            self._index_connection = acquirer.bn_current_index.on_changed.connect(self._hdl_images_changed)

    def _hdl_images_changed(self) -> None:
        if self._on_index_changed is not None:
            self._on_index_changed()

        self.poke()

    def _get_rotation(self) -> float:
        acquirer = self._get_acquirer()
        if acquirer is None:
            return 0.0

        return acquirer.get_rotation()

    def _get_contrast(self) -> float:
        """Contrast of the image on screen (its own, or the global value)."""
        acquirer = self._get_acquirer()
        if acquirer is None:
            return 1.0

        index = acquirer.bn_current_index.get()
        get_at = getattr(acquirer, 'get_contrast_at', None)
        if get_at is None or index is None:
            return acquirer.get_contrast()

        try:
            return get_at(index)
        except (TypeError, ValueError):
            return acquirer.get_contrast()

    def _get_contrast_is_override(self) -> bool:
        """True when the image on screen has a contrast of its own."""
        acquirer = self._get_acquirer()
        if acquirer is None:
            return False

        index = acquirer.bn_current_index.get()
        has_override = getattr(acquirer, 'has_contrast_override', None)
        if has_override is None or index is None:
            return False

        try:
            return bool(has_override(index))
        except (TypeError, ValueError):
            return False

    def _get_contrast_scope(self) -> bool:
        """True when the contrast buttons apply to the image on screen only."""
        return self._contrast_scope_one

    def _get_zoom(self) -> float:
        return self._zoom

    def _get_sensitive(self) -> bool:
        acquirer = self._get_acquirer()
        if acquirer is None:
            return False

        return len(acquirer.bn_images.get()) > 0

    def _get_image_name(self) -> str:
        """Name of the file currently shown, e.g. ``12/47 — drop_012.jpg``."""
        acquirer = self._get_acquirer()
        if acquirer is None:
            return ''

        paths = getattr(acquirer, 'bn_last_loaded_paths', None)
        if paths is None:
            return ''

        paths = paths.get()
        index = acquirer.bn_current_index.get()
        total = len(paths)

        if not paths or index is None or index < 0 or index >= total:
            return ''

        name = '{}/{} — {}'.format(index + 1, total, os.path.basename(str(paths[index])))

        # The session name goes first, so "which work is this?" answers itself.
        if self._session_name:
            return '{}  ·  {}'.format(self._session_name, name)

        return name

    def set_session_name(self, name: Optional[str]) -> None:
        """Show the session's name next to the file name on the image."""
        self._session_name = (name or '').strip()
        self.bn_image_name.poke()

    def rotate(self, quarters: int) -> None:
        """Rotate the loaded images clockwise by ``quarters`` quarter turns."""
        self.rotate_degrees(90.0 * quarters)

    def rotate_degrees(self, degrees: float) -> None:
        """Rotate the loaded images clockwise by ``degrees`` degrees."""
        self.rotate_to(self._get_rotation() + float(degrees))

    def rotate_to(self, degrees: float) -> None:
        """Set the absolute clockwise rotation, coalescing rapid changes.

        Dragging the slider fires many value changes; re-rendering the whole
        image sequence for each one is what made the app feel stuck, so the
        render is deferred and only the most recent angle is applied.
        """
        self._pending_rotation = float(degrees)

        if self._rotation_timer is None:
            self._rotation_timer = GLib.timeout_add(
                ROTATION_RENDER_INTERVAL_MS,
                self._render_pending_rotation,
            )

    def _render_pending_rotation(self) -> bool:
        self._rotation_timer = None

        degrees = self._pending_rotation
        self._pending_rotation = None

        if degrees is None:
            return GLib.SOURCE_REMOVE

        self._apply_rotation(degrees)

        return GLib.SOURCE_REMOVE

    def _apply_rotation(self, degrees: float) -> None:
        acquirer = self._get_acquirer()
        if acquirer is None:
            return

        images = acquirer.bn_images.get()
        if len(images) == 0:
            return

        previous = acquirer.get_rotation()
        delta = float(degrees) - previous
        if abs(delta) < 1e-9:
            return

        height, width = images[0].shape[:2]

        acquirer.set_rotation(degrees)

        if self._on_rotate is not None:
            self._on_rotate(delta, height, width)

        self.poke()

    def nudge_contrast(self, delta: float) -> None:
        """Change the contrast by ``delta`` (e.g. +0.1), keeping it in range.

        Normally the whole batch moves together; with "Only this image" on, the
        image on screen gets a value of its own and the others keep the global
        one.
        """
        acquirer = self._get_acquirer()
        if acquirer is None:
            return

        if len(acquirer.bn_images.get()) == 0:
            return

        index = acquirer.bn_current_index.get()

        if self._contrast_scope_one and index is not None:
            current = acquirer.get_contrast_at(index)
            acquirer.set_contrast_override(
                index, clamp(current + delta, CONTRAST_MIN, CONTRAST_MAX))
        else:
            acquirer.set_contrast(
                clamp(acquirer.get_contrast() + delta, CONTRAST_MIN, CONTRAST_MAX))

        self.poke()

    def set_contrast_scope(self, only_this_image: bool) -> None:
        """Choose whether the contrast buttons act on one image or on all.

        Switching back to the whole batch returns the image on screen to the
        global value, so the button is never on with nothing to undo.
        """
        acquirer = self._get_acquirer()
        self._contrast_scope_one = bool(only_this_image)

        if acquirer is not None and not self._contrast_scope_one:
            index = acquirer.bn_current_index.get()
            clear = getattr(acquirer, 'clear_contrast_override', None)
            if index is not None and clear is not None:
                try:
                    clear(index)
                except (TypeError, ValueError):
                    pass

        self.poke()

    def zoom_in(self, factor: float = ZOOM_STEP) -> None:
        """Magnify the image about the region of interest, permanently."""
        acquirer = self._get_acquirer()
        if acquirer is None:
            return

        images = acquirer.bn_images.get()
        if len(images) == 0:
            return

        if self._zoom * factor > ZOOM_MAX:
            return

        height, width = images[0].shape[:2]
        anchor = self._get_zoom_anchor() if self._get_zoom_anchor is not None else None

        if not acquirer.zoom_into(factor, anchor):
            return

        self._zoom *= factor

        if self._on_zoom is not None:
            self._on_zoom(factor, height, width, anchor)

        self.poke()

    def reset_zoom(self) -> None:
        """Undo the zoom, while it has not been applied as a new image."""
        acquirer = self._get_acquirer()
        if acquirer is None:
            return

        factor = self._zoom

        if not acquirer.reset_zoom():
            return

        self._zoom = 1.0

        if self._on_zoom_reset is not None:
            self._on_zoom_reset(factor)

        self.poke()

    def _get_can_reset_zoom(self) -> bool:
        acquirer = self._get_acquirer()
        if acquirer is None:
            return False

        return acquirer.can_reset_zoom()

    def reset(self) -> None:
        """Undo the adjustments that have not been applied yet."""
        acquirer = self._get_acquirer()
        if acquirer is None:
            return

        self._pending_rotation = None
        acquirer.reset_adjustments()
        self.poke()

    def apply(self) -> None:
        """Bake the current adjustments into the image data."""
        acquirer = self._get_acquirer()
        if acquirer is None:
            return

        self._pending_rotation = None
        acquirer.apply_adjustments()
        self.poke()

    def poke(self) -> None:
        self.bn_sensitive.poke()
        self.bn_rotation.poke()
        self.bn_contrast.poke()
        self.bn_contrast_scope.poke()
        self.bn_contrast_override.poke()
        self.bn_zoom.poke()
        self.bn_image_name.poke()
        self.bn_can_reset_zoom.poke()

    def _hdl_acquirer_changed(self) -> None:
        self._zoom = 1.0
        self._connect_images()
        self.poke()

    def destroy(self) -> None:
        for conn in self.__event_connections:
            conn.disconnect()

        if self._images_connection is not None:
            self._images_connection.disconnect()
            self._images_connection = None

        if self._index_connection is not None:
            self._index_connection.disconnect()
            self._index_connection = None


class RotationBar(Gtk.Box):
    """Strip of controls that rotate, magnify and change the contrast of the
    loaded images."""

    SLIDER_ADJUSTMENT_LOWER = -ROTATION_SLIDER_RANGE
    SLIDER_ADJUSTMENT_UPPER = ROTATION_SLIDER_RANGE

    def __init__(self, model: ImageRotationModel, **kwargs) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=2, **kwargs)

        self._model = model
        self._buttons = []
        self._updating = False

        # Rotation buttons row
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

        # Rotation slider row
        slider_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        slider_row.pack_start(Gtk.Label(label='Angle:', xalign=0), False, False, 0)

        self._slider = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL,
            self.SLIDER_ADJUSTMENT_LOWER,
            self.SLIDER_ADJUSTMENT_UPPER,
            0.1,
        )
        self._slider.set_draw_value(False)
        self._slider.set_hexpand(True)
        self._slider.set_tooltip_text(
            'Drag to rotate continuously (0.1° steps). The rendered image follows the slider.'
        )
        self._slider.connect('value-changed', self._hdl_slider_changed)
        slider_row.pack_start(self._slider, True, True, 0)

        self.pack_start(slider_row, False, False, 0)

        # Contrast and zoom row
        adjust_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        adjust_row.pack_start(Gtk.Label(label='Contrast:', xalign=0), False, False, 0)
        adjust_row.pack_start(self._make_button('Decrease contrast', '\u2212',
                                                lambda: model.nudge_contrast(-CONTRAST_STEP)), False, False, 0)
        adjust_row.pack_start(self._make_button('Increase contrast', '+',
                                                lambda: model.nudge_contrast(CONTRAST_STEP)), False, False, 0)

        self._contrast_status = Gtk.Label(xalign=0, label='1.00\u00d7')
        adjust_row.pack_start(self._contrast_status, False, False, 4)

        self._btn_contrast_scope = Gtk.ToggleButton(label='Only this image')
        self._btn_contrast_scope.set_tooltip_text(
            'On: the \u2212/+ buttons change the contrast of the image on screen '
            'only, and the others keep the global value. Off: they change the '
            'whole batch, and the image on screen goes back to the global value.'
        )
        self._btn_contrast_scope.connect('toggled', self._hdl_contrast_scope_toggled)
        adjust_row.pack_start(self._btn_contrast_scope, False, False, 2)
        self._buttons.append(self._btn_contrast_scope)

        adjust_row.pack_start(Gtk.Label(label='Zoom:', xalign=0), False, False, 10)
        adjust_row.pack_start(self._make_button(
            'Magnify about the drop region (or the image centre). Zoom is permanent: '
            'the pixel scale is multiplied by the same factor. Mouse wheel over the image '
            'zooms the view without changing the data.',
            'Zoom +', lambda: model.zoom_in()), False, False, 0)

        self._btn_reset_zoom = self._make_button(
            'Undo the zoom (available until you press "Apply as new image").',
            'Reset zoom', lambda: model.reset_zoom())
        adjust_row.pack_start(self._btn_reset_zoom, False, False, 0)

        # Sensitivity of this one follows "zoom can be undone", not "images loaded".
        self._buttons.remove(self._btn_reset_zoom)

        self._zoom_status = Gtk.Label(xalign=0, label='1.00\u00d7')
        adjust_row.pack_start(self._zoom_status, False, False, 4)

        self._btn_apply = self._make_button(
            'Bake the rotation and contrast into the image. The analysis uses these pixels, '
            'and images loaded afterwards get the same correction.',
            'Apply as new image',
            lambda: model.apply(),
        )
        adjust_row.pack_start(self._btn_apply, False, False, 10)

        self.pack_start(adjust_row, False, False, 0)

        # Session row: keep the work on disk, reopen it, or restart into it.
        session_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        session_row.pack_start(self._make_button(
            'Save the images, the boxes of each image, the zoom, the contrast and '
            'the angle, so this work can be reopened later.',
            'Save session', lambda: model.save_session()), False, False, 0)
        session_row.pack_start(self._make_button(
            'Open a saved session (double-click it in the list).',
            'Sessions...', lambda: model.open_session()), False, False, 0)
        session_row.pack_start(self._make_button(
            'Save this session, close the program and open it again on the same '
            'session — use it after updating the software.',
            'Update', lambda: model.update_and_restart()), False, False, 0)

        self.pack_start(session_row, False, False, 0)

        self._event_connections = (
            model.bn_rotation.on_changed.connect(self._update),
            model.bn_contrast.on_changed.connect(self._update),
            model.bn_contrast_scope.on_changed.connect(self._update),
            model.bn_contrast_override.on_changed.connect(self._update),
            model.bn_zoom.on_changed.connect(self._update),
            model.bn_sensitive.on_changed.connect(self._update),
            model.bn_can_reset_zoom.on_changed.connect(self._update),
        )

        self._update()
        self.show_all()

    def _make_button(self, tooltip: str, label: str, on_click: Callable[[], None]) -> Gtk.Button:
        button = Gtk.Button(label=label, tooltip_text=tooltip, relief=Gtk.ReliefStyle.NORMAL)
        button.connect('clicked', lambda *_: on_click())
        self._buttons.append(button)

        return button

    def _hdl_slider_changed(self, slider: Gtk.Range) -> None:
        if self._updating:
            return

        self._model.rotate_to(slider.get_value())

    def _hdl_contrast_scope_toggled(self, button: Gtk.ToggleButton) -> None:
        if self._updating:
            return

        self._model.set_contrast_scope(button.get_active())

    def _update(self) -> None:
        sensitive = self._model.bn_sensitive.get()

        self._updating = True
        try:
            for button in self._buttons:
                button.set_sensitive(sensitive)

            rotation = self._model.bn_rotation.get()
            self._rotation_status.set_text('{:.1f}°'.format(rotation))

            # Keep the slider in step with button/slider rotations without
            # re-triggering the model.
            if abs(self._slider.get_value() - rotation) > 0.05:
                self._slider.set_value(clamp(rotation, self.SLIDER_ADJUSTMENT_LOWER,
                                             self.SLIDER_ADJUSTMENT_UPPER))

            contrast_label = '{:.2f}\u00d7'.format(self._model.bn_contrast.get())
            if self._model.bn_contrast_override.get():
                contrast_label += ' (this image)'
            self._contrast_status.set_text(contrast_label)

            scope_one = self._model.bn_contrast_scope.get()
            if self._btn_contrast_scope.get_active() != scope_one:
                self._btn_contrast_scope.set_active(scope_one)

            self._zoom_status.set_text('{:.2f}\u00d7'.format(self._model.bn_zoom.get()))

            self._btn_reset_zoom.set_sensitive(
                sensitive and self._model.bn_can_reset_zoom.get()
            )
        finally:
            self._updating = False

    def disconnect(self) -> None:
        for conn in self._event_connections:
            conn.disconnect()
