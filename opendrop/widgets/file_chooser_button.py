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


from typing import Tuple, Optional, Iterable

from gi.repository import Gtk, GObject


class FileChooserButton(Gtk.Button):
    def __init__(
            self,
            label: str = 'Choose files',
            dialog_title: str = 'Select files',
            file_filter: Optional[Gtk.FileFilter] = None,
            select_multiple: bool = False,
            *args,
            **kwargs
    ):
        super().__init__(label=label, *args, **kwargs)

        self._no_files_label = label
        self._file_paths: Tuple[str] = tuple()

        self.dialog_title = dialog_title

        # Accept a single filter or a sequence of filters (shown as a drop-down
        # in the file dialog).
        if file_filter is None:
            self.file_filters = ()
        elif isinstance(file_filter, Gtk.FileFilter):
            self.file_filters = (file_filter,)
        else:
            self.file_filters = tuple(file_filter)

        self.select_multiple = select_multiple

        self._active_dialog: Optional[Gtk.FileChooserNative] = None

    def do_clicked(self) -> None:
        if self._active_dialog is not None:
            return

        # Gtk.FileChooserDialog (not the native one) because only it can carry an
        # extra widget — the name filter entry below.
        dialog = Gtk.FileChooserDialog(
            title=self.dialog_title,
            parent=self.get_toplevel(),
            action=Gtk.FileChooserAction.OPEN,
        )
        dialog.add_buttons(
            'Cancel', Gtk.ResponseType.CANCEL,
            'Open', Gtk.ResponseType.ACCEPT,
        )
        dialog.props.modal = True
        dialog.set_select_multiple(self.select_multiple)

        for file_filter in self.file_filters:
            dialog.add_filter(file_filter)

        if self.file_filters:
            dialog.set_filter(self.file_filters[0])

        dialog.set_extra_widget(self._build_name_filter_widget(dialog))

        def hdl_file_chooser_dialog_response(dialog: Gtk.FileChooserDialog, response: Gtk.ResponseType):
            if response == Gtk.ResponseType.ACCEPT:
                self.file_paths = dialog.get_filenames()

            dialog.destroy()
            self._active_dialog = None

        dialog.connect('response', hdl_file_chooser_dialog_response)
        dialog.show()

        self._active_dialog = dialog

    # Extensions the app can read; kept here so the name filter never hides a
    # supported image nor shows an unsupported file.
    _IMAGE_EXTENSIONS = (
        '.png', '.jpg', '.jpeg', '.jpe', '.jfif',
        '.bmp', '.tif', '.tiff', '.jp2', '.j2k',
        '.webp', '.pgm', '.ppm', '.pnm', '.hdr',
    )

    def _build_name_filter_widget(self, dialog: Gtk.FileChooserDialog) -> Gtk.Widget:
        """Entry that narrows the file list by (part of) the file name."""
        heading = Gtk.Label(label='Filter by name:', xalign=0)

        entry = Gtk.Entry(hexpand=True)
        entry.set_placeholder_text('e.g. water_in_air01')
        entry.set_activates_default(True)

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, margin=6)
        box.pack_start(heading, False, False, 0)
        box.pack_start(entry, True, True, 0)
        box.show_all()

        name_filter = Gtk.FileFilter()
        name_filter.set_name('Name filter')

        active_filter = [dialog.get_filter()]

        def hdl_filter(flags: Gtk.FileFilterFlags, filter_info: Gtk.FileFilterInfo) -> bool:
            text = entry.get_text().strip().lower()
            if not text:
                return True

            file_name = (filter_info.get_display_name() or '').lower()
            if not file_name.endswith(self._IMAGE_EXTENSIONS):
                return False

            # Allow several terms separated by spaces, e.g. "gota 01".
            return all(term in file_name for term in text.split())

        name_filter.add_custom(Gtk.FileFilterFlags.DISPLAY_NAME, hdl_filter)

        def hdl_entry_changed(*_) -> None:
            if entry.get_text().strip():
                if dialog.get_filter() is not name_filter:
                    active_filter[0] = dialog.get_filter()
                    dialog.set_filter(name_filter)
            elif dialog.get_filter() is name_filter:
                dialog.set_filter(active_filter[0])

        entry.connect('changed', hdl_entry_changed)

        return box

    @GObject.Property
    def file_paths(self) -> Tuple[str]:
        return self._file_paths

    @file_paths.setter
    def file_paths(self, value: Iterable[str]) -> None:
        self._file_paths = tuple(value)

        value_len = len(self._file_paths)

        if value_len == 0:
            self.props.label = self._no_files_label
        elif value_len == 1:
            self.props.label = 'File selected'
        else:
            self.props.label = '{} files selected'.format(value_len)

    get_file_paths = file_paths.fget
    set_file_paths = file_paths.fset
