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


from typing import Sequence
import math
import os

from gi.repository import GObject
from injector import Binder, Module, inject, singleton

from opendrop.app.common.services.acquisition import AcquirerType, ImageAcquisitionService
from opendrop.app.ift.analysis_saver import IFTAnalysisSaverOptions
from opendrop.app.ift.analysis_saver.save_functions import save_drops

from .analysis import PendantAnalysisService, PendantAnalysisJob
from .features import PendantFeaturesParamsFactory, PendantFeaturesService
from .quantities import PendantPhysicalParamsFactory
from .younglaplace import YoungLaplaceFitService


_active_sessions = []  # type: list


def get_active_session():
    """The session of the running experiment, if one has been created."""
    return _active_sessions[-1] if _active_sessions else None


class IFTSessionModule(Module):
    def configure(self, binder: Binder):
        binder.bind(ImageAcquisitionService, scope=singleton)

        binder.bind(PendantPhysicalParamsFactory, scope=singleton)
        binder.bind(PendantFeaturesParamsFactory, scope=singleton)

        binder.bind(PendantFeaturesService, scope=singleton)
        binder.bind(YoungLaplaceFitService, scope=singleton)

        binder.bind(PendantAnalysisService, scope=singleton)

        binder.bind(IFTSession, to=IFTSession, scope=singleton)


class IFTSession(GObject.Object):
    @inject
    def __init__(
            self,
            image_acquisition: ImageAcquisitionService,
            features_service: PendantFeaturesService,
            features_params_factory: PendantFeaturesParamsFactory,
            physical_params_factory: PendantPhysicalParamsFactory,
            ylfit_service: YoungLaplaceFitService,
            analysis_service: PendantAnalysisService,
    ) -> None:
        self._analyses = ()
        self._analyses_saved = False

        self._image_acquisition = image_acquisition
        self._features_params_factory = features_params_factory
        self._physical_params_factory = physical_params_factory

        self._features_service = features_service
        self._ylfit_service = ylfit_service

        self._analysis_service = analysis_service

        super().__init__()

        #: Name given by the user when saving; shown in the preparation header.
        self.session_name = None

        self._image_acquisition.use_acquirer_type(AcquirerType.LOCAL_STORAGE)

        #: Making the session reachable without injecting it into every page
        #: (an unsatisfied injection there took the whole page down).
        _active_sessions.append(self)

    def set_session_name(self, name) -> None:
        """Name this session (used in the file name and in the header)."""
        text = (name or '').strip()

        # 'ift' is the placeholder written by older versions; treat it as no name.
        self.session_name = None if text in ('', 'ift') else text

    @GObject.Property(flags=GObject.ParamFlags.READABLE | GObject.ParamFlags.EXPLICIT_NOTIFY)
    def analyses(self) -> Sequence[PendantAnalysisJob]:
        return self._analyses

    @GObject.Property(flags=GObject.ParamFlags.READABLE | GObject.ParamFlags.EXPLICIT_NOTIFY)
    def analyses_saved(self) -> bool:
        return self._analyses_saved

    def safe_to_discard(self) -> bool:
        if self._analyses_saved:
            return True

        if not self._analyses:
            return True

        all_images_replicated = all(
            analysis.is_image_replicated
            for analysis in self._analyses
        )
        if all_images_replicated:
            return True

        return False

    def capture_state(self) -> dict:
        """Everything needed to reopen this work exactly as it is now."""
        acquirer = self._image_acquisition.bn_acquirer.get()

        state = {
            'name': self.session_name or 'ift',
            'images': [],
            'features': self._features_params_factory.export_state(),
            'physical': {},
            'physical_per_image': self._physical_params_factory.export_state(),
            'adjustments': {},
            'current_index': 0,
        }

        if acquirer is not None:
            paths = getattr(acquirer, 'bn_last_loaded_paths', None)
            if paths is not None:
                state['images'] = [str(path) for path in paths.get()]

            try:
                state['adjustments'] = {
                    'rotation': float(acquirer.get_rotation()),
                    'contrast': float(acquirer.get_contrast()),
                    'contrast_overrides': self._contrast_overrides(acquirer),
                    'zoom_factor': float(acquirer.get_zoom()[0]),
                    'zoom_anchor': list(acquirer.get_zoom()[1] or []),
                }
            except Exception:
                pass

            try:
                state['current_index'] = int(acquirer.bn_current_index.get())
            except Exception:
                pass

        physical = self._physical_params_factory.create()
        state['physical'] = {
            'drop_density': physical.drop_density,
            'continuous_density': physical.continuous_density,
            'needle_diameter': physical.needle_diameter,
            'pixel_scale': physical.pixel_scale,
            'gravity': physical.gravity,
        }

        return state

    @staticmethod
    def _contrast_overrides(acquirer) -> dict:
        """Per-image contrasts, if the acquirer keeps them at all."""
        getter = getattr(acquirer, 'get_contrast_overrides', None)
        if getter is None:
            return {}

        try:
            return {str(index): float(value) for index, value in getter().items()}
        except Exception:
            return {}

    def apply_state(self, state: dict) -> None:
        """Reload the images and put back the adjustments and the boxes."""
        from opendrop.utility.diagnostics import log, log_exception

        # The name travels with the session, so reopening it shows which work
        # is on screen.
        try:
            self.set_session_name(state.get('name'))
        except Exception:
            pass

        acquirer = self._image_acquisition.bn_acquirer.get()
        images = [path for path in (state.get('images') or []) if os.path.isfile(path)]

        log('sessão: reabrindo {} imagem(ns)'.format(len(images)))

        if acquirer is not None and images:
            try:
                acquirer.load_image_paths(images)
            except Exception:
                log_exception('sessão: falha ao carregar as imagens')

        physical = state.get('physical') or {}
        for key in ('drop_density', 'continuous_density', 'needle_diameter',
                    'pixel_scale', 'gravity'):
            value = physical.get(key)
            if isinstance(value, (int, float)) and math.isfinite(float(value)):
                try:
                    setattr(self._physical_params_factory, key, float(value))
                except Exception:
                    pass

        adjustments = state.get('adjustments') or {}
        if acquirer is not None:
            try:
                if 'contrast' in adjustments:
                    acquirer.set_contrast(float(adjustments['contrast']))
                if 'rotation' in adjustments:
                    acquirer.set_rotation(float(adjustments['rotation']))

                overrides = adjustments.get('contrast_overrides') or {}
                setter = getattr(acquirer, 'set_contrast_overrides', None)
                if overrides and setter is not None:
                    setter({int(index): float(value)
                            for index, value in overrides.items()})

                zoom_factor = float(adjustments.get('zoom_factor') or 1.0)
                if zoom_factor > 1.0:
                    anchor = adjustments.get('zoom_anchor') or None
                    acquirer.zoom_into(zoom_factor, tuple(anchor) if anchor else None)
            except Exception:
                log_exception('sessão: falha ao reaplicar os ajustes')

        try:
            self._features_params_factory.import_state(state.get('features') or {})
        except Exception:
            log_exception('sessão: falha ao restaurar as caixas')

        try:
            self._physical_params_factory.import_state(state.get('physical_per_image') or {})
        except Exception:
            log_exception('sessão: falha ao restaurar a escala por imagem')

    def start_analyses(self) -> None:
        from opendrop.utility.diagnostics import log

        if self._analyses:
            raise ValueError(
                'Já existe uma análise em andamento. Volte para a página de '
                'tratamento (Back) e clique em Analyse de novo.'
            )

        input_images = self._image_acquisition.acquire_images()
        log('start_analyses: {} imagem(ns) para analisar'.format(len(input_images)))

        if not input_images:
            raise ValueError('Nenhuma imagem carregada. Escolha as imagens na página Acquisition.')

        # Each image is analysed with the boxes drawn for that image, so the
        # regions of one frame never influence the result of another. Images
        # without boxes are skipped instead of silently using someone else's.
        analyses = []
        skipped = 0
        for index, image in enumerate(input_images):
            features_params = self._features_params_factory.params_for_index(index)
            if features_params.drop_region is None or features_params.needle_region is None:
                skipped += 1
                continue

            analyses.append(
                self._analysis_service.analyse(
                    image,
                    features_params=features_params,
                    physical_params=self._physical_params_factory.params_for_index(index),
                )
            )

        log('start_analyses: {} análise(s), {} imagem(ns) sem regiões'.format(len(analyses), skipped))

        if not analyses:
            raise ValueError(
                'Nenhuma imagem tem as regiões da gota e da agulha marcadas.\n\n'
                'Volte para a página Preparation e desenhe as duas caixas em '
                'pelo menos uma imagem.'
            )

        self._analyses = tuple(analyses)
        self._analyses_saved = False
        self.notify('analyses')
        self.notify('analyses_saved')

    def cancel_analyses(self) -> None:
        keep_analyses = []
        for analysis in self._analyses:
            if analysis.bn_status.get() == PendantAnalysisJob.Status.WAITING_FOR_IMAGE:
                # If job is still waiting for image, then delete it
                analysis.cancel()
            else:
                analysis.cancel()
                keep_analyses.append(analysis)

        self._analyses = tuple(keep_analyses)
        self.notify('analyses')

    def clear_analyses(self) -> None:
        self.cancel_analyses()
        self._analyses = ()
        self._analyses_saved = True
        self.notify('analyses')
        self.notify('analyses_saved')

    def save_analyses(self, options: IFTAnalysisSaverOptions) -> None:
        if not self._analyses: return
        save_drops(self._analyses, options)
        self._analyses_saved = True
        self.notify('analyses_saved')

    def create_save_options(self) -> IFTAnalysisSaverOptions:
        return IFTAnalysisSaverOptions()

    def quit(self) -> None:
        self.clear_analyses()
        self._image_acquisition.destroy()
        self._features_service.destroy()
        self._ylfit_service.destroy()
