from gi.repository import GObject, Gtk

from opendrop.appfw import Presenter, component, install


@component(
    template_path='./main_menu.ui',
)
class MainMenuPresenter(Presenter):
    FORK_NAME = 'OpenDrop InkBoat'
    FORK_VERSION = '3.6.0-inkboat (07-12)'
    FORK_URL = 'https://github.com/importZeu/opendrop'

    @GObject.Property(type=str)
    def version_text(self) -> str:
        from opendrop import __version__ as version
        base = '  ·  base {}'.format(version) if version else ''
        return '{}{}'.format(self.FORK_VERSION, base)

    def _banner_path(self) -> str:
        """Draw the fork's banner once and return its path ('' on failure)."""
        import os

        try:
            import cv2
            import numpy as np

            path = os.path.join(
                os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'),
                'opendrop-banner.png',
            )

            width, height = 820, 232

            # Vertical gradient background.
            top = np.array([26, 22, 18], dtype=np.float32)      # BGR
            bottom = np.array([44, 36, 30], dtype=np.float32)
            ramp = np.linspace(0, 1, height, dtype=np.float32)[:, None, None]
            image = (top[None, None, :] * (1 - ramp) + bottom[None, None, :] * ramp)
            image = np.repeat(image, width, axis=1).astype(np.uint8)

            # A droplet: round body with a tapered neck.
            body = (150, height - 58)
            radius = 46
            cv2.circle(image, body, radius, (250, 250, 250), -1, lineType=cv2.LINE_AA)

            pts = np.array([
                [body[0] - 7, body[1] - radius + 4],
                [body[0] - 30, 34],
                [body[0] + 30, 34],
                [body[0] + 7, body[1] - radius + 4],
            ], np.int32)
            cv2.fillPoly(image, [pts], (250, 250, 250), lineType=cv2.LINE_AA)

            # Highlights on the body, so it reads as a drop and not a disc.
            cv2.circle(image, (body[0] - 14, body[1] - 14), 9, (255, 255, 255), -1, lineType=cv2.LINE_AA)
            cv2.circle(image, (body[0] + 16, body[1] + 12), 5, (235, 235, 235), -1, lineType=cv2.LINE_AA)

            cv2.putText(image, 'OpenDrop InkBoat', (222, 105),
                        cv2.FONT_HERSHEY_DUPLEX, 1.45, (255, 255, 255), 2, cv2.LINE_AA)
            cv2.putText(image, 'fork of OpenDrop  -  tensiometria de gota pendente',
                        (224, 148), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (200, 200, 205), 1, cv2.LINE_AA)
            cv2.putText(image, 'github.com/importZeu/opendrop  -  ' + self.FORK_VERSION,
                        (224, 182), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (150, 200, 255), 1, cv2.LINE_AA)

            cv2.imwrite(path, image)
            return path
        except Exception:
            return ''

    def after_view_init(self) -> None:
        """Name the fork, say which build it is, and link to the repository.

        Built in code: the .ui templates are packed into data.gresource at build
        time, so editing them would not reach the frozen app.
        """
        from opendrop.utility.diagnostics import log_exception

        try:
            self.host.set_title('{}  —  {}'.format(self.FORK_NAME, self.FORK_VERSION))

            banner = self._banner_path()
            if banner:
                from gi.repository import Gtk as _Gtk
                for child in self.host.get_child().get_children():
                    if isinstance(child, _Gtk.Image):
                        try:
                            child.set_from_file(banner)
                        except Exception:
                            pass
                        break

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
