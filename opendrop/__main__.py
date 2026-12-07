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


import sys
import os
import tempfile
import traceback

from opendrop.app import OpendropApplication
from opendrop.appfw import Injector


ERROR_LOG = os.path.join(tempfile.gettempdir(), 'opendrop-error.log')


def _install_error_log() -> None:
    """Write uncaught exceptions somewhere readable — the frozen build has no console."""
    def hook(exc_type, exc_value, exc_tb) -> None:
        try:
            with open(ERROR_LOG, 'a', encoding='utf-8') as fp:
                fp.write('\n=== uncaught exception ===\n')
                traceback.print_exception(exc_type, exc_value, exc_tb, file=fp)
        except Exception:
            pass

        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = hook


def main(*argv) -> int:
    # https://stackoverflow.com/questions/13514031/py2exe-with-multiprocessing-fails-to-run-the-processes#27547300
    import multiprocessing
    multiprocessing.freeze_support()

    _install_error_log()

    from opendrop.utility.diagnostics import log
    log('--- opendrop iniciado (build inkboat) ---')

    injector = Injector()
    app = injector.create_object(OpendropApplication)
    return app.run(argv)


if __name__ == '__main__':
    sys.exit(main(*sys.argv))
