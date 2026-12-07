"""Compile the fork's changed modules to .pyc (CPython 3.8) inside a copy of the
shipped OpenDrop 3.3.2 Windows build, so the frozen app runs our code.

Run with the 3.8 interpreter:
    py38 python build_windows_patch.py <repo> <dist-dir>
"""
import os
import py_compile
import sys
from pathlib import Path

MODULES = [
    'opendrop/utility/rotation.py',
    'opendrop/app/common/services/acquisition/_acquirer/base.py',
    'opendrop/app/common/services/acquisition/_acquirer/image_sequence.py',
    'opendrop/app/common/services/acquisition/_acquirer/local_storage.py',
    'opendrop/app/common/image_acquisition/configurator/local_storage/component.py',
    'opendrop/widgets/file_chooser_button.py',
    'opendrop/__main__.py',
    'opendrop/app/app.py',
    'opendrop/app/main_menu.py',
    'opendrop/utility/diagnostics.py',
    'opendrop/utility/dump.py',
    'opendrop/features/pendant.py',
    'opendrop/app/ift/ift_experiment.py',
    'opendrop/app/ift/report/report.py',
    'opendrop/widgets/canvas/_canvas.py',
    'opendrop/app/common/image_processing/rotation.py',
    'opendrop/app/common/image_processing/image_processor/component.py',
    'opendrop/app/common/image_processing/plugins/preview/model.py',
    'opendrop/app/ift/image_processing/services/plugins/preview/model.py',
    'opendrop/app/ift/image_processing/image_processing.py',
    'opendrop/app/ift/image_processing/services/image_processing.py',
    'opendrop/app/conan/image_processing/image_processing.py',
    'opendrop/app/conan/image_processing/services/image_processing.py',
    'opendrop/app/ift/services/analysis.py',
    'opendrop/app/ift/services/features.py',
    'opendrop/app/ift/services/quantities.py',
    'opendrop/app/ift/services/session.py',
    'opendrop/app/ift/services/persistence.py',
    'opendrop/app/ift/services/auto_calibration.py',
    'opendrop/app/ift/services/selected_plane.py',
    'opendrop/app/ift/services/laplace_fit.py',
    'opendrop/fit/younglaplace/__init__.py',
    'opendrop/app/ift/image_processing/services/plugins/tool_id.py',
    'opendrop/app/ift/image_processing/services/plugins/exclude_region/__init__.py',
    'opendrop/app/ift/image_processing/services/plugins/exclude_region/component.py',
    'opendrop/app/ift/ift_experiment.py',
    'opendrop/app/ift/report/report.py',
    'opendrop/app/ift/physical_parameters/physical_parameters.py',
    'opendrop/app/ift/report/overview/overview.py',
    'opendrop/app/ift/report/overview/master.py',
    'opendrop/app/ift/report/overview/detail/image.py',
]


def main(repo: str, dist: str) -> int:
    src_root = Path(repo)
    lib_root = Path(dist) / 'opendrop' / 'lib'

    print('python:', sys.version)
    print('src   :', src_root)
    print('dst   :', lib_root)

    missing = [m for m in MODULES if not (src_root / m).is_file()]
    if missing:
        print('missing source files:', missing)
        return 1

    for rel in MODULES:
        src = src_root / rel
        dst = lib_root / (rel[:-3] + '.pyc')
        dst.parent.mkdir(parents=True, exist_ok=True)
        py_compile.compile(str(src), cfile=str(dst), dfile=rel, doraise=True, optimize=0)
        print('{:6d} bytes  {}'.format(dst.stat().st_size, dst.relative_to(lib_root)))

    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1], sys.argv[2]))
