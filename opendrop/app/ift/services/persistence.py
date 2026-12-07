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


def describe(parent=None, name: str = '', description: str = '') -> Optional[dict]:
    """Ask for the session name and description (both optional)."""
    from gi.repository import Gtk

    dialog = Gtk.Dialog(title='Save session', parent=parent, modal=True)
    dialog.add_buttons('Cancel', Gtk.ResponseType.CANCEL, 'Save', Gtk.ResponseType.ACCEPT)
    dialog.set_default_size(520, 200)

    grid = Gtk.Grid(column_spacing=10, row_spacing=10, margin=16)
    name_entry = Gtk.Entry(text=name or '', hexpand=True)
    description_entry = Gtk.Entry(text=description or '', hexpand=True)

    name_entry.set_placeholder_text('alcohol, water + surfactant, ...')
    description_entry.set_placeholder_text('what this batch is, date, notes')

    grid.attach(Gtk.Label(label='Name', xalign=0), 0, 0, 1, 1)
    grid.attach(name_entry, 1, 0, 1, 1)
    grid.attach(Gtk.Label(label='Description', xalign=0), 0, 1, 1, 1)
    grid.attach(description_entry, 1, 1, 1, 1)

    grid.show_all()
    dialog.get_content_area().pack_start(grid, True, True, 0)

    response = dialog.run()
    chosen = {
        'name': name_entry.get_text().strip(),
        'description': description_entry.get_text().strip(),
    } if response == Gtk.ResponseType.ACCEPT else None

    dialog.destroy()
    return chosen


def export_to_file(state: dict, parent=None) -> Optional[str]:
    """Save the session as a file the user can send to someone else."""
    from gi.repository import Gtk

    suggested = '{}-{}.json'.format(
        datetime.now().strftime('%Y-%m-%d'),
        (state.get('name') or 'session').strip().replace(' ', '_'),
    )

    dialog = Gtk.FileChooserDialog(
        title='Export session', parent=parent,
        action=Gtk.FileChooserAction.SAVE,
    )
    dialog.add_buttons('Cancel', Gtk.ResponseType.CANCEL, 'Save', Gtk.ResponseType.ACCEPT)
    dialog.set_do_overwrite_confirmation(True)
    dialog.set_current_name(suggested)

    response = dialog.run()
    path = dialog.get_filename()
    dialog.destroy()

    if response != Gtk.ResponseType.ACCEPT or not path:
        return None

    return save(state, path=path)


def pick_session_file(parent=None) -> Optional[str]:
    """Choose a session file sent by someone else."""
    from gi.repository import Gtk

    dialog = Gtk.FileChooserDialog(
        title='Open session file', parent=parent,
        action=Gtk.FileChooserAction.OPEN,
    )
    dialog.add_buttons('Cancel', Gtk.ResponseType.CANCEL, 'Open', Gtk.ResponseType.ACCEPT)

    filter_json = Gtk.FileFilter()
    filter_json.set_name('Session (*.json)')
    filter_json.add_pattern('*.json')
    dialog.add_filter(filter_json)
    dialog.set_current_folder(session_dir())

    response = dialog.run()
    path = dialog.get_filename()
    dialog.destroy()

    return path if response == Gtk.ResponseType.ACCEPT else None


def resolve_images(state: dict, session_path: Optional[str] = None) -> list:
    """Find the images of a session, wherever they ended up on this computer.

    The session records the folder the images were in, plus their paths relative
    to it. Absolute paths are tried first (the same computer); then the recorded
    folder, the folder holding the session file and its parents, so a session sent
    alongside a copy of the images opens without editing anything.
    """
    root = state.get('root') or ''
    relatives = state.get('images_relative') or []

    bases = [root]

    if session_path:
        folder = os.path.dirname(os.path.abspath(session_path))
        bases.append(folder)
        bases.append(os.path.join(folder, os.path.basename(root) if root else ''))

        walking = folder
        for _ in range(4):
            walking = os.path.dirname(walking)
            if not walking or walking == os.path.dirname(walking):
                break
            bases.append(walking)

    found = []

    for absolute, relative in zip(state.get('images') or [], relatives):
        if os.path.isfile(absolute):
            found.append(absolute)
            continue

        resolved = None
        for base in bases:
            if not base:
                continue
            candidate = os.path.join(base, relative)
            if os.path.isfile(candidate):
                resolved = candidate
                break

        found.append(resolved or absolute)

    return found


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

    first = os.path.basename(images[0]) if images else '(sem imagens)'

    name = (state.get('name') or '').strip()
    description = (state.get('description') or '').strip()

    label = '{}  ·  {} imagens  ·  {} com caixas  ·  {}'.format(
        saved_at, len(images), len(regions), first,
    )

    if name:
        label = '{}: {}'.format(name, label)

    if description:
        label = '{}  —  {}'.format(label, description)

    return label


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
