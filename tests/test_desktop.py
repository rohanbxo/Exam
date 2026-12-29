"""The desktop app's own parts. Its window needs Windows, so it is tried there by hand."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from desktop.__main__ import App, message_page
from desktop.server import STATUS_MESSAGE, Server, StartError, is_inkling, is_taken


@pytest.fixture
def program():
    """Another program on a port, which answers /status with whatever a test sets."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(self.server.reply)

        def log_message(self, *_):
            pass

    http = HTTPServer(("127.0.0.1", 0), Handler)
    http.reply = b"hello"
    threading.Thread(target=http.serve_forever, daemon=True).start()
    yield http
    http.shutdown()
    http.server_close()


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr("desktop.__main__.DRAWING_SECONDS", 0)


def use_port(monkeypatch, port: int) -> None:
    monkeypatch.setattr("app.config.settings.port", port)
    monkeypatch.setattr("app.config.settings.groq_api_key", "a key")


def test_joins_an_inkling_that_is_already_running(program, monkeypatch):
    program.reply = json.dumps({"message": STATUS_MESSAGE}).encode()
    use_port(monkeypatch, program.server_port)
    server = Server()
    assert server.start() == f"http://127.0.0.1:{program.server_port}"
    server.stop()
    assert is_inkling(program.server_port)  # It wasn't ours to stop.


def test_status_still_says_what_the_app_looks_for(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    assert TestClient(app).get("/status").json()["message"] == STATUS_MESSAGE


@pytest.mark.parametrize("reply", [b"hello", b"[]", b'{"message": "something else"}'])
def test_says_when_another_program_has_the_port(program, monkeypatch, reply):
    program.reply = reply
    use_port(monkeypatch, program.server_port)
    with pytest.raises(StartError, match=f"port {program.server_port}"):
        Server().start()


@pytest.mark.parametrize("key", ["", "your_groq_api_key_here"])
def test_says_when_the_key_is_missing(monkeypatch, key):
    monkeypatch.setattr("app.config.settings.groq_api_key", key)
    with pytest.raises(StartError, match="GROQ_API_KEY"):
        Server().start()


def test_a_free_port_is_not_taken(program):
    port = program.server_port
    assert is_taken(port)
    program.shutdown()
    program.server_close()
    assert not is_taken(port)


def test_messages_cannot_contain_markup():
    assert "<b>" not in message_page("Title", "a <b> in an error")


class Event:
    def __iadd__(self, handler):
        self.handler = handler
        return self


class FakeWindow:
    def __init__(self) -> None:
        self.events = type("Events", (), {"closing": Event(), "loaded": threading.Event()})()
        self.events.loaded.set()
        self.did: list[str] = []
        self.closed = threading.Event()

    def load_url(self, url):
        self.did.append(url)

    def load_html(self, page):
        self.did.append(page)

    def hide(self):
        self.did.append("hide")

    def evaluate_js(self, script):
        self.did.append(script)

    def destroy(self):
        self.did.append("destroy")
        self.closed.set()


class FakeServer:
    def __init__(self, error=None) -> None:
        self.error = error

    def start(self):
        if self.error:
            raise self.error
        return "address"


def test_notes_are_saved_before_the_window_closes():
    window = FakeWindow()
    app = App(window, FakeServer())
    app.open()
    assert app.on_closing() is False
    assert window.closed.wait(5)
    assert [d if "pagehide" not in d else "save" for d in window.did] == [
        "address", "hide", "save", "destroy",
    ]
    assert app.on_closing() is True


@pytest.mark.parametrize(
    "error, shown", [(StartError("Close the other one"), "Close the other one"), (OSError("x"), "inkling.log")]
)
def test_a_failed_start_is_explained_and_can_be_closed(error, shown):
    window = FakeWindow()
    app = App(window, FakeServer(error))
    app.open()
    assert shown in window.did[0]
    assert app.on_closing() is True


def test_an_earlier_backup_is_never_replaced(tmp_path, monkeypatch):
    from desktop import install

    monkeypatch.setattr(install, "ROOT", tmp_path)
    install.back_up()  # Nothing to copy yet.
    store = tmp_path / "chroma_store"
    store.mkdir()
    (store / "history.db").write_text("first")
    install.back_up()
    (store / "history.db").write_text("second")
    install.back_up()
    assert (tmp_path / "chroma_store-backup" / "history.db").read_text() == "first"


def test_only_inkling_stops_the_installer(program, monkeypatch):
    from desktop import install

    monkeypatch.setattr(install, "SERVER_PORT", program.server_port)
    monkeypatch.setattr(install, "PAGE_PORT", program.server_port)
    assert install.what_is_running() is None
    program.reply = (install.ROOT / "frontend" / "index.html").read_bytes()
    assert "npm run dev" in install.what_is_running()
    program.reply = json.dumps({"message": STATUS_MESSAGE}).encode()
    assert "still open" in install.what_is_running()
