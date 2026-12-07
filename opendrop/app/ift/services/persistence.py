# Copyright © 2020, Joseph Berry, Rico Tabor (opendrop.dev@gmail.com)
# OpenDrop is released under the GNU GPL License. You are free to
# modify and distribute the code, but always under the same license
#
# Sessions on disk: which images were being worked on, how they were adjusted
# and which regions were drawn for each of them.

import json
import os
import tempfile
from datetime import datetime
from typing import Optional


def session_dir() -> str:
    base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    return os.path.join(base, 'opendrop-sessions')


def _last_session_path() -> str:
    return os.path.join(session_dir(), 'last-session.json')


def _restore_flag_path() -> str:
    return os.path.join(session_dir(), 'restore-on-start.flag')


def ensure_session_dir() -> str:
    path = session_dir()
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        path = tempfile.gettempdir()

    return path


def new_session_path(name: Optional[str] = None) -> str:
    directory = ensure_session_dir()

    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    label = (name or 'session').strip().replace(' ', '_') or 'session'

    return os.path.join(directory, '{}-{}.json'.format(stamp, label))


def save(state: dict, path: Optional[str] = None) -> str:
    """Write a session to disk and remember it as the last one used."""
    path = path or new_session_path(state.get('name'))

    payload = dict(state)
    payload['saved_at'] = datetime.now().isoformat(timespec='seconds')

    with open(path, 'w', encoding='utf-8') as fp:
        json.dump(payload, fp, indent=2, ensure_ascii=False)

    try:
        with open(_last_session_path(), 'w', encoding='utf-8') as fp:
            json.dump(payload, fp, indent=2, ensure_ascii=False)
    except Exception:
        pass

    return path


def load(path: str) -> dict:
    with open(path, 'r', encoding='utf-8') as fp:
        return json.load(fp)


def list_sessions() -> list:
    """Saved sessions, newest first."""
    directory = session_dir()
    if not os.path.isdir(directory):
        return []

    paths = [
        os.path.join(directory, name)
        for name in os.listdir(directory)
        if name.endswith('.json') and name != 'last-session.json'
    ]

    return sorted(paths, key=os.path.getmtime, reverse=True)


def session_summary(path: str) -> str:
    """One line describing a session file, for the chooser."""
    try:
        state = load(path)
    except Exception:
        return os.path.basename(path)

    images = state.get('images') or []
    regions = state.get('features', {}).get('regions') or {}
    saved_at = (state.get('saved_at') or '').replace('T', ' ')

    # The name comes first: it is what tells two sessions of the same day apart.
    name = (state.get('name') or '').strip()
    if name in ('', 'ift'):
        # Sessions saved before naming existed carry the default; the folder of
        # the images is the next best label ("Vermelha", "esmalte", ...).
        pastas = {os.path.basename(os.path.dirname(str(p))) for p in images}
        pastas.discard('')
        name = ' / '.join(sorted(pastas)) if pastas else '(sem nome)'

    pasta = ''
    if images:
        pasta = os.path.basename(os.path.dirname(str(images[0])))

    partes = [name, saved_at, '{} imagens'.format(len(images)),
              '{} com caixas'.format(len(regions))]
    if pasta and pasta != name:
        partes.append(pasta)

    return '  ·  '.join(partes)


def request_restore(state: dict) -> None:
    """Ask the next start of the program to reopen this session."""
    directory = ensure_session_dir()

    with open(_last_session_path(), 'w', encoding='utf-8') as fp:
        json.dump(state, fp, indent=2, ensure_ascii=False)

    with open(_restore_flag_path(), 'w', encoding='utf-8') as fp:
        fp.write('1')


def consume_restore() -> Optional[dict]:
    """Return the session that should be reopened, once."""
    flag = _restore_flag_path()
    if not os.path.isfile(flag):
        return None

    try:
        os.remove(flag)
    except Exception:
        pass

    try:
        return load(_last_session_path())
    except Exception:
        return None


def load_last() -> Optional[dict]:
    try:
        return load(_last_session_path())
    except Exception:
        return None
