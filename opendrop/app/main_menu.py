from gi.repository import GObject, Gtk

from opendrop.appfw import Presenter, component, install


@component(
    template_path='./main_menu.ui',
)
class MainMenuPresenter(Presenter):
    FORK_NAME = 'OpenDrop InkBoat'
    FORK_VERSION = '3.5.0-inkboat'
    FORK_URL = 'https://github.com/importZeu/opendrop'

    @GObject.Property(type=str)
    def version_text(self) -> str:
        from opendrop import __version__ as version
        base = '  ·  base {}'.format(version) if version else ''
        return '{}{}'.format(self.FORK_VERSION, base)

    def after_view_init(self) -> None:
        """Name the fork, say which build it is, and link to the repository.

        Built in code: the .ui templates are packed into data.gresource at build
        time, so editing them would not reach the frozen app.
        """
        from opendrop.utility.diagnostics import log_exception

        try:
            self.host.set_title(self.FORK_NAME)

            content = self.host.get_child()

            heading = Gtk.Label(use_markup=True, label='<b>{}</b>'.format(self.FORK_NAME))
            heading.set_margin_top(6)
            content.pack_start(heading, False, False, 0)

            link = Gtk.LinkButton(uri=self.FORK_URL, label='github.com/importZeu/opendrop')
            link.set_tooltip_text('Abrir o fork no navegador')
            link.set_image(Gtk.Image.new_from_icon_name('web-browser', Gtk.IconSize.BUTTON))
            link.set_always_show_image(True)
            link.set_halign(Gtk.Align.CENTER)
            content.pack_start(link, False, False, 0)

            content.show_all()
        except Exception:
            log_exception('menu: falha ao montar o cabeçalho do fork')

    def ift_btn_clicked(self, *_) -> None:
        self.ift.emit()

    def conan_btn_clicked(self, *_) -> None:
        self.conan.emit()

    @install
    @GObject.Signal
    def ift(self) -> None: pass

    @install
    @GObject.Signal
    def conan(self) -> None: pass
