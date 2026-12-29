"""The document viewer: a document's text, its original file, and explaining a selection."""

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from llama_index.core import Settings

from app.main import app
from app.services.notes_service import NotesService
from app.services.rag_service import _around
from app.utils.document_processor import Page
from tests.test_retrieval import service  # noqa: F401  (fixture)

SENTENCES = [f"Fact number {i} is about topic {i * 7}." for i in range(300)]


@pytest.fixture
def client(service, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.main.spaces.home.rag", service)
    monkeypatch.setattr("app.main.spaces.home.notes", NotesService(tmp_path / "notes.db"))
    monkeypatch.setattr("app.main.spaces.home.uploads", tmp_path / "uploads")
    (tmp_path / "uploads").mkdir()
    return TestClient(app)


@pytest.mark.parametrize("separator", [" ", "\n"])
def test_a_document_is_put_back_together_from_its_chunks(service, separator):  # noqa: F811
    long = separator.join(SENTENCES)
    service.add_pages([Page(long, 1), Page("Short page.", 2, scanned=True)], "notes.pdf")
    assert service._collection.count() > 3

    first, second = service.get_pages("notes.pdf")

    assert first.text.split() == long.split()
    assert (first.number, first.scanned) == (1, False)
    assert (second.number, second.text, second.scanned) == (2, "Short page.", True)


def test_the_original_is_served_only_where_a_browser_can_show_it(client, service, tmp_path):  # noqa: F811
    for name in ("notes.pdf", "essay.docx", "page title / with slash"):
        service.add_document("Some text.", name)
    (tmp_path / "uploads" / "notes.pdf").write_bytes(b"%PDF")
    (tmp_path / "uploads" / "essay.docx").write_bytes(b"PK")

    def has_file(name):
        return client.get("/documents/text", params={"name": name}).json()["has_file"]

    assert has_file("notes.pdf")
    assert not has_file("essay.docx") and not has_file("page title / with slash")
    response = client.get("/documents/file", params={"name": "notes.pdf"})
    assert (response.content, response.headers["content-type"]) == (b"%PDF", "application/pdf")
    assert client.get("/documents/file", params={"name": "essay.docx"}).status_code == 404
    assert client.get("/documents/text", params={"name": "gone.pdf"}).status_code == 404


def test_a_web_page_title_cannot_reach_files_outside_uploads(client, service, tmp_path):  # noqa: F811
    secret = tmp_path / "secret.pdf"
    secret.write_bytes(b"secret")
    service.add_document("Some text.", "../secret.pdf")

    assert client.get("/documents/file", params={"name": "../secret.pdf"}).status_code == 404
    client.delete("/documents/..%2Fsecret.pdf")
    assert secret.exists()


def test_context_is_centred_on_the_selection_and_limited():
    notes = "\n".join(SENTENCES)

    context = _around(notes, "Fact number 150\nis about", 500)

    assert len(context) == 500
    assert 150 < context.index("Fact number 150 is about") < 350
    assert _around("Short notes.", "not in there", 500) == "Short notes."
    assert _around(notes, SENTENCES[-1], 500).endswith(SENTENCES[-1])


class Model:
    def __init__(self, error=None):
        self.error = error

    async def astream_chat(self, messages, **options):
        self.prompt, self.options = messages[-1].content, options
        if self.error:
            raise self.error

        async def parts():
            for delta in ("It makes ", None, "energy."):
                yield SimpleNamespace(delta=delta)

        return parts()


def _events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line]


def test_a_selection_is_explained_from_its_own_page(client, service, monkeypatch):  # noqa: F811
    service.add_pages([Page("Osmosis moves water.", 1), Page("Mitochondria produce ATP.", 2)], "bio.pdf")
    model = Model()
    monkeypatch.setattr(Settings, "_llm", model)

    response = client.post(
        "/documents/explain", json={"document": "bio.pdf", "page": 2, "text": "ATP"}
    )

    assert _events(response) == [{"token": "It makes "}, {"token": "energy."}]
    assert "Mitochondria produce ATP." in model.prompt and "Osmosis" not in model.prompt


def test_a_rate_limit_is_explained(client, service, monkeypatch):  # noqa: F811
    service.add_document("Some text.", "bio.pdf")
    monkeypatch.setattr(Settings, "_llm", Model(RuntimeError("Error 429: try again in 12.3s")))

    response = client.post("/documents/explain", json={"document": "bio.pdf", "text": "Some"})

    assert "about 12s" in _events(response)[0]["error"]


def test_notes_are_saved_with_their_document_and_survive_its_removal(client, service):  # noqa: F811
    def notes(name):
        return client.get("/documents/text", params={"name": name}).json()["notes"]

    service.add_document("Some text.", "bio.pdf")
    service.add_document("Other text.", "dbms.pdf")
    assert notes("bio.pdf") == ""

    for text in ("ATP", "ATP = energy\n\u0939\u093f"):
        client.put("/documents/notes", json={"document": "bio.pdf", "text": text})
    assert notes("bio.pdf") == "ATP = energy\n\u0939\u093f"
    assert notes("dbms.pdf") == ""

    client.delete("/documents/bio.pdf")
    response = client.put("/documents/notes", json={"document": "bio.pdf", "text": "x"})
    assert response.status_code == 404
    service.add_document("Some text.", "bio.pdf")
    assert notes("bio.pdf") == "ATP = energy\n\u0939\u093f"


def test_scripts_run_whatever_windows_calls_them():
    """The PDF viewer's own script ends in .mjs, which Windows can list as plain text."""
    import mimetypes

    import app.main  # noqa: F401

    assert mimetypes.guess_type("pdf.worker.mjs")[0] == "text/javascript"
