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


from gi.repository import GLib, Gtk
from injector import inject

from opendrop.app.common.image_processing.image_processor import image_processor_cs
from .services.image_processing import IFTImageProcessingModel
from .services.plugins import ToolID
from .services.plugins.drop_region import ift_drop_region_plugin_cs
from .services.plugins.edge_detection import edge_detection_plugin_cs
from .services.plugins.exclude_region import ift_exclude_region_plugin_cs
from .services.plugins.needle_region import ift_needle_region_plugin_cs
from .services.plugins.preview import ift_preview_plugin_cs

from opendrop.appfw import component, Presenter


class DrawPriority:
    BACKGROUND = 0
    OVERLAY = 1


@component(
    template_path='./image_processing.ui',
)
class IFTImageProcessingPresenter(Presenter[Gtk.Grid]):
    @inject
    def __init__(self, service: IFTImageProcessingModel) -> None:
        self._service = service

    def after_view_init(self) -> None:
        from opendrop.utility.diagnostics import log, log_exception

        log('imageproc: construindo a area de imagem (host={})'.format(type(self.host).__name__))
        try:
            self._build_image_processor()
            log('imageproc: area de imagem construida')
        except Exception:
            log_exception('imageproc: falha ao construir a area de imagem')
            # One retry, once the page has been laid out — a failure here leaves
            # the whole right-hand side empty, which is worse than a late build.
            GLib.timeout_add(500, self._retry_build_image_processor)

    def _retry_build_image_processor(self) -> bool:
        from opendrop.utility.diagnostics import log_exception

        if getattr(self, '_image_processor_component', None) is not None:
            return False

        try:
            self._build_image_processor()
        except Exception:
            log_exception('imageproc: segunda tentativa falhou')

        return False

    def _log_build_error(self) -> None:
        """Leave a traceback where it can be read (the frozen build has no console)."""
        import os
        import tempfile
        import traceback

        path = os.path.join(tempfile.gettempdir(), 'opendrop-error.log')
        try:
            with open(path, 'a', encoding='utf-8') as fp:
                fp.write('\n=== failed while building the image processor ===\n')
                traceback.print_exc(file=fp)
        except Exception:
            pass

    def _build_image_processor(self) -> None:
        self._image_processor_component = image_processor_cs.factory(
            active_tool=self._service.bn_active_tool,
            tool_ids=[
                ToolID.DROP_REGION,
                ToolID.NEEDLE_REGION,
                ToolID.EXCLUDE_REGION,
            ],
            plugins=[
                ift_drop_region_plugin_cs.factory(
                    model=self._service.drop_region_plugin,
                    z_index=DrawPriority.OVERLAY,
                ),
                ift_needle_region_plugin_cs.factory(
                    model=self._service.needle_region_plugin,
                    z_index=DrawPriority.OVERLAY,
                ),
                ift_exclude_region_plugin_cs.factory(
                    model=self._service.exclude_region_plugin,
                    z_index=DrawPriority.OVERLAY,
                ),
                ift_preview_plugin_cs.factory(
                    model=self._service.preview_plugin,
                    z_index=DrawPriority.BACKGROUND,
                ),
            ],
            rotation=self._service.rotation,
        ).create()
        self._image_processor_component.view_rep.show()

        # Session buttons live in the adjustment bar; the work they save belongs
        # to this experiment.
        self._service.rotation.set_session_actions(
            save=self._service.save_session,
            open=lambda: self._service.open_session(),
            update=self._service.update_and_restart,
        )

        self.host.add(self._image_processor_component.view_rep)

    def destroy(self, *_) -> None:
        self._image_processor_component.destroy()
