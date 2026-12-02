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
        try:
            minimum, natural = super().do_get_preferred_width()
        except Exception:
            return 240, 480

        return min(minimum, self.MAX_WIDTH), min(natural, self.MAX_WIDTH)

    def do_get_preferred_height(self):
        try:
            minimum, natural = super().do_get_preferred_height()
        except Exception:
            return 180, 360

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
            | Gdk.EventMask.KEY_RELEASE_MASK
            | Gdk.EventMask.SCROLL_MASK
        )

        self._canvas.connect('scroll-event', self._hdl_canvas_scroll)
        self._canvas.connect('key-press-event', self._hdl_canvas_key_press)
        self._canvas.connect('key-release-event', self._hdl_canvas_key_release)
        self._canvas.connect('motion-notify-event', self._hdl_canvas_pan_motion)

        self._space_held = False
        self._pan_origin = None

        self._canvas.show()

        # A Gtk.DrawingArea owns its own GdkWindow, so a sibling label gets
        # painted underneath it; GtkOverlay puts the label in a window above.
        # If the overlay is not available for any reason, fall back to placing
        # the canvas directly — the page must never come up empty.
        try:
            self._canvas_overlay = Gtk.Overlay()
            self._canvas_overlay.add(self._canvas)

            # File name of the frame being treated, overlaid on the image.
            self._name_label = Gtk.Label(xalign=0, label='')
            self._name_label.get_style_context().add_class('image-name')
            self._name_label.set_halign(Gtk.Align.START)
            self._name_label.set_valign(Gtk.Align.START)
            self._name_label.set_margin_start(12)
            self._name_label.set_margin_top(10)
            self._name_label.set_no_show_all(True)
            self._name_label.set_visible(False)
            self._canvas_overlay.add_overlay(self._name_label)
            self._canvas_overlay.set_overlay_pass_through(self._name_label, True)

            self._canvas_overlay.show()
            self._widget.attach(self._canvas_overlay, 0, 0, 2, 1)
        except Exception:
            self._log_adjust_error('building the canvas overlay')
            self._name_label = None
            self._widget.attach(self._canvas, 0, 0, 2, 1)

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
        if getattr(self, '_name_label', None) is None:
            return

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

        clear_btn = Gtk.Button(label='Clear', relief=Gtk.ReliefStyle.NORMAL)
        clear_btn.set_tooltip_text('Remove all rulers')
        clear_btn.connect('clicked', lambda *_: self._clear_rulers())
        row.pack_start(clear_btn, False, False, 0)

        self._ruler_status = Gtk.Label(xalign=0, label='')
        row.pack_start(self._ruler_status, False, False, 4)

        reset_zoom = Gtk.Button(label='Reset view', relief=Gtk.ReliefStyle.NORMAL)
        reset_zoom.set_tooltip_text('Fit the image back into the window.')
        reset_zoom.connect('clicked', lambda *_: self._canvas.zoom(1.0))
        row.pack_start(reset_zoom, False, False, 10)

        self._rotation_bar.pack_start(row, False, False, 0)
        row.show_all()

        self._rulers = []          # [{'center': (x, y), 'radius': float}, ...]
        self._ruler_artists = []   # [(horizontal artist, vertical artist), ...]
        self._ruler_dragging = False
        self._button_state = 0

        # The canvas 'cursor-*' signals only carry the position; modifiers live on
        # the Gdk event, so remember them when the button goes down.
        self._canvas.connect('button-press-event', self._hdl_canvas_button_state)
        self._canvas.connect('button-release-event', self._hdl_canvas_button_state)

        self._canvas.connect('cursor-down', lambda _c, pos: self._hdl_ruler_cursor_down(pos))
        self._canvas.connect('cursor-motion', lambda _c, pos: self._hdl_ruler_cursor_motion(pos))
        self._canvas.connect('cursor-up', lambda _c, pos: self._hdl_ruler_cursor_up(pos))

        self.presenter.bn_active_tool.on_changed.connect(self._hdl_active_tool_changed)

    def _hdl_canvas_button_state(self, widget, event) -> bool:
        self._button_state = event.state

        if self._space_held and event.type == Gdk.EventType.BUTTON_PRESS:
            # Space held: the drag pans the view instead of drawing.
            self._pan_origin = (event.x, event.y)
            self._set_canvas_cursor('grabbing')
            return True

        if event.type == Gdk.EventType.BUTTON_RELEASE and self._pan_origin is not None:
            self._pan_origin = None
            self._set_canvas_cursor('grab' if self._space_held else None)
            return True

        return False  # let the canvas emit cursor-down/up as usual

    def _hdl_canvas_key_press(self, widget, event) -> bool:
        if event.keyval == Gdk.KEY_space:
            if not self._space_held:
                self._space_held = True
                self._set_canvas_cursor('grab')
            return True

        return False

    def _hdl_canvas_key_release(self, widget, event) -> bool:
        if event.keyval == Gdk.KEY_space:
            self._space_held = False
            self._pan_origin = None
            self._set_canvas_cursor()
            return True

        return False

    def _hdl_canvas_pan_motion(self, widget, event) -> bool:
        if self._pan_origin is None:
            return False

        last_x, last_y = self._pan_origin
        self._pan_by(event.x - last_x, event.y - last_y)
        self._pan_origin = (event.x, event.y)

        return True  # consume, so tools do not see the drag

    def _pan_by(self, dx: float, dy: float) -> None:
        horizontal = self._canvas.props.hadjustment
        vertical = self._canvas.props.vadjustment

        if horizontal is not None:
            horizontal.set_value(horizontal.get_value() - dx)
        if vertical is not None:
            vertical.set_value(vertical.get_value() - dy)

    def _set_canvas_cursor(self, name=None) -> None:
        window = self._canvas.get_window()
        if window is None:
            return

        if name is None:
            window.set_cursor(None)
            return

        display = window.get_display()
        try:
            cursor = Gdk.Cursor.new_from_name(display, name)
        except TypeError:
            return

        window.set_cursor(cursor)

    def _hdl_ruler_toggled(self, button: Gtk.ToggleButton) -> None:
        if button.get_active():
            # A drawing tool and the ruler would both react to the same drag.
            self.presenter.activate_tool(None)
            self._clear_rulers()
        else:
            self._ruler_dragging = False

    def _hdl_active_tool_changed(self) -> None:
        if self.presenter.bn_active_tool.get() is not None and self._ruler_toggle.get_active():
            self._ruler_toggle.set_active(False)

    def _hdl_ruler_cursor_down(self, pos) -> None:
        if not self._ruler_toggle.get_active():
            return

        center = (float(pos[0]), float(pos[1]))
        shift = bool(self._button_state & Gdk.ModifierType.SHIFT_MASK \
                     or self._button_state & Gdk.ModifierType.CONTROL_MASK)

        if shift or not self._rulers:
            # Shift (or Ctrl) + click adds another ruler.
            self._rulers.append({'center': center, 'radius': 0.0})
        else:
            # Plain click moves the most recent ruler to the new point.
            self._rulers[-1] = {'center': center, 'radius': 0.0}

        self._ruler_dragging = True

        self._sync_ruler_artists()
        self._draw_rulers()
        self._update_ruler_status()

    def _hdl_ruler_cursor_motion(self, pos) -> None:
        if not self._ruler_dragging or not self._rulers:
            return

        ruler = self._rulers[-1]
        dx = float(pos[0]) - ruler['center'][0]
        dy = float(pos[1]) - ruler['center'][1]

        ruler['radius'] = math.hypot(dx, dy)

        self._draw_rulers()
        self._update_ruler_status()

    def _hdl_ruler_cursor_up(self, pos) -> None:
        self._ruler_dragging = False
        self._button_state = 0

    def _clear_rulers(self) -> None:
        self._rulers = []
        self._ruler_dragging = False

        for horizontal, vertical in self._ruler_artists:
            self._canvas.remove_artist(horizontal)
            self._canvas.remove_artist(vertical)
        self._ruler_artists = []

        self._update_ruler_status()

    def _sync_ruler_artists(self) -> None:
        palette = (
            (1.0, 0.30, 0.30),
            (0.30, 0.75, 1.0),
            (0.35, 0.90, 0.45),
            (1.0, 0.85, 0.25),
        )

        while len(self._ruler_artists) < len(self._rulers):
            color = palette[len(self._ruler_artists) % len(palette)]

            horizontal = LineArtist(stroke_color=color, stroke_width=1, scale_strokes=False)
            vertical = LineArtist(stroke_color=color, stroke_width=1, scale_strokes=False)

            self._canvas.add_artist(horizontal, z_index=5)
            self._canvas.add_artist(vertical, z_index=5)

            self._ruler_artists.append((horizontal, vertical))

    def _draw_rulers(self) -> None:
        for (horizontal, vertical), ruler in zip(self._ruler_artists, self._rulers):
            cx, cy = ruler['center']
            radius = ruler['radius']

            if radius < 1.0:
                horizontal.props.line = None
                vertical.props.line = None
                continue

            horizontal.props.line = Line2((cx - radius, cy), (cx + radius, cy))
            vertical.props.line = Line2((cx, cy - radius), (cx, cy + radius))

    def _update_ruler_status(self) -> None:
        count = len(self._rulers)

        if count == 0:
            self._ruler_status.set_text('shift + click adds a ruler')
            return

        radius = self._rulers[-1]['radius']
        if radius < 1.0:
            self._ruler_status.set_text('{} ruler(s) — hold and drag to stretch'.format(count))
        else:
            self._ruler_status.set_text('{} ruler(s) — arm {:.0f} px ({:.0f} px across)'.format(
                count, radius, 2 * radius))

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
