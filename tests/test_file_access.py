"""The server hands out its own page and the chosen document, and no other file."""

from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.utils.document_processor import Page


@pytest.fixture
def client(tmp_path, monkeypatch):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("the page")
    (static / "favicon.svg").write_text("the icon")
    (tmp_path / "secret.txt").write_text("secret")
    (tmp_path / "static-old").mkdir()
    (tmp_path / "static-old" / "secret.txt").write_text("secret")
    monkeypatch.chdir(tmp_path)
    return TestClient(app)


def test_files_in_the_page_folder_are_served(client):
    assert client.get("/favicon.svg").text == "the icon"
    assert client.get("/").text == "the page"
    assert client.get("/some/address/in/the/page").text == "the page"


def test_files_outside_the_page_folder_are_not(client, tmp_path):
    outside = ["../secret.txt", "../static-old/secret.txt", str(tmp_path / "secret.txt")]
    for path in outside:
        response = client.get("/" + quote(path, safe=""))
        assert (response.status_code, response.text) == (200, "the page"), path


def test_other_websites_cannot_read_replies(client):
    response = client.get("/favicon.svg", headers={"Origin": "https://example.com"})
    assert "access-control-allow-origin" not in response.headers


def test_an_upload_stays_in_the_uploads_folder(client, tmp_path, monkeypatch):
    uploads = tmp_path / "uploads"
    monkeypatch.setattr("app.main.spaces.home.uploads", uploads)
    monkeypatch.setattr("app.main.spaces.home.rag.add_pages", lambda pages, name: None)
    monkeypatch.setattr("app.main.spaces.home.rag.get_indexed_documents", lambda: [])

    async def one_page(path):
        return [Page("Some text.", 1)]

    monkeypatch.setattr("app.main.doc_processor.extract_pages", one_page)

    for name in ("../a.txt", "..\\b.txt", "C:c.txt"):
        assert client.post("/upload", files={"file": (name, b"text")}).status_code == 200

    assert sorted(p.name for p in uploads.iterdir()) == [".._a.txt", ".._b.txt", "C_c.txt"]
