"""Opens Inkling in its own window: python -m desktop"""

import html
import logging
import os
import sys
import threading
import time
from pathlib import Path

from desktop import ROOT
from desktop.server import Server, StartError

ON_WINDOWS = sys.platform == "win32"
if ON_WINDOWS:
    from desktop import windows

# The window's own files: the log, and what the page remembers, such as dark mode.
OWN_FOLDER = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "Inkling"
LOG = OWN_FOLDER / "inkling.log"

DESK = "#14503f"
DRAWING_SECONDS = 1
MESSAGE_PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><title>Inkling</title>
<style>
  body {{ display: grid; place-items: center; height: 100vh; margin: 0; background: {desk};
          font: 16px/1.5 system-ui, sans-serif; color: #16171a; }}
  main {{ width: min(26rem, 80vw); padding: 2rem; background: #fff; border-top: 10px solid #ffe53b; }}
  h1 {{ margin: 0 0 .5rem; font: 700 1.75rem Georgia, serif; }}
  p {{ margin: 0; overflow-wrap: anywhere; }}
</style>
<main><h1>{title}</h1><p>{text}</p></main></html>"""


def message_page(title: str, text: str) -> str:
    return MESSAGE_PAGE.format(desk=DESK, title=html.escape(title), text=html.escape(text))


class App:
    def __init__(self, window, server: Server) -> None:
        self.window = window
        self.server = server
        self._page_open = False
        self._closing = False
        window.events.closing += self.on_closing

    def open(self) -> None:
        # The window ignores a new page before its first one is up. Loading the models keeps
        # Python busy, so the first page also needs a moment to be drawn.
        if self.window.events.loaded.wait(30) and ON_WINDOWS:
            windows.redraw(self.window)
        time.sleep(DRAWING_SECONDS)
        try:
            address = self.server.start()
        except StartError as error:
            logging.error("Inkling can't start: %s", error)
            self.window.load_html(message_page("Inkling can’t start", str(error)))
        except Exception:
            logging.exception("Inkling can't start")
            text = f"Something went wrong. The details are at the end of this file: {LOG}"
            self.window.load_html(message_page("Inkling can’t start", text))
        else:
            self.window.load_url(address)
            self._page_open = True

    def on_closing(self) -> bool:
        """Whether the window may close now. The first time, the page saves its notes first."""
        if self._closing or not self._page_open or (ON_WINDOWS and windows.is_shutting_down()):
            return True
        self._closing = True
        # The page can't run while this function does, so the rest happens in a thread.
        threading.Thread(target=self._save_and_close, daemon=True).start()
        return False

    def _save_and_close(self) -> None:
        self.window.hide()
        # Notes are saved when a page is left, which a closing window doesn't tell it.
        saving = threading.Thread(
            target=self.window.evaluate_js,
            args=("window.dispatchEvent(new Event('pagehide'))",),
            daemon=True,
        )
        saving.start()
        saving.join(2)
        time.sleep(0.3)  # For the notes to reach the server, which then finishes saving them.
        self.window.destroy()


def write_log() -> None:
    OWN_FOLDER.mkdir(parents=True, exist_ok=True)
    # Without a terminal there is nowhere to print, and some libraries fail when they try.
    sys.stdout = sys.stderr = LOG.open("w", encoding="utf-8", buffering=1)


def main() -> None:
    if ON_WINDOWS:
        if not windows.is_first():
            return
        windows.use_own_taskbar_button()
    write_log()

    import webview

    window = webview.create_window(
        "Inkling",
        html=message_page(
            "Opening Inkling…",
            "This takes a moment. The first time takes a few minutes, because the search "
            "models are downloaded.",
        ),
        width=1280,
        height=860,
        min_size=(480, 480),
        background_color=DESK,
        text_select=True,
        zoomable=True,
    )
    if ON_WINDOWS:
        windows.come_forward_when_opened_again(window)
        windows.redraw_after_minimising(window)
    server = Server()
    app = App(window, server)
    webview.start(
        app.open,
        icon=str(ROOT / "desktop" / "inkling.ico"),
        private_mode=False,
        storage_path=str(OWN_FOLDER / "window"),
    )
    server.stop()
    # A file still being read would otherwise keep Inkling running with no window.
    os._exit(0)


if __name__ == "__main__":
    main()
