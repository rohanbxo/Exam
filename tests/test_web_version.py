"""The simple web version: Cloudflare's search models, no scans, and Groq's own count."""

import asyncio
import io
import json
import subprocess
import sys
import zipfile

import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from llama_index.core import Settings as LlamaSettings
from llama_index.core.schema import NodeWithScore, TextNode
from PIL import Image

from app.config import Settings
from app.main import _address
from app.services import cloudflare as cloudflare_module
from app.services import groq_budget
from app.services import rag_service as rag_module
from app.services.cloudflare import Cloudflare, CloudflareEmbedding, CloudflareReranker
from app.services.limits import DAY, LimitReached
from tests.test_limits import ask
from tests.test_retrieval import service  # noqa: F401  (fixture)
from tests.test_spaces import add, documents, online, spaces, visitor  # noqa: F401  (fixtures)

DAILY_LIMIT = (
    '{"errors":[{"message":"AiError: you have used up your daily free allocation of 10,000 '
    'neurons","code":4006}]}'
)


class FakeCloudflare:
    """Answers like Cloudflare. A test can queue other replies to come first."""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.replies: list[httpx.Response] = []
        self.scores: list[float] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append(body)
        if self.replies:
            return self.replies.pop(0)
        if "contexts" in body:
            result = {"response": [{"id": i, "score": s} for i, s in enumerate(self.scores)]}
        else:
            result = {"data": [[float(len(text)), 1.0] for text in body["text"]]}
        return httpx.Response(200, json={"success": True, "result": result})


@pytest.fixture
def fake():
    return FakeCloudflare()


@pytest.fixture
def cloudflare(fake, monkeypatch):
    monkeypatch.setattr(cloudflare_module.time, "sleep", lambda _: None)
    client = Cloudflare()
    client._client = httpx.Client(base_url="https://cloudflare/", transport=httpx.MockTransport(fake))
    return client


@pytest.fixture
def web(online, cloudflare, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.main.settings.web_version", True)
    monkeypatch.setattr("app.main.settings.rerank_enabled", True)
    monkeypatch.setattr(LlamaSettings, "_embed_model", CloudflareEmbedding(cloudflare))
    monkeypatch.setattr(rag_module, "_reranker", CloudflareReranker(cloudflare))
    return online


@pytest.fixture(autouse=True)
def fresh_budget(monkeypatch):
    monkeypatch.setattr(groq_budget, "_limit", None)


# --- Settings ----------------------------------------------------------------


def test_the_web_version_needs_cloudflare_and_separates_visitors():
    with pytest.raises(ValueError, match="CLOUDFLARE_ACCOUNT_ID"):
        Settings(_env_file=None, groq_api_key="x", web_version=True)
    settings = Settings(
        _env_file=None,
        groq_api_key="x",
        web_version=True,
        cloudflare_account_id="a",
        cloudflare_api_token="b",
    )
    assert settings.separate_spaces


def test_it_starts_without_the_packages_it_leaves_out(tmp_path):
    (tmp_path / "static" / "assets").mkdir(parents=True)
    code = (
        "import sys\n"
        "for name in ('torch', 'transformers', 'sentence_transformers', 'rapidocr', "
        "'llama_index.embeddings.huggingface'): sys.modules[name] = None\n"
        "from app.main import spaces\n"
        "spaces.home.rag.warm_up()\n"
    )
    env = {
        "PYTHONPATH": str(rag_module.__file__).split("/app/")[0],
        "GROQ_API_KEY": "x",
        "WEB_VERSION": "true",
        "CLOUDFLARE_ACCOUNT_ID": "a",
        "CLOUDFLARE_API_TOKEN": "b",
    }
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr


# --- Cloudflare --------------------------------------------------------------


def test_questions_and_passages_are_embedded_as_the_model_expects(fake, cloudflare):
    model = CloudflareEmbedding(cloudflare)
    model.get_query_embedding("What is osmosis?")
    model.get_text_embedding_batch([f"passage {i}" for i in range(60)])

    question, *batches = fake.requests
    assert question["text"][0].endswith("passages: What is osmosis?")
    assert [len(batch["text"]) for batch in batches] == [50, 10]
    assert batches[0]["text"][0] == "passage 0"
    assert {request["pooling"] for request in fake.requests} == {"cls"}


def _candidates(*texts):
    return [NodeWithScore(node=TextNode(text=text), score=0.5) for text in texts]


@pytest.mark.parametrize("scores", [[0.1, 0.9, 0.5], [-3.0, 4.0, 0.2]])
def test_the_reranker_puts_the_best_first(fake, cloudflare, scores):
    fake.scores = scores
    best = CloudflareReranker(cloudflare).rerank("q", _candidates("a", "b", "c"), 2)
    assert [item.node.text for item in best] == ["b", "c"]
    assert all(0 <= item.score <= 1 for item in best)


def test_without_the_reranker_the_order_is_kept(fake, cloudflare):
    fake.replies = [httpx.Response(400, text="bad")]
    best = CloudflareReranker(cloudflare).rerank("q", _candidates("a", "b", "c"), 2)
    assert [item.node.text for item in best] == ["a", "b"]


def test_a_short_outage_is_retried_and_a_wrong_key_is_not(fake, cloudflare):
    fake.replies = [httpx.Response(503), httpx.Response(429)]
    assert cloudflare.run("m", {"text": ["a"]})["data"]
    assert len(fake.requests) == 3
    fake.replies = [httpx.Response(401, text="no")]
    with pytest.raises(RuntimeError, match="401"):
        cloudflare.run("m", {"text": ["a"]})
    assert len(fake.requests) == 4


def test_cloudflares_daily_limit_is_explained(web, fake):
    ana = visitor()
    add(ana, "bio.txt", "Mitochondria produce ATP.")
    fake.scores = [0.5]
    assert "Mitochondria" in ask(ana).text

    fake.replies = [httpx.Response(429, text=DAILY_LIMIT)]
    refused = ana.post("/upload", files={"file": ("b.txt", b"More text.")})
    assert (refused.status_code, "Try again tomorrow" in refused.json()["detail"]) == (429, True)
    fake.replies = [httpx.Response(429, text=DAILY_LIMIT)]
    assert "Try again tomorrow" in ask(ana).text


# --- Scans -------------------------------------------------------------------


def _pdf(path, *pages):
    """Pages of text, with None for a page that is only a picture."""
    with pymupdf.open() as doc:
        for text in pages:
            page = doc.new_page()
            if text:
                page.insert_text((50, 50), text)
            else:
                picture = path.with_suffix(".png")
                Image.new("RGB", (200, 200), "gray").save(picture)
                page.insert_image(page.rect, filename=picture)
        doc.save(path)
    return path.read_bytes()


def test_scans_and_photos_are_refused_and_mixed_files_are_read_in_part(web, tmp_path):
    ana = visitor()
    assert ana.post("/upload", files={"file": ("a.png", b"x")}).status_code == 400
    scan = ana.post("/upload", files={"file": ("s.pdf", _pdf(tmp_path / "s.pdf", None))})
    assert (scan.status_code, "looks like a scan" in scan.json()["detail"]) == (400, True)

    mixed = _pdf(tmp_path / "m.pdf", "Osmosis moves water. " * 6, None, None)
    reply = ana.post("/upload", files={"file": ("m.pdf", mixed)}).json()
    assert reply["details"]["skipped_pages"] == 2
    pages = ana.get("/documents/text", params={"name": "m.pdf"}).json()["pages"]
    assert [page["number"] for page in pages] == [1]
    assert documents(ana) == ["m.pdf"]


# --- Groq's count ------------------------------------------------------------


def _headers(remaining, limit=100):
    return {
        "x-ratelimit-limit-requests": str(limit),
        "x-ratelimit-remaining-requests": str(remaining),
    }


def test_some_of_groqs_day_is_kept_for_the_owner(monkeypatch):
    now = 1_000_000.0
    monkeypatch.setattr(groq_budget.time, "time", lambda: now)
    groq_budget.check(1)  # nothing known yet, such as after a sleep
    groq_budget.note(_headers(31))
    groq_budget.check(1)
    with pytest.raises(LimitReached):
        groq_budget.check(2)
    groq_budget.note({})  # a reply without the headers changes nothing
    groq_budget.note(_headers(0))
    with pytest.raises(LimitReached):
        groq_budget.check(1)
    now += DAY * 0.32  # 32 of the 100 have come back
    groq_budget.check(1)


def test_groqs_count_is_read_from_its_replies(monkeypatch):
    """Through the real client, up to the network."""
    monkeypatch.setattr("app.main.settings.separate_spaces", True)
    monkeypatch.setattr("app.main.settings.web_version", True)
    monkeypatch.setattr(rag_module, "_llm_initialized", False)
    monkeypatch.setattr(rag_module, "_reranker", None)
    for name in ("_llm", "_embed_model", "_node_parser"):
        monkeypatch.setattr(LlamaSettings, name, getattr(LlamaSettings, name))
    rag_module._ensure_llm()
    reply = {
        "id": "1",
        "object": "chat.completion",
        "created": 1,
        "model": "m",
        "choices": [
            {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "Hi"}}
        ],
    }
    LlamaSettings.llm._async_http_client._transport = httpx.MockTransport(
        lambda _: httpx.Response(200, json=reply, headers=_headers(12))
    )
    LlamaSettings.llm._async_http_client._mounts = {}

    assert str(asyncio.run(LlamaSettings.llm.acomplete("Hello"))) == "Hi"
    assert (groq_budget._limit, groq_budget._used) == (100, 88)


def test_a_visitor_is_refused_when_groqs_day_is_nearly_used(web):
    ana = visitor()
    add(ana, "bio.txt", "Mitochondria produce ATP.")
    groq_budget.note(_headers(30))
    assert ask(ana).status_code == 429


def test_the_address_comes_from_cloudflare_only_online(monkeypatch):
    request = httpx.Request("GET", "https://x", headers={"CF-Connecting-IP": "9.9.9.9"})
    request.client = type("Client", (), {"host": "10.0.0.1"})()
    assert _address(request) == "10.0.0.1"
    monkeypatch.setattr("app.main.settings.web_version", True)
    assert _address(request) == "9.9.9.9"


def test_the_page_is_told_which_version_it_is(web):
    details = TestClient(visitor().app).get("/status").json()["details"]
    assert (details["web_version"], details["max_file_mb"]) == (True, 20)


def test_a_word_file_with_too_much_to_unpack_is_refused(web, monkeypatch):
    monkeypatch.setattr("app.utils.document_processor.MAX_UNPACKED_XML_WEB", 1000)
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", "0" * 1001)
    reply = visitor().post("/upload", files={"file": ("big.docx", content.getvalue())})
    assert (reply.status_code, "unpacked" in reply.json()["detail"]) == (400, True)
