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


from collections import OrderedDict
from typing import Any, Iterable, Callable, Optional
import math

from gi.repository import Gtk, Gdk

from opendrop.mvp import View, Presenter, ComponentSymbol
from opendrop.mvp.typing import ComponentFactory
from opendrop.utility.bindable.typing import Bindable
from opendrop.geometry import Line2
from opendrop.widgets.canvas import Canvas, CanvasAlign, LineArtist
from opendrop.app.common.image_processing.rotation import RotationBar
from .tool_panel.component import tool_panel_cs, ToolItemRef

image_processor_cs = ComponentSymbol()  # type: ComponentSymbol[Gtk.Widget]


class FitCanvas(Canvas):
    """Canvas with a bounded preferred size.

    The stock canvas reports the whole image size as its *minimum* size, so the
    assistant window grows to the image height (1024 px here) and ends up taller
    than a 1080p screen, hiding the control strip at the bottom. The canvas
    already scales the image to whatever allocation it gets, so capping the
    request only means the window fits — the image is still shown whole.
    """

    MAX_WIDTH = 760
    MAX_HEIGHT = 560

    def do_get_preferred_width(self):
        minimum, natural = super().do_get_preferred_width()
        return min(minimum, self.MAX_WIDTH), min(natural, self.MAX_WIDTH)

    def do_get_preferred_height(self):
        minimum, natural = super().do_get_preferred_height()
        return min(minimum, self.MAX_HEIGHT), min(natural, self.MAX_HEIGHT)


@image_processor_cs.view(options=['tool_ids', 'plugins', 'rotation'])
class ImageProcessorView(View['ImageProcessorPresenter', Gtk.Widget]):
    STYLE = '''
    .image-name {
        background-color: rgba(0, 0, 0, 0.55);
        color: #ffffff;
        padding: 2px 8px;
        border-radius: 4px;
    }
    '''

    _STYLE_PROV = Gtk.CssProvider()
    _STYLE_PROV.load_from_data(bytes(STYLE, 'utf-8'))
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), _STYLE_PROV,
                                             Gtk.STYLE_PROVIDER_PRIORITY_USER)


    def _do_init(self, tool_ids: Iterable[Any], plugins: Iterable[ComponentFactory],
                 rotation: Optional[Any] = None) -> Gtk.Widget:
        self._widget = Gtk.Grid()

        self._canvas = FitCanvas(align=CanvasAlign.FIT, can_focus=True, hexpand=True, vexpand=True)
        self._canvas.add_events(
            Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.ENTER_NOTIFY_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
            | Gdk.EventMask.KEY_PRESS_MASK
            | Gdk.EventMask.SCROLL_MASK
        )

        self._canvas.connect('scroll-event', self._hdl_canvas_scroll)

        self._canvas.show()
        self._widget.attach(self._canvas, 0, 0, 2, 1)

        # File name of the frame being treated, overlaid on the image.
        self._name_label = Gtk.Label(xalign=0, label='')
        self._name_label.get_style_context().add_class('image-name')
        self._name_label.set_halign(Gtk.Align.START)
        self._name_label.set_valign(Gtk.Align.START)
        self._name_label.set_margin_start(12)
        self._name_label.set_margin_top(10)
        self._name_label.set_no_show_all(True)
        self._name_label.set_visible(False)
        self._widget.attach(self._name_label, 0, 0, 2, 1)

        extras_area = Gtk.Grid(hexpand=True, halign=Gtk.Align.END, vexpand=False, margin=5)
        extras_area.show()
        self._widget.attach(extras_area, 1, 1, 1, 1)

        self._tool_item_refs = OrderedDict(
            (tool_id, ToolItemRef())
            for tool_id in tool_ids
        )

        _, self._tool_panel_area = self.new_component(
            tool_panel_cs.factory(
                active_tool=self.presenter.bn_active_tool,
                do_activate_tool=self.presenter.activate_tool,
                tool_item_refs=self._tool_item_refs,
            )
        )

        for plugin in plugins:
            self.new_component(
                plugin.fork(
                    view_context=ImageProcessorPluginViewContext(
                        canvas=self._canvas,
                        extras_area=extras_area,
                        do_get_tool_item=self._get_tool_item,
                    )
                )
            )

        self._tool_panel_area.show()
        self._widget.attach(self._tool_panel_area, 0, 1, 1, 1)

        if rotation is not None:
            # Each piece is independent: a failure in the new controls must not
            # remove the whole strip (and the frozen build has no console, so the
            # traceback goes to a log file).
            self._adjust_log_section = None
            self._rotation_model = rotation

            try:
                self._name_connection = rotation.bn_image_name.on_changed.connect(self._update_image_name)
                self._update_image_name()
            except Exception:
                self._log_adjust_error('wiring the image name label')

            try:
                self._rotation_bar = RotationBar(rotation, margin=5, halign=Gtk.Align.START, hexpand=True)
                self._widget.attach(self._rotation_bar, 0, 2, 2, 1)
                self._rotation_bar.show_all()
            except Exception:
                self._rotation_bar = None
                self._log_adjust_error('building the rotation bar')

            if self._rotation_bar is not None:
                try:
                    self._add_ruler_controls()
                except Exception:
                    self._log_adjust_error('building the ruler controls')

        self._widget.show()

        return self._widget

    def _update_image_name(self) -> None:
        name = self._rotation_model.bn_image_name.get()
        self._name_label.set_text(name)
        self._name_label.set_visible(bool(name))

    def _log_adjust_error(self, what: str) -> None:
        import os
        import tempfile
        import traceback

        path = os.path.join(tempfile.gettempdir(), 'opendrop-adjust-bar.log')
        try:
            with open(path, 'a') as fp:
                fp.write('\n=== failed while {}\n'.format(what))
                traceback.print_exc(file=fp)
        except Exception:
            pass

    def _hdl_canvas_scroll(self, canvas, event) -> bool:
        """Mouse wheel over the image zooms the view (no pixel changes)."""
        if event.direction == Gdk.ScrollDirection.SMOOTH:
            ok, _dx, dy = event.get_scroll_deltas()
            if not ok:
                return False
        elif event.direction == Gdk.ScrollDirection.UP:
            dy = -1.0
        elif event.direction == Gdk.ScrollDirection.DOWN:
            dy = 1.0
        else:
            return False

        factor = 1.15 ** (-dy)
        canvas.zoom(canvas.get_scale() * factor, event.x, event.y)

        return True

    def _add_ruler_controls(self) -> None:
        """Crosshair ruler: click a point, then hold and drag to stretch it."""
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        self._ruler_toggle = Gtk.ToggleButton(label='Ruler')
        self._ruler_toggle.set_tooltip_text(
            'Click a point on the image to place a crosshair, then hold and drag to stretch its '
            'arms. Use it as a straight edge / reference over the drop.'
        )
        self._ruler_toggle.connect('toggled', self._hdl_ruler_toggled)
        row.pack_start(self._ruler_toggle, False, False, 0)

        self._ruler_status = Gtk.Label(xalign=0, label='')
        row.pack_start(self._ruler_status, False, False, 4)

        reset_zoom = Gtk.Button(label='Reset view', relief=Gtk.ReliefStyle.NORMAL)
        reset_zoom.set_tooltip_text('Fit the image back into the window.')
        reset_zoom.connect('clicked', lambda *_: self._canvas.zoom(1.0))
        row.pack_start(reset_zoom, False, False, 10)

        self._rotation_bar.pack_start(row, False, False, 0)
        row.show_all()

        self._ruler_center = None
        self._ruler_radius = 0.0
        self._ruler_dragging = False

        self._ruler_h = LineArtist(stroke_color=(1.0, 0.25, 0.25), stroke_width=1, scale_strokes=False)
        self._ruler_v = LineArtist(stroke_color=(1.0, 0.25, 0.25), stroke_width=1, scale_strokes=False)
        self._canvas.add_artist(self._ruler_h, z_index=5)
        self._canvas.add_artist(self._ruler_v, z_index=5)

        self._canvas.connect('cursor-down', lambda _c, pos: self._hdl_ruler_cursor_down(pos))
        self._canvas.connect('cursor-motion', lambda _c, pos: self._hdl_ruler_cursor_motion(pos))
        self._canvas.connect('cursor-up', lambda _c, pos: self._hdl_ruler_cursor_up(pos))

        self.presenter.bn_active_tool.on_changed.connect(self._hdl_active_tool_changed)

    def _hdl_ruler_toggled(self, button: Gtk.ToggleButton) -> None:
        if button.get_active():
            # A drawing tool and the ruler would both react to the same drag.
            self.presenter.activate_tool(None)
            self._ruler_center = None
            self._ruler_radius = 0.0
            self._draw_ruler()
            self._update_ruler_status()
        else:
            self._ruler_dragging = False

    def _hdl_active_tool_changed(self) -> None:
        if self.presenter.bn_active_tool.get() is not None and self._ruler_toggle.get_active():
            self._ruler_toggle.set_active(False)

    def _hdl_ruler_cursor_down(self, pos) -> None:
        if not self._ruler_toggle.get_active():
            return

        self._ruler_center = (float(pos[0]), float(pos[1]))
        self._ruler_radius = 0.0
        self._ruler_dragging = True

        self._draw_ruler()
        self._update_ruler_status()

    def _hdl_ruler_cursor_motion(self, pos) -> None:
        if not self._ruler_dragging or self._ruler_center is None:
            return

        dx = float(pos[0]) - self._ruler_center[0]
        dy = float(pos[1]) - self._ruler_center[1]

        self._ruler_radius = math.hypot(dx, dy)

        self._draw_ruler()
        self._update_ruler_status()

    def _hdl_ruler_cursor_up(self, pos) -> None:
        self._ruler_dragging = False

    def _draw_ruler(self) -> None:
        center = self._ruler_center
        radius = self._ruler_radius

        if center is None or radius < 1.0:
            self._ruler_h.props.line = None
            self._ruler_v.props.line = None
            return

        cx, cy = center

        self._ruler_h.props.line = Line2((cx - radius, cy), (cx + radius, cy))
        self._ruler_v.props.line = Line2((cx, cy - radius), (cx, cy + radius))

    def _update_ruler_status(self) -> None:
        if self._ruler_center is None:
            self._ruler_status.set_text('')
        elif self._ruler_radius < 1.0:
            self._ruler_status.set_text('hold and drag to stretch')
        else:
            self._ruler_status.set_text('arm {:.0f} px ({:.0f} px across)'.format(
                self._ruler_radius, 2 * self._ruler_radius))

    def _get_tool_item(self, tool_id: Any) -> ToolItemRef:
        return self._tool_item_refs[tool_id]

    def _do_destroy(self) -> None:
        rotation_bar = getattr(self, '_rotation_bar', None)
        if rotation_bar is not None:
            rotation_bar.disconnect()

        self._widget.destroy()


class ImageProcessorPluginViewContext:
    def __init__(
            self,
            canvas: Canvas,
            extras_area: Gtk.Grid,
            do_get_tool_item: Callable[[Any], ToolItemRef]
    ) -> None:
        self.canvas = canvas
        self.extras_area = extras_area
        self._do_get_tool_item = do_get_tool_item

    def get_tool_item(self, tool_id: Any) -> ToolItemRef:
        return self._do_get_tool_item(tool_id)


@image_processor_cs.presenter(options=['active_tool', 'rotation'])
class ImageProcessorPresenter(Presenter['ImageProcessorView']):
    def _do_init(self, active_tool: Bindable[Any], rotation: Optional[Any] = None) -> None:
        self.bn_active_tool = active_tool
        self.rotation = rotation

    def activate_tool(self, tool_id: Any) -> None:
        self.bn_active_tool.set(tool_id)
