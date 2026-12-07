# Copyright © 2020, Joseph Berry, Rico Tabor (opendrop.dev@gmail.com)
# OpenDrop is released under the GNU GPL License. You are free to
# modify and distribute the code, but always under the same license
#
# "Exclude area" tool: the box drawn here is flattened to the intensity around
# it before the drop contour is searched for, so a specular reflection (or a
# bubble, or a shadow) inside the drop is not mistaken for the drop surface.


from gi.repository import Gtk

from opendrop.app.common.image_processing.image_processor import ImageProcessorPluginViewContext
from opendrop.app.common.image_processing.plugins.define_region import (
    define_region_plugin_cs, DefineRegionPluginModel,
)
from ..tool_id import ToolID
from opendrop.mvp import ComponentSymbol, View, Presenter

ift_exclude_region_plugin_cs = ComponentSymbol()  # type: ComponentSymbol[None]


@ift_exclude_region_plugin_cs.view(options=['view_context', 'z_index'])
class IFTExcludeRegionPluginView(View['IFTExcludeRegionPluginPresenter', None]):
    def _do_init(self, view_context: ImageProcessorPluginViewContext, z_index: int) -> None:
        self._view_context = view_context

        self.new_component(
            define_region_plugin_cs.factory(
                model=self.presenter.define_region_plugin_model,
                view_context=view_context,
                tool_id=ToolID.EXCLUDE_REGION,
                color=(0.95, 0.75, 0.05),
                label='Exclude area',
                z_index=z_index,
            ),
        )

        tool_ref = view_context.get_tool_item(ToolID.EXCLUDE_REGION)
        self._tool_button_interior = Gtk.Grid(hexpand=True, vexpand=True)
        tool_ref.button_interior.add(self._tool_button_interior)

        tool_button_lbl = Gtk.Label(
            label='Exclude area',
            vexpand=True,
            valign=Gtk.Align.CENTER,
        )
        self._tool_button_interior.add(tool_button_lbl)

        self._tool_button_interior.show_all()

    def _do_destroy(self) -> None:
        self._tool_button_interior.destroy()


@ift_exclude_region_plugin_cs.presenter(options=['model'])
class IFTExcludeRegionPluginPresenter(Presenter['IFTExcludeRegionPluginView']):
    def _do_init(self, model: DefineRegionPluginModel) -> None:
        self.define_region_plugin_model = model
