# Copyright © 2020, Joseph Berry, Rico Tabor (opendrop.dev@gmail.com)
# OpenDrop is released under the GNU GPL License. You are free to
# modify and distribute the code, but always under the same license
#
# Small facility for leaving a trace when the frozen build has no console.

import os
import tempfile
import traceback
from datetime import datetime


LOG_PATH = os.path.join(
    os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'),
    'opendrop-error.log',
)


def log(message: str) -> None:
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as fp:
            fp.write('[{:%H:%M:%S}] {}\n'.format(datetime.now(), message))
    except Exception:
        pass


def log_exception(message: str) -> None:
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as fp:
            fp.write('[{:%H:%M:%S}] {} ===\n'.format(datetime.now(), message))
            traceback.print_exc(file=fp)
    except Exception:
        pass
