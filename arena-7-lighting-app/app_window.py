# Vendored from Umbriel-Settings (MIT), adapted for Arena 7 Lighting.
"""Standalone window: Arena's shared Luau UI (panel.luau) rendered as HTML in a QWebEngineView."""

import os
import signal
import socket
import sys

from PySide6.QtCore import QSocketNotifier, QTimer, QUrl
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QMainWindow

# Plain imports from the host dir (the hyphen in the package name
# blocks a package import; the host modules import each other flat).
HOST_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "host")
if HOST_DIR not in sys.path:
    sys.path.insert(0, HOST_DIR)

from api import NoctaliaApi  # noqa: E402
from bridge import Bridge, QtScheduler  # noqa: E402
from paths import app_data_dir, shared_ui_dir  # noqa: E402
from runtime import LuaHost  # noqa: E402
from theme import Theme  # noqa: E402

WEB_DIR = os.path.join(HOST_DIR, "web")
TITLE = "Arena 7 Lighting"
FRAME_TICK_MS = 100  # the panel looks at the live colors this often; 60 ticks/s would be wasted CPU

# Added to the theme's CSS because the web renderer is vendored verbatim. "#root" outranks style.css, which
# loads later: window margins (a Noctalia panel brings its own), and no alpha controls (lights have no alpha).
APP_CSS = """
#root { padding: 16px 10px 16px 16px; }
#root > * > .scroll > .inner { padding-right: 4px !important; }
#root > * > :not(.scroll) { margin-right: 14px; }
#root .picker .alpha-row .label, #root .picker .alpha-row input[type=range] { display: none; }
#root .picker .hex { flex: 1; }
#root [data-key^="light:"] { border: none !important; }
"""


class Page(QWebEnginePage):
    """Keeps JavaScript errors (renderer bugs) for tests.

    The page may only ever show index.html: links, scripts, drops and new windows can't navigate it away."""

    HOME = QUrl.fromLocalFile(os.path.join(WEB_DIR, "index.html"))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.console_errors = []

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        return url.isLocalFile() and url.path() == self.HOME.path()

    def createWindow(self, window_type):
        return None

    def javaScriptConsoleMessage(self, level, message, line, source):
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            text = f"{os.path.basename(source)}:{line}: {message}"
            self.console_errors.append(text)
            print(f"{TITLE} page error: {text}", file=sys.stderr)


def quit_on_signals(app, window):
    """Ctrl+C and SIGTERM (logout, kill) close the window like the close button.

    Python only runs signal handlers between bytecodes and Qt's event loop is native code, so a wakeup
    socket hands the event loop something to do when a signal arrives.
    """
    reader, writer = socket.socketpair()
    writer.setblocking(False)
    signal.set_wakeup_fd(writer.fileno())
    notifier = QSocketNotifier(reader.fileno(), QSocketNotifier.Type.Read, app)
    notifier.activated.connect(lambda *_: reader.recv(64))
    app._signal_wakeup = (reader, writer, notifier)

    def close(*_):
        window.close()
        app.quit()
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, close)


class AppWindow(QMainWindow):
    def __init__(self, app_options=None):
        super().__init__()
        self.setWindowTitle(TITLE)
        # The panel is a narrow attached panel in Noctalia; standalone it gets a window of its own.
        self.resize(480, 760)
        self.data_dir = app_data_dir()

        self.view = QWebEngineView(self)
        self.view.setPage(Page(self.view))
        # a crashed or killed web renderer would leave the window blank: load the page again (on ready, the
        # bridge sends the theme, glyphs and the last tree)
        self.view.page().renderProcessTerminated.connect(lambda status, code: self.view.reload())
        settings = self.view.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        self.setCentralWidget(self.view)

        with open(os.path.join(WEB_DIR, "fonts", "tabler-map.json"), encoding="utf-8") as handle:
            glyphs = handle.read()
        self.bridge = Bridge(glyphs, self.on_ready, self.on_invoke, self.on_key, self)
        self.channel = QWebChannel(self)
        self.channel.registerObject("host", self.bridge)
        self.view.page().setWebChannel(self.channel)

        self.theme = Theme(QApplication.palette, self)
        self.theme.changed.connect(self.send_css)

        self.scheduler = QtScheduler(self)
        self.host = LuaHost(shared_ui_dir(), on_render=self.bridge.send_tree, on_error=self.on_lua_error)
        self.api = NoctaliaApi(self.host, self.scheduler, self.data_dir,
                               on_close=self.close, on_frame_tick=self.on_frame_tick)
        options = {"isApp": True}
        options.update(app_options or {})
        self.host.start("panel.luau", options, self.api.globals())

        # Runs while the panel wants frame ticks (Umbriel's UI re-arms its own timer per frame; Arena's doesn't).
        self.frame_timer = QTimer(self)
        self.frame_timer.setInterval(FRAME_TICK_MS)
        self.frame_timer.timeout.connect(lambda: self.host.call("onFrameTick", FRAME_TICK_MS))

        self.view.load(Page.HOME)

    def on_lua_error(self, error):
        self.host._print_error(error)

    # ------------------------------------------------------------------ bridge callbacks
    def send_css(self, css):
        self.bridge.themeCss.emit(css + APP_CSS)

    def on_ready(self):
        self.send_css(self.theme.css)
        if not getattr(self, "_opened", False):
            self._opened = True
            self.host.call("onOpen")

    def on_invoke(self, callback, args):
        self.host.invoke(callback, *args)

    def on_key(self, chord):
        self.host.call("onKey", chord, True)

    def on_frame_tick(self, wanted):
        if wanted and not self.frame_timer.isActive():
            self.frame_timer.start()
        elif not wanted:
            self.frame_timer.stop()

    def closeEvent(self, event):
        self.host.call("onClose")
        event.accept()
