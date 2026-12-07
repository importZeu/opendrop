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


from opendrop.app.ift.services.quantities import PendantPhysicalParamsFactory
from opendrop.app.ift.services.features import PendantFeaturesService
from typing import Optional
import math
from gi.repository import GObject, GLib, Gtk
from injector import inject

from opendrop.appfw import component, Presenter

# The FloatEntry widget is referenced in the component template, import it now to make sure it's registered
# with the GLib type system.
from opendrop.widgets.float_entry import FloatEntry


@component(
    template_path='./physical_parameters.ui',
)
class IFTPhysicalParametersFormPresenter(Presenter):
    @inject
    def __init__(self, form: PendantPhysicalParamsFactory, features: PendantFeaturesService) -> None:
        self._form = form
        self._features = features

        self._form_callback_ids = [
            self._form.connect('notify::drop-density', lambda *_: self.notify('drop-density')),
            self._form.connect('notify::continuous-density', lambda *_: self.notify('continuous-density')),
            self._form.connect('notify::needle-diameter', lambda *_: self.notify('needle-diameter')),
            self._form.connect('notify::pixel-scale', lambda *_: self.notify('pixel-scale')),
            self._form.connect('notify::gravity', lambda *_: self.notify('gravity')),
        ]

        self._needle_diameter_connection = self._features.bn_last_features.on_changed.connect(
            self._hdl_needle_detected
        )

    def after_view_init(self) -> None:
        """Add a button that fills the pixel scale in from the detected needle.

        Created here rather than in the UI template so it works without
        rebuilding the compiled GResource bundle.
        """
        self._needle_button = Gtk.Button(label='From needle')
        self._needle_button.set_tooltip_text(
            'Fill the pixel scale in from the needle detected in the image, '
            'using the needle diameter entered above.'
        )
        self._needle_button.set_valign(Gtk.Align.CENTER)
        self._needle_button.connect('clicked', lambda *_: self.fill_pixel_scale_from_needle())
        self.host.attach(self._needle_button, 2, 3, 1, 1)
        self._needle_button.show()

        # Typing the value by hand is the fallback when the needle cannot be
        # measured; this button makes one typed value answer for the batch.
        self._apply_all_button = Gtk.Button(label='Use on all images')
        self._apply_all_button.set_tooltip_text(
            'Use the pixel scale above (px/mm) for every image of the batch. '
            'Type it by hand when the needle measurement cannot be trusted: '
            '79 px/mm, for example.'
        )
        self._apply_all_button.set_valign(Gtk.Align.CENTER)
        self._apply_all_button.connect('clicked', lambda *_: self.apply_pixel_scale_to_all())
        self.host.attach(self._apply_all_button, 3, 3, 1, 1)
        self._apply_all_button.show()

        self._update_needle_button()

    def _hdl_needle_detected(self) -> None:
        self._update_needle_button()

        # Fill in automatically while the field is still empty; never overwrite a
        # value the user typed.
        if not self._form.pixel_scale:
            self.fill_pixel_scale_from_needle()

    def _update_needle_button(self) -> None:
        if getattr(self, '_needle_button', None) is None:
            return

        needle_px = self._get_needle_diameter_px()

        # Always clickable: a disabled button tells the user nothing, and this one
        # is the natural place to explain what is missing.
        self._needle_button.set_sensitive(True)

        if needle_px is None:
            self._needle_button.set_tooltip_text(
                'Agulha ainda não medida — desenhe a caixa "Needle region" sobre o filete '
                '(no meio da agulha, sem encostar na borda da foto).'
            )
        else:
            self._needle_button.set_tooltip_text(
                'Diâmetro detectado: {:.3g} px. Preenche o pixel scale usando o diâmetro '
                'informado acima.'.format(needle_px)
            )

    def _get_needle_diameter_px(self) -> Optional[float]:
        features = self._features.bn_last_features.get()
        if features is None:
            return None

        return features.needle_diameter

    def apply_pixel_scale_to_all(self) -> bool:
        """Use the value in the field (px/mm) for every image of the batch."""
        from opendrop.utility.diagnostics import log

        pixel_per_m = self._form.pixel_scale

        try:
            pixel_per_m = float(pixel_per_m)
        except (TypeError, ValueError):
            pixel_per_m = float('nan')

        if not math.isfinite(pixel_per_m) or pixel_per_m <= 0:
            self._show_pixel_scale_missing()
            return False

        self._form.set_pixel_scale_for_all(pixel_per_m)
        log('pixel scale do campo aplicado a todas as imagens: {:.2f} px/mm'.format(
            pixel_per_m / 1000.0))
        self._show_confirmation(
            'Pixel scale {:.2f} px/mm\naplicado a todas as imagens'.format(pixel_per_m / 1000.0),
            getattr(self, '_apply_all_button', None))
        return True

    def _show_pixel_scale_missing(self) -> None:
        dialog = Gtk.MessageDialog(
            parent=self.host.get_toplevel() if hasattr(self.host, 'get_toplevel') else None,
            modal=True,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.CLOSE,
            text='Pixel scale vazio',
        )
        dialog.format_secondary_text(
            'Digite o pixel scale no campo "Pixel scale (px/mm)" — por exemplo 79 — '
            'e clique em "Use on all images".'
            '\n\n'
            'Este valor é a escala da imagem: 79 significa 79 pixels por milímetro. '
            'Se você já sabe a largura do filete em pixels, é só dividir pelo '
            'diâmetro da agulha em mm.'
        )
        dialog.run()
        dialog.destroy()

    def fill_pixel_scale_from_needle(self) -> bool:
        """Set pixel scale = needle diameter in pixels / needle diameter in mm."""
        needle_px = self._get_needle_diameter_px()
        needle_mm = self.needle_diameter

        if not needle_px:
            self._show_needle_missing()
            return False

        if not needle_mm:
            return False

        # Stored in pixels per metre.
        self._form.pixel_scale = (needle_px / needle_mm) * 1000.0

        self._show_confirmation(
            'Pixel scale = {:.2f} px/mm\n(agulha {:.1f} px ÷ {:.3f} mm)'.format(
                needle_px / needle_mm, float(needle_px), float(needle_mm)))

        return True

    def _show_confirmation(self, text: str, widget=None) -> None:
        """Small box next to the button confirming what was just applied."""
        try:
            anchor = widget if widget is not None else self._needle_button
            popover = Gtk.Popover(relative_to=anchor)
            label = Gtk.Label(label=text, margin=10)
            popover.add(label)
            popover.set_position(Gtk.PositionType.TOP)
            popover.show_all()
            popover.popup()

            def hide():
                try:
                    popover.popdown()
                except Exception:
                    pass
                return False

            GLib.timeout_add(2600, hide)
        except Exception:
            from opendrop.utility.diagnostics import log_exception
            log_exception('parâmetros: falha ao confirmar a ação')

    def _show_needle_missing(self) -> None:

        dialog = Gtk.MessageDialog(
            parent=self.host.get_toplevel() if hasattr(self.host, 'get_toplevel') else None,
            modal=True,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.CLOSE,
            text='Agulha não medida',
        )
        dialog.format_secondary_text(
            'O pixel scale vem da largura da agulha em pixels, e ela ainda não foi medida '
            'nesta imagem.'
            '\n\n'
            'Vá para a página Preparation, escolha "Needle region" e desenhe a caixa sobre '
            'o filete — de preferência no meio da agulha, com uma folga nas laterais. '
            'O programa amplia a caixa sozinho e mede a largura.'
        )
        dialog.run()
        dialog.destroy()

    def destroy(self, *_) -> None:
        for callback_id in self._form_callback_ids:
            self._form.disconnect(callback_id)

        self._needle_diameter_connection.disconnect()

    @GObject.Property
    def drop_density(self) -> Optional[float]:
        return self._form.drop_density

    @drop_density.setter
    def drop_density(self, density: Optional[float]) -> None:
        self._form.drop_density = density

    @GObject.Property
    def continuous_density(self) -> Optional[float]:
        return self._form.continuous_density

    @continuous_density.setter
    def continuous_density(self, density: Optional[float]) -> None:
        self._form.continuous_density = density

    @GObject.Property
    def gravity(self) -> Optional[float]:
        return self._form.gravity

    @gravity.setter
    def gravity(self, gravity: Optional[float]) -> None:
        self._form.gravity = gravity

    @GObject.Property
    def needle_diameter(self) -> Optional[float]:
        needle_diameter_m = self._form.needle_diameter
        if needle_diameter_m is None:
            return None

        # Return needle in millimeters.
        return needle_diameter_m * 1000

    @needle_diameter.setter
    def needle_diameter(self, diameter_mm: Optional[float]) -> None:
        if diameter_mm is None:
            diameter_m = None
        else:
            diameter_m = diameter_mm/1000

        self._form.needle_diameter = diameter_m

    @GObject.Property
    def pixel_scale(self) -> Optional[float]:
        pixel_per_m = self._form.pixel_scale
        if pixel_per_m is None:
            return None

        # The form stores pixels per metre (px_size = 1/pixel_scale is in metres);
        # this field shows pixels per millimetre, so divide by 1000. Multiplying
        # here was displaying a value a million times too large.
        return pixel_per_m / 1000

    @pixel_scale.setter
    def pixel_scale(self, pixel_per_mm: Optional[float]) -> None:
        if pixel_per_mm is None:
            pixel_per_m = None
        else:
            pixel_per_m = pixel_per_mm*1000

        self._form.pixel_scale = pixel_per_m
