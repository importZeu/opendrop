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

from gi.repository import GLib, Gtk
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


_INSTANCE = None  # type: object


def save_session_now():
    """Save the current work from anywhere in the experiment."""
    return None if _INSTANCE is None else _INSTANCE.save_session()


def open_session_dialog_now() -> None:
    """Open the sessions list from anywhere in the experiment."""
    if _INSTANCE is not None:
        _INSTANCE.open_session()


def update_and_restart_now() -> None:
    """Save and restart into the same session from anywhere."""
    if _INSTANCE is not None:
        _INSTANCE.update_and_restart()


@singleton
class IFTImageProcessingModel:
    @inject
    def __init__(
            self, *,
            image_acquisition: ImageAcquisitionService,
            features_params_factory: PendantFeaturesParamsFactory,
            features_service: PendantFeaturesService,
            physical_params_factory: PendantPhysicalParamsFactory,
            session=None,
    ) -> None:
        global _INSTANCE
        _INSTANCE = self

        self._image_acquisition = image_acquisition
        self._features_params_factory = features_params_factory
        self._physical_params_factory = physical_params_factory
        del session  # resolved lazily; see _session()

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

        # Area to ignore: flattened before the contour is searched for, so a
        # reflection inside the drop is not taken for its surface.
        self.exclude_region_plugin = DefineRegionPluginModel(
            in_region=GObjectPropertyBindable(features_params_factory, 'exclude-region'),
            in_clip=region_clip,
        )

        self.preview_plugin = IFTPreviewPluginModel(
            image_acquisition=image_acquisition,
            features_params_factory=features_params_factory,
            physical_params_factory=physical_params_factory,
            features_service=features_service,
        )

        # If the program was restarted with the Update button, reopen that work.
        GLib.idle_add(self.restore_pending_session)

        # Pixel scale follows the needle: once the diameter is typed and the
        # needle box is drawn, each image is calibrated without typing anything.
        from opendrop.app.ift.services.auto_calibration import AutoPixelScale
        self._auto_pixel_scale = AutoPixelScale(
            features_service,
            features_params_factory,
            physical_params_factory,
        )

    def _session_service(self):
        """The running experiment's session, resolved lazily."""
        from opendrop.app.ift.services.session import get_active_session
        return get_active_session()

    # Sessions -----------------------------------------------------------

    def save_session(self, ask_name: bool = True) -> Optional[str]:
        """Write the current work (images, boxes, adjustments) to a file.

        Asks for a name first: the name goes into the file name and is shown on
        the preparation header, so a folder of sessions can be told apart. The
        Update button saves without asking.
        """
        from opendrop.app.ift.services import persistence
        from opendrop.utility.diagnostics import log, log_exception

        session = self._session_service()
        if session is None:
            log('sessão: nenhuma sessão ativa para salvar')
            return None

        if ask_name:
            name = self._ask_session_name(getattr(session, 'session_name', None))
            if name is None:
                log('sessão: salvamento cancelado')
                return None
            session.set_session_name(name)

        try:
            path = persistence.save(session.capture_state())
            log('sessão salva: {}'.format(path))
            self._refresh_session_header()
            return path
        except Exception:
            log_exception('sessão: falha ao salvar')
            return None

    def _ask_session_name(self, current: Optional[str]) -> Optional[str]:
        """Ask for the session's name; ``None`` if the user cancels."""
        import datetime

        dialog = Gtk.Dialog(title='Nome da sessão', parent=self._parent_window(), modal=True)
        dialog.add_buttons('Cancelar', Gtk.ResponseType.CANCEL,
                           'Salvar', Gtk.ResponseType.ACCEPT)

        box = dialog.get_content_area()
        box.add(Gtk.Label(
            label='Dê um nome para esta sessão (ex.: esmalte 07/12, nanquim 25/11).',
            xalign=0, margin=12,
        ))

        entry = Gtk.Entry(text=current or datetime.datetime.now().strftime('%d/%m %H:%M'))
        entry.set_activates_default(True)
        entry.set_margin_left(12)
        entry.set_margin_right(12)
        entry.set_margin_bottom(12)
        box.add(entry)

        dialog.set_default_response(Gtk.ResponseType.ACCEPT)
        dialog.show_all()
        entry.grab_focus()
        entry.select_region(0, -1)

        response = dialog.run()
        text = entry.get_text()
        dialog.destroy()

        if response != Gtk.ResponseType.ACCEPT:
            return None

        return text.strip() or None

    def _refresh_session_header(self) -> None:
        """Show the session's name on the image label and in the window title."""
        try:
            session = self._session_service()
            name = getattr(session, 'session_name', None) if session is not None else None

            rotation = getattr(self, 'rotation', None)
            if rotation is not None:
                rotation.set_session_name(name)

            window = self._parent_window()
            if window is not None:
                title = window.get_title() or ''
                if 'sessão:' in title:
                    title = title.split('sessão:')[0].rstrip(' —-·')
                if name:
                    title = '{}  —  sessão: {}'.format(title, name)
                window.set_title(title)
        except Exception:
            from opendrop.utility.diagnostics import log_exception
            log_exception('sessão: falha ao mostrar o nome no cabeçalho')

    def open_session(self) -> None:
        """Let the user pick a saved session; double-click opens it."""
        from opendrop.app.ift.services import persistence

        paths = persistence.list_sessions()

        dialog = Gtk.Dialog(title='Sessions', parent=self._parent_window(), modal=True)
        dialog.add_buttons('Cancel', Gtk.ResponseType.CANCEL, 'Open', Gtk.ResponseType.ACCEPT)
        dialog.set_default_size(760, 420)

        if not paths:
            label = Gtk.Label(
                label='No saved session yet.\n\nUse "Save session" first.',
                margin=24,
            )
            dialog.get_content_area().add(label)
            dialog.show_all()
            dialog.run()
            dialog.destroy()
            return

        listbox = Gtk.ListBox()
        listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)

        for path in paths:
            row = Gtk.ListBoxRow()
            row.session_path = path
            row.add(Gtk.Label(label=persistence.session_summary(path), xalign=0, margin=8))
            listbox.add(row)

        scroller = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
        scroller.add(listbox)
        dialog.get_content_area().add(scroller)

        chosen = {'path': None}

        def hdl_row_activated(_listbox, row) -> None:
            chosen['path'] = getattr(row, 'session_path', None)
            dialog.response(Gtk.ResponseType.ACCEPT)

        listbox.connect('row-activated', hdl_row_activated)

        dialog.show_all()
        response = dialog.run()
        dialog.destroy()

        if response == Gtk.ResponseType.ACCEPT and chosen['path']:
            self.open_session_file(chosen['path'])

    def open_session_file(self, path: str) -> None:
        from opendrop.app.ift.services import persistence
        from opendrop.utility.diagnostics import log_exception

        try:
            self.apply_session(persistence.load(path))
        except Exception:
            log_exception('sessão: falha ao abrir {}'.format(path))

    def apply_session(self, state: dict) -> None:
        """Put a saved session back into the running program."""
        from opendrop.utility.diagnostics import log

        session = self._session_service()
        if session is None:
            log('sessão: nenhuma sessão ativa para restaurar')
            return

        session.apply_state(state)

        try:
            self._refresh_session_header()
        except Exception:
            pass

        index = int(state.get('current_index') or 0)
        controller = self.preview_plugin.bn_acquirer_controller.get()

        if controller is not None:
            try:
                controller.bn_showing_image_index.set(index)
            except Exception:
                pass

    def update_and_restart(self) -> None:
        """Save the session, reopen the program and land back on it."""
        import subprocess
        import sys

        from opendrop.app.ift.services import persistence
        from opendrop.utility.diagnostics import log_exception

        try:
            session = self._session_service()
            if session is not None:
                persistence.request_restore(session.capture_state())
            else:
                persistence.request_restore({})
        except Exception:
            log_exception('update: falha ao salvar a sessão')

        try:
            arguments = [argument for argument in sys.argv[1:] if not argument.startswith('--restore')]
            subprocess.Popen([sys.executable] + arguments, close_fds=True)
        except Exception:
            log_exception('update: falha ao reabrir o programa')

        application = Gtk.Application.get_default()
        if application is not None:
            application.quit()

    def restore_pending_session(self) -> bool:
        """Called once at start: reopen the session left by the Update button."""
        from opendrop.app.ift.services import persistence
        from opendrop.utility.diagnostics import log, log_exception

        if getattr(self, '_restore_attempted', False):
            return False
        self._restore_attempted = True

        try:
            state = persistence.consume_restore()
        except Exception:
            return False

        if not state:
            return False

        log('sessão: restaurando a sessão anterior ({} imagens)'.format(
            len(state.get('images') or [])))

        try:
            self.apply_session(state)
            log('sessão: restaurada')
        except Exception:
            log_exception('sessão: falha ao restaurar')

        return False

    def _parent_window(self):
        for window in Gtk.Window.list_toplevels():
            if window.get_visible():
                return window

        return None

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
