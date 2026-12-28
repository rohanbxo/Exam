"""Limits for visitors: Groq requests, documents, storage and web pages."""

import asyncio
import zipfile
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import SPACE_COOKIE, _rate_limit_detail, app
from app.services import limits as limits_module
from app.services.limits import DAY, LimitReached, network
from app.services.spaces import new_key
from app.utils import public_web
from app.utils.document_processor import DocumentProcessor
from app.utils.public_web import NotPublicError, is_public
from tests.test_retrieval import service  # noqa: F401  (fixture)
from tests.test_spaces import add, documents, online, spaces, visitor  # noqa: F401  (fixtures)

GROQ_DAILY = (
    "Error code: 429 - rate_limit_exceeded: Rate limit reached in organization org_123 "
    "on requests per day (RPD): Limit 100. Please try again in 14m24s."
)


@pytest.fixture
def allow(monkeypatch):
    def change(**settings):
        for name, value in settings.items():
            monkeypatch.setattr(f"app.main.settings.{name}", value)

    return change


@pytest.fixture
def clock(monkeypatch):
    """Lets a test move time forward."""
    clock = SimpleNamespace(now=1_000_000.0)
    fake = SimpleNamespace(time=lambda: clock.now)
    monkeypatch.setattr("app.services.limits.time", fake)
    monkeypatch.setattr("app.services.spaces.time", fake)
    return clock


def ask(browser, question="What makes ATP?", **body):
    return browser.post("/stream_query", json={"question": question, **body})


# --- Groq --------------------------------------------------------------------


def test_a_visitor_has_a_daily_limit_and_others_are_not_affected(online, allow, clock):  # noqa: F811
    allow(visitor_daily_requests=2)
    ana, ben = visitor(), visitor()
    for browser in (ana, ben):
        add(browser, "bio.txt", "Mitochondria produce ATP.")

    assert ask(ana).status_code == 200
    assert ana.post("/query", json={"question": "ATP?"}).status_code == 200
    refused = ana.post("/summarize", json={})
    assert refused.status_code == 429
    assert "today's limit" in refused.json()["detail"]
    assert ask(ben).status_code == 200

    clock.now += DAY
    assert ask(ana).status_code == 200


def test_every_feature_that_uses_groq_is_counted(online, allow):  # noqa: F811
    allow(visitor_daily_requests=0)
    ana = visitor()
    add(ana, "bio.txt", "Mitochondria produce ATP.")
    for path, body in {
        "/stream_query": {"question": "ATP?"},
        "/query": {"question": "ATP?"},
        "/summarize": {},
        "/quiz": {},
        "/flashcards": {},
        "/documents/explain": {"document": "bio.txt", "text": "ATP"},
    }.items():
        assert ana.post(path, json=body).status_code == 429, path


def test_a_follow_up_counts_as_two(online, allow):  # noqa: F811
    allow(visitor_daily_requests=2)
    ana = visitor()
    add(ana, "bio.txt", "Mitochondria produce ATP.")
    assert ask(ana, session_id="chat").status_code == 200
    assert ask(ana, session_id="chat").status_code == 429
    assert ask(ana, session_id="another").status_code == 200


def test_new_cookies_do_not_give_an_endless_allowance(online, allow):  # noqa: F811
    allow(visitor_daily_requests=1)
    answers = []
    for _ in range(4):
        browser = visitor()
        add(browser, "bio.txt", "Mitochondria produce ATP.")
        answers.append(ask(browser).status_code)
    assert answers == [200, 200, 200, 429]


def test_all_visitors_share_one_limit(online, allow):  # noqa: F811
    allow(all_visitors_daily_requests=2)
    online.limits.use_model("a", "1.1.1.1", 1)
    online.limits.use_model("b", "2.2.2.2", 1)
    with pytest.raises(LimitReached, match="as much as it can"):
        online.limits.use_model("c", "3.3.3.3", 1)


def test_there_are_no_limits_at_home(spaces, allow):  # noqa: F811
    allow(visitor_daily_requests=0, all_visitors_daily_requests=0, visitor_max_documents=0)
    home = TestClient(app)
    add(home, "bio.txt", "Mitochondria produce ATP.")
    assert ask(home).status_code == 200


def test_groq_errors_are_explained_without_naming_the_account(allow):
    assert "daily limit" in _rate_limit_detail(Exception(GROQ_DAILY))
    allow(separate_spaces=True)
    assert _rate_limit_detail(Exception(GROQ_DAILY)).endswith("Try again tomorrow.")


def test_visitors_do_not_see_the_servers_errors(online, monkeypatch):  # noqa: F811
    ana = visitor()
    add(ana, "bio.txt", "Mitochondria produce ATP.")

    async def fail(*_):
        raise RuntimeError("org_123 at /home/secret")

    space = online.for_key(ana.cookies[SPACE_COOKIE])
    for name in ("stream_query", "query", "summarize", "sample_passages"):
        monkeypatch.setattr(space.rag, name, fail)
    for path in ("/stream_query", "/query", "/summarize", "/quiz"):
        assert "org_123" not in ana.post(path, json={"question": "ATP?"}).text


def test_addresses_are_grouped_by_connection():
    assert network("1.2.3.4") == network("::ffff:1.2.3.4") == "1.2.3.4"
    assert network("2001:db8:1:2::a") == network("2001:db8:1:2:ffff::b")
    assert network("2001:db8:1:2::a") != network("2001:db8:1:3::a")


# --- Documents and storage ---------------------------------------------------


def test_a_visitor_can_keep_a_few_documents(online, allow):  # noqa: F811
    allow(visitor_max_documents=1)
    ana = visitor()
    add(ana, "one.txt", "Some text.")
    refused = ana.post("/upload", files={"file": ("two.txt", b"More text.")})
    assert (refused.status_code, "Remove one first" in refused.json()["detail"]) == (400, True)
    add(ana, "one.txt", "A newer version.")
    ana.delete("/documents/one.txt")
    add(ana, "two.txt", "More text.")
    assert documents(ana) == ["two.txt"]


def test_uploads_in_a_day_are_limited(online, monkeypatch):  # noqa: F811
    monkeypatch.setattr(limits_module, "DAILY_UPLOADS", 1)
    ana = visitor()
    add(ana, "one.txt", "Some text.")
    assert ana.post("/upload", files={"file": ("one.txt", b"Again.")}).status_code == 429
    assert ana.post("/scrape_and_index", json={"url": "https://example.com"}).status_code == 429


def test_a_refused_file_leaves_nothing_and_keeps_the_earlier_one(online, allow):  # noqa: F811
    allow(visitor_max_characters=20)
    ana = visitor()
    add(ana, "notes.txt", "The first version.")
    for text in (b"x" * 21, b"   "):
        assert ana.post("/upload", files={"file": ("notes.txt", text)}).status_code == 400
    [kept] = online.for_key(ana.cookies[SPACE_COOKIE]).uploads.iterdir()
    assert (kept.name, kept.read_text()) == ("notes.txt", "The first version.")


def test_a_large_request_is_refused_before_it_is_read(spaces, allow):  # noqa: F811
    allow(max_file_size=1000)
    home = TestClient(app)
    assert home.post("/upload", files={"file": ("a.txt", b"x" * 200_000)}).status_code == 413
    assert home.post("/query", content=b"x" * 2_000_000).status_code == 413
    assert home.post("/query", content=iter([b"no", b"length"])).status_code == 413


def test_nothing_is_added_when_the_disk_is_nearly_full(online, monkeypatch):  # noqa: F811
    ana = visitor()
    add(ana, "one.txt", "Some text.")
    monkeypatch.setattr("app.main.shutil.disk_usage", lambda _: SimpleNamespace(free=1024))
    assert ana.post("/upload", files={"file": ("two.txt", b"text")}).status_code == 507
    assert ana.delete("/documents/one.txt").status_code == 200


def test_a_file_that_unpacks_to_something_huge_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr("app.utils.document_processor.MAX_UNPACKED_BYTES", 1000)
    path = tmp_path / "bomb.docx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", "0" * 1001)
    with pytest.raises(ValueError, match="unpacked"):
        asyncio.run(DocumentProcessor.extract_pages(path))


def test_unused_spaces_are_removed(online, clock, tmp_path):  # noqa: F811
    online.home.rag.add_document("Private notes.", "mine.txt")
    old, current = visitor(), visitor()
    add(old, "old.txt", "Some text.")
    add(current, "current.txt", "Some text.")
    online._recent.clear()
    vectors = {path.parent for path in tmp_path.rglob("data_level0.bin")}
    assert len(vectors) == 3

    clock.now += 29 * DAY
    assert documents(current) == ["current.txt"]
    clock.now += 2 * DAY

    assert online.remove_unused() == 1
    assert online.remove_unused() == 0
    assert documents(current) == ["current.txt"]
    assert online.home.rag.get_indexed_documents() == ["mine.txt"]
    assert not list(tmp_path.rglob("old.txt"))
    assert len([folder for folder in vectors if folder.exists()]) == 2
    assert len(online.home.rag.chroma.list_collections()) == 2
    assert documents(old) == []
    add(old, "again.txt", "Some text.")


def test_new_spaces_from_one_address_are_limited(online, monkeypatch):  # noqa: F811
    monkeypatch.setattr(limits_module, "NEW_SPACES_PER_ADDRESS", 1)
    key = new_key()
    online.for_key(key, "1.1.1.1")
    online.for_key(new_key(), "2.2.2.2")
    with pytest.raises(LimitReached):
        online.for_key(new_key(), "1.1.1.1")
    online.for_key(key, "1.1.1.1")


# --- Web pages ---------------------------------------------------------------


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1", "10.0.0.5", "172.17.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1",
        "0.0.0.0", "224.0.0.1", "::1", "::", "fe80::1", "fd00::1", "::ffff:127.0.0.1",
        "64:ff9b::7f00:1", "2002:7f00:1::",
    ],
)
def test_private_addresses(address):
    assert not is_public(address)


def test_public_addresses():
    assert is_public("8.8.8.8") and is_public("2606:4700:4700::1111")


@pytest.fixture
def private_page():
    """A real web server on this computer, which redirects /away to itself."""

    async def reply(reader, writer):
        line = await reader.readline()
        while (await reader.readline()).strip():
            pass
        if b"/away" in line:
            writer.write(b"HTTP/1.1 302 Found\r\nLocation: /page\r\nContent-Length: 0\r\n\r\n")
        else:
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 6\r\n\r\nsecret")
        await writer.drain()
        writer.close()

    async def run(use):
        async with await asyncio.start_server(reply, "127.0.0.1", 0) as server:
            return await use(server.sockets[0].getsockname()[1])

    return lambda use: asyncio.run(run(use))


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
def test_visitors_cannot_add_pages_from_the_servers_own_network(private_page, allow, host):
    allow(separate_spaces=True)
    with pytest.raises(NotPublicError):
        private_page(lambda port: DocumentProcessor.scrape_url(f"http://{host}:{port}/page"))


def test_at_home_they_can_be_added(private_page, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    _, text = private_page(lambda port: DocumentProcessor.scrape_url(f"http://127.0.0.1:{port}/away"))
    assert text == "secret"


def test_a_redirect_is_checked_too(private_page, allow, monkeypatch):
    allow(separate_spaces=True)
    checked = []

    def first_only(address):
        checked.append(address)
        return len(checked) == 1

    monkeypatch.setattr(public_web, "is_public", first_only)
    with pytest.raises(NotPublicError):
        private_page(lambda port: DocumentProcessor.scrape_url(f"http://127.0.0.1:{port}/away"))
    assert len(checked) == 2


def test_the_checked_address_is_the_one_used(private_page, allow, monkeypatch):
    # The name doesn't exist, so this only works if it isn't looked up a second time.
    allow(separate_spaces=True)
    monkeypatch.setattr(public_web, "is_public", lambda _: True)

    async def fetch(port):
        async def look_up(host, port, **_):
            return [(None, None, None, None, ("127.0.0.1", port))]

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", look_up, raising=False)
        return await DocumentProcessor.scrape_url(f"http://name.invalid:{port}/page")

    assert private_page(fetch)[1] == "secret"


def test_the_public_transport_still_checks_certificates():
    pool = public_web.public_transport()._pool
    assert pool._ssl_context.check_hostname and pool._ssl_context.verify_mode.name == "CERT_REQUIRED"
    assert isinstance(httpx.AsyncHTTPTransport()._pool, type(pool))
