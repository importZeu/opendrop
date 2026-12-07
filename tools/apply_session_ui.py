"""Name/describe sessions, export and import them, from the Sessions dialog."""
import pathlib

ROOT = pathlib.Path(r'C:\Users\pc\projetos\opendrop')


def edit(relative, pairs, label):
    path = ROOT / relative
    text = path.read_text(encoding='utf-8')
    for old, new in pairs:
        if old not in text:
            raise SystemExit('{}: nao achei -> {!r}'.format(label, old[:70]))
        text = text.replace(old, new, 1)
    path.write_text(text, encoding='utf-8')
    print('ok', label)


edit('opendrop/app/ift/image_processing/services/image_processing.py', [
    # 1. save asks for a name and a description
    ("""        try:
            path = persistence.save(session.capture_state())""",
     """        try:
            state = session.capture_state()

            details = persistence.describe(
                parent=self._parent_window(),
                name=getattr(session, 'session_name', '') or '',
                description=getattr(session, 'session_description', '') or '',
            )

            if details is None:
                log('sessão: salvamento cancelado')
                return None

            if details['name']:
                session.session_name = details['name']
                state['name'] = details['name']

            session.session_description = details['description']
            state['description'] = details['description']

            path = persistence.save(state)"""),

    # 2. export/import buttons in the sessions dialog
    ("""        dialog.add_buttons('Cancel', Gtk.ResponseType.CANCEL, 'Open', Gtk.ResponseType.ACCEPT)""",
     """        dialog.add_buttons(
            'Cancel', Gtk.ResponseType.CANCEL,
            'Export...', 1,
            'Import...', 2,
            'Open', Gtk.ResponseType.ACCEPT,
        )"""),

    ("""        if response == Gtk.ResponseType.ACCEPT and chosen['path']:
            self.open_session_file(chosen['path'])""",
     """        if response == 1:
            self.export_session()
        elif response == 2:
            self.import_session()
        elif response == Gtk.ResponseType.ACCEPT and chosen['path']:
            self.open_session_file(chosen['path'])

    def export_session(self) -> None:
        \"\"\"Write the current work to a file, to hand to someone else.\"\"\"
        from opendrop.app.ift.services import persistence
        from opendrop.utility.diagnostics import log, log_exception

        session = self._session_service()
        if session is None:
            return

        try:
            state = session.capture_state()

            details = persistence.describe(
                parent=self._parent_window(),
                name=getattr(session, 'session_name', '') or '',
                description=getattr(session, 'session_description', '') or '',
            )
            if details is None:
                return

            if details['name']:
                session.session_name = details['name']
                state['name'] = details['name']

            session.session_description = details['description']
            state['description'] = details['description']

            path = persistence.export_to_file(state, parent=self._parent_window())
            if path:
                log('sessão exportada: {}'.format(path))
        except Exception:
            log_exception('sessão: falha ao exportar')

    def import_session(self) -> None:
        \"\"\"Open a session file received from someone else.\"\"\"
        from opendrop.app.ift.services import persistence
        from opendrop.utility.diagnostics import log, log_exception

        try:
            path = persistence.pick_session_file(parent=self._parent_window())
            if not path:
                return

            state = persistence.load(path)

            session = self._session_service()
            if session is not None:
                session.session_path = path

            self.apply_session(state)
            log('sessão importada: {}'.format(path))
        except Exception:
            log_exception('sessão: falha ao importar')"""),
], 'sessoes com nome, exportar e importar')

# 3. apply_state must know where the session file came from, to resolve images
edit('opendrop/app/ift/services/session.py', [
    ("""        from opendrop.app.ift.services import persistence

        images = [""",
     """        from opendrop.app.ift.services import persistence

        if not getattr(self, 'session_path', None):
            self.session_path = None

        images = ["""),
], 'caminho da sessao')

print('pronto')
