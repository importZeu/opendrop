"""Apply the session-description and statistics changes in one pass."""
import pathlib
import re

ROOT = pathlib.Path(r'C:\Users\pc\projetos\opendrop')


def edit(relative, pairs, label):
    path = ROOT / relative
    text = path.read_text(encoding='utf-8')
    for old, new in pairs:
        if old not in text:
            raise SystemExit('{}: trecho nao encontrado -> {!r}'.format(label, old[:70]))
        text = text.replace(old, new, 1)
    path.write_text(text, encoding='utf-8')
    print('ok', label)


# ---------------------------------------------------------------- statistics
edit('opendrop/app/ift/report/overview/overview.py', [(
"""            lines.append('\\t'.join(row))

        return '\\n'.join(lines) + '\\n'""",
"""            lines.append('\\t'.join(row))

        lines.append('')
        lines.extend(self._summary_lines(analyses))

        return '\\n'.join(lines) + '\\n'

    @staticmethod
    def _summary_lines(analyses) -> list:
        \"\"\"Mean, standard deviation and standard deviation of the mean.

        The standard deviation of the mean (SEM) is what belongs in a report when
        the value quoted is the average of several drops, so it is spelled out in
        its own row instead of being left for the reader to divide by sqrt(n).
        \"\"\"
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
            return '\\t'.join(cells)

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
        ]""")], 'estatisticas no Copy values')


# ------------------------------------------------------- named session files
edit('opendrop/app/ift/services/persistence.py', [(
"""def save(state: dict, path: Optional[str] = None) -> str:""",
"""def describe(parent=None, name: str = '', description: str = '') -> Optional[dict]:
    \"\"\"Ask for the session name and description (both optional).\"\"\"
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
    \"\"\"Save the session as a file the user can send to someone else.\"\"\"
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
    \"\"\"Choose a session file sent by someone else.\"\"\"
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
    \"\"\"Find the images of a session, wherever they ended up on this computer.

    The session records the folder the images were in, plus their paths relative
    to it. Absolute paths are tried first (the same computer); then the recorded
    folder, the folder holding the session file and its parents, so a session sent
    alongside a copy of the images opens without editing anything.
    \"\"\"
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


def save(state: dict, path: Optional[str] = None) -> str:""")], 'persistencia com nome e exportacao')


# --------------------------------------------------------------- capture state
edit('opendrop/app/ift/services/session.py', [(
"""        state = {
            'name': 'ift',""",
"""        state = {
            'name': getattr(self, 'session_name', None) or 'ift',
            'description': getattr(self, 'session_description', '') or '',""")], 'nome na captura')

edit('opendrop/app/ift/services/session.py', [(
"""            paths = getattr(acquirer, 'bn_last_loaded_paths', None)
            if paths is not None:
                state['images'] = [str(path) for path in paths.get()]""",
"""            paths = getattr(acquirer, 'bn_last_loaded_paths', None)
            if paths is not None:
                state['images'] = [str(path) for path in paths.get()]

            # Store the folder the images live in plus their paths relative to it,
            # so the session still opens when it travels to another computer with
            # the same folder name.
            if state['images']:
                try:
                    root = os.path.commonpath([os.path.dirname(p) for p in state['images']])
                except Exception:
                    root = os.path.dirname(state['images'][0])

                state['root'] = root
                state['images_relative'] = [
                    os.path.relpath(p, root) for p in state['images']
                ]""")], 'caminhos relativos')

edit('opendrop/app/ift/services/session.py', [(
"""        images = [path for path in (state.get('images') or []) if os.path.isfile(path)]""",
"""        from opendrop.app.ift.services import persistence

        images = [
            path for path in persistence.resolve_images(state, getattr(self, 'session_path', None))
            if path and os.path.isfile(path)
        ]""")], 'resolver imagens ao abrir')

print('pronto')
