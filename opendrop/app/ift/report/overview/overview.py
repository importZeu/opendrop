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


import math
import os
from typing import Optional, Sequence, Iterable

from gi.repository import GObject, Gtk, Gdk, GLib

from opendrop.app.ift.services.analysis import PendantAnalysisJob
from opendrop.appfw import Presenter, component, install


@component(
    template_path='./overview.ui',
)
class IFTReportOverviewPresenter(Presenter[Gtk.Paned]):
    _analyses = ()
    _selection = None

    _copy_reset_timer = None

    def after_view_init(self) -> None:
        self._add_copy_button()

    def _add_copy_button(self) -> None:
        """Wrap the results table in a box with a 'copy to spreadsheet' button.

        Built in code (rather than in the UI template) so the button can be
        added without touching the compiled GResource UI bundle.
        """
        master = self.host.get_child1()
        if master is None:
            return

        self.host.remove(master)

        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, margin=4)

        self._copy_button = Gtk.Button(label='Copy values')
        self._copy_button.set_tooltip_text(
            'Copy the results table to the clipboard as tab-separated values, '
            'ready to paste into a spreadsheet (Excel, LibreOffice Calc, Google Sheets).'
        )
        self._copy_button.connect('clicked', self._hdl_copy_button_clicked)
        header.pack_end(self._copy_button, False, False, 0)

        container.pack_start(header, False, False, 0)
        container.pack_start(master, True, True, 0)
        container.show_all()

        self.host.pack1(container, resize=False, shrink=False)

    def _hdl_copy_button_clicked(self, *_) -> None:
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(self._build_table_text(), -1)
        clipboard.store()

        self._copy_button.set_label('Copied')

        if self._copy_reset_timer is not None:
            GLib.source_remove(self._copy_reset_timer)

        self._copy_reset_timer = GLib.timeout_add(1500, self._reset_copy_button)

    def _reset_copy_button(self) -> bool:
        self._copy_reset_timer = None
        self._copy_button.set_label('Copy values')
        return GLib.SOURCE_REMOVE

    def _build_table_text(self) -> str:
        """Return the results as tab-separated values, one row per image."""
        analyses = list(self._analyses)

        # Each image is an independent measurement, not a time series, so the
        # first column identifies the image instead of a made-up timestamp.
        header = [
            'Image',
            'IFT [mN/m]',
            'Volume [mm^3]',
            'Surface area [mm^2]',
            'Bond number',
            'Worthington number',
        ]

        lines = ['\t'.join(header)]

        for index, analysis in enumerate(analyses):
            source_path = getattr(analysis, 'source_path', None)
            label = os.path.basename(source_path) if source_path else '#{}'.format(index + 1)

            row = [
                label,
                self._format(1e3 * analysis.bn_interfacial_tension.get(), '.4g'),
                self._format(1e9 * analysis.bn_volume.get(), '.4g'),
                self._format(1e6 * analysis.bn_surface_area.get(), '.4g'),
                self._format(analysis.bn_bond_number.get(), '.4g'),
                self._format(analysis.bn_worthington.get(), '.4g'),
            ]

            lines.append('\t'.join(row))

        lines.append('')
        lines.extend(self._summary_lines(analyses))

        return '\n'.join(lines) + '\n'

    @staticmethod
    def _summary_lines(analyses) -> list:
        """Mean, standard deviation and standard deviation of the mean.

        The standard deviation of the mean (SEM) is what belongs in a report when
        the value quoted is the average of several drops, so it is spelled out in
        its own row instead of being left for the reader to divide by sqrt(n).
        """
        columns = [
            ('IFT [mN/m]', lambda a: 1e3 * a.bn_interfacial_tension.get()),
            ('Volume [mm^3]', lambda a: 1e9 * a.bn_volume.get()),
            ('Surface area [mm^2]', lambda a: 1e6 * a.bn_surface_area.get()),
            ('Bond number', lambda a: a.bn_bond_number.get()),
            ('Worthington number', lambda a: a.bn_worthington.get()),
        ]

        values = {}
        for title, getter in columns:
            collected = []
            for analysis in analyses:
                try:
                    value = getter(analysis)
                except Exception:
                    continue
                if value is None or not math.isfinite(float(value)):
                    continue
                collected.append(float(value))
            values[title] = collected

        def row(label, function):
            cells = [label]
            for title, _ in columns:
                data = values[title]
                cells.append(function(data))
            return '\t'.join(cells)

        def mean(data):
            return format(sum(data) / len(data), '.4g') if data else ''

        def sd(data):
            if len(data) < 2:
                return ''
            average = sum(data) / len(data)
            variance = sum((x - average) ** 2 for x in data) / (len(data) - 1)
            return format(variance ** 0.5, '.3g')

        def sem(data):
            if len(data) < 2:
                return ''
            average = sum(data) / len(data)
            variance = sum((x - average) ** 2 for x in data) / (len(data) - 1)
            return format((variance / len(data)) ** 0.5, '.3g')

        def cv(data):
            if len(data) < 2:
                return ''
            average = sum(data) / len(data)
            if average == 0:
                return ''
            variance = sum((x - average) ** 2 for x in data) / (len(data) - 1)
            return format(100 * variance ** 0.5 / abs(average), '.3g')

        return [
            row('Mean', mean),
            row('SD', sd),
            row('SEM (SD of the mean)', sem),
            row('CV [%]', cv),
            row('n', lambda data: str(len(data))),
        ]

    @staticmethod
    def _format(value: float, spec: str) -> str:
        if value is None or math.isnan(value):
            return ''

        return format(value, spec)

    @install
    @GObject.Property
    def analyses(self) -> Sequence[PendantAnalysisJob]:
        return self._analyses

    @analyses.setter
    def analyses(self, analyses: Iterable[PendantAnalysisJob]) -> None:
        self._analyses = tuple(analyses)

    @GObject.Property
    def selection(self) -> Optional[PendantAnalysisJob]:
        return self._selection

    @selection.setter
    def selection(self, selection: Optional[PendantAnalysisJob]) -> None:
        self._selection = selection
