"""Separate spaces for visitors, and commands sent by other websites."""

import gc

import pytest
from fastapi.testclient import TestClient

from app.main import SPACE_COOKIE, app
from app.models.schemas import Flashcard, SourceInfo
from app.services import spaces as spaces_module
from app.services.spaces import Spaces, new_key
from tests.test_retrieval import service  # noqa: F401  (fixture)


@pytest.fixture
def spaces(service, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.main.settings.upload_dir", tmp_path / "uploads")
    fresh = Spaces()
    monkeypatch.setattr("app.main.spaces", fresh)
    return fresh


@pytest.fixture
def online(spaces, tmp_path, monkeypatch):
    monkeypatch.setattr("app.main.settings.separate_spaces", True)
    (tmp_path / "static").mkdir()
    (tmp_path / "static" / "index.html").write_text("the page")
    monkeypatch.chdir(tmp_path)
    return spaces


def visitor() -> TestClient:
    browser = TestClient(app)
    assert browser.get("/").text == "the page"
    return browser


def documents(browser: TestClient) -> list[str]:
    return browser.get("/status").json()["details"]["indexed_documents"]


def add(browser: TestClient, name: str, text: str) -> None:
    response = browser.post("/upload", files={"file": (name, text.encode())})
    assert response.status_code == 200, response.text


def test_visitors_cannot_reach_each_others_things(online):
    ana, ben = visitor(), visitor()
    add(ana, "notes.txt", "Mitochondria produce ATP.")
    ana.put("/documents/notes", json={"document": "notes.txt", "text": "My own point"})
    ana.post("/stream_query", json={"question": "What makes ATP?", "session_id": "chat"})
    ana_space = online.for_key(ana.cookies[SPACE_COOKIE])
    source = SourceInfo(file_name="notes.txt", text="Mitochondria produce ATP.")
    [card] = ana_space.deck.add([Flashcard(front="What makes ATP?", back="Mitochondria", source=source)])

    assert documents(ben) == [] and ben.get("/sessions").json() == []
    assert ben.get("/sessions/chat/messages").json()["messages"] == []
    for path in ("/documents/text", "/documents/file"):
        assert ben.get(path, params={"name": "notes.txt"}).status_code == 404
    assert ben.post("/stream_query", json={"question": "ATP?"}).status_code == 400
    assert ben.post(f"/flashcards/{card.id}/review", json={"knew": True}).status_code == 404

    # The same names in both spaces, and then removing everything in one of them.
    add(ben, "notes.txt", "Joins combine tables.")
    assert ben.get("/documents/text", params={"name": "notes.txt"}).json()["notes"] == ""
    sources = ben.post("/query", json={"question": "Mitochondria?"}).json()["sources"]
    assert [s["text"] for s in sources] == ["Joins combine tables."]
    ben.delete(f"/flashcards/{card.id}")
    ben.delete("/sessions/chat")
    assert ben.post("/reset").status_code == 200

    assert documents(ben) == [] and documents(ana) == ["notes.txt"]
    text = ana.get("/documents/text", params={"name": "notes.txt"}).json()
    assert (text["pages"][0]["text"], text["notes"]) == ("Mitochondria produce ATP.", "My own point")
    assert [p.read_text() for p in ana_space.uploads.iterdir()] == ["Mitochondria produce ATP."]
    assert len(ana.get("/sessions/chat/messages").json()["messages"]) == 2
    assert len(ana.post("/flashcards/due", json={}).json()["cards"]) == 1


def test_a_space_is_found_again_after_a_restart(online, monkeypatch):
    ana = visitor()
    key = ana.cookies[SPACE_COOKIE]
    add(ana, "notes.txt", "Mitochondria produce ATP.")
    ana.get("/")
    assert ana.cookies[SPACE_COOKIE] == key

    monkeypatch.setattr("app.main.spaces", Spaces())

    assert documents(ana) == ["notes.txt"]


def test_the_key_is_kept_safe(online, tmp_path):
    header = TestClient(app).get("/").headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=lax" in header and "secure" not in header
    behind_https = TestClient(app).get("/", headers={"X-Forwarded-Proto": "https"})
    assert "secure" in behind_https.headers["set-cookie"].lower()

    ana = visitor()
    add(ana, "notes.txt", "Some text.")
    assert not list(tmp_path.rglob(f"*{ana.cookies[SPACE_COOKIE]}*"))


@pytest.mark.parametrize("key", [None, "", "short", "../" * 14 + "a"])
def test_without_a_key_nothing_opens(online, tmp_path, key):
    browser = TestClient(app, cookies={SPACE_COOKIE: key} if key is not None else None)
    assert browser.get("/sessions").status_code == 401
    assert browser.post("/reset").status_code == 401
    assert documents(browser) == []  # Also what Docker's health check asks for.
    assert not (tmp_path / "spaces").exists()


def test_at_home_nothing_changes(spaces):
    spaces.home.rag.add_document("Mitochondria produce ATP.", "bio.txt")
    first, second = TestClient(app), TestClient(app)
    assert documents(first) == documents(second) == ["bio.txt"]
    assert not first.cookies


def test_the_home_space_is_hidden_online_and_returns_after(online, monkeypatch):
    online.home.rag.add_document("Private notes.", "mine.txt")
    ana = visitor()
    assert documents(ana) == []
    ana.post("/reset")
    monkeypatch.setattr("app.main.settings.separate_spaces", False)
    assert documents(ana) == ["mine.txt"]


def test_a_busy_space_is_never_opened_twice(online, monkeypatch):
    monkeypatch.setattr(spaces_module, "KEPT_OPEN", 1)
    busy_key = new_key()
    busy = online.for_key(busy_key)
    online.for_key(new_key())
    assert online.for_key(busy_key) is busy

    del busy
    online.for_key(new_key())
    gc.collect()
    assert len(online._open) == 1


# --- Other websites ----------------------------------------------------------


@pytest.mark.parametrize(
    "headers",
    [
        {"Sec-Fetch-Site": "cross-site", "Origin": "https://example.com"},
        {"Sec-Fetch-Site": "same-site", "Origin": "http://localhost:3000"},
        {"Origin": "https://example.com"},
        {"Origin": "null"},
    ],
)
def test_another_website_cannot_send_commands(spaces, headers):
    spaces.home.rag.add_document("Some text.", "bio.txt")
    browser = TestClient(app, headers=headers)
    assert browser.post("/reset").status_code == 403
    assert browser.post("/upload", files={"file": ("a.txt", b"text")}).status_code == 403
    assert spaces.home.rag.get_indexed_documents() == ["bio.txt"]


@pytest.mark.parametrize(
    "headers",
    [
        {},  # not a browser
        {"Origin": "http://192.168.1.5:7860", "Host": "192.168.1.5:7860"},  # a phone at home
        # The dev server's page. The browser vouches for it, whatever host is passed on.
        {"Sec-Fetch-Site": "same-origin", "Origin": "http://localhost:5173", "Host": "localhost:7860"},
    ],
)
def test_the_page_itself_can(spaces, headers):
    assert TestClient(app, headers=headers).post("/reset").status_code == 200
