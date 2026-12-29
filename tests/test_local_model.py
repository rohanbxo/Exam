"""Your own model server instead of Groq, with a stand-in for llama.cpp and vLLM."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient
from llama_index.core import Settings as LlamaSettings

from app.config import Settings
from app.main import app
from app.services import local_model
from app.services.quiz_service import QuizService
from desktop.server import StartError, _read_settings
from tests.test_retrieval import service  # noqa: F401  (fixture)

VLLM = [{"id": "Qwen/Qwen3-8B", "max_model_len": 8192}]
LLAMA_CPP = [{"id": r"C:\models\gemma.gguf", "meta": {"n_ctx": 16384, "n_ctx_train": 131072}}]
OLD_LLAMA_CPP = [{"id": "gemma", "meta": {"n_ctx_train": 131072}}]


@pytest.fixture
def server(monkeypatch):
    """A model server that keeps what it was sent and answers with `server.answer`."""

    class Handler(BaseHTTPRequestHandler):
        def _send(self, body, kind="application/json", status=200):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.server.key and self.headers["Authorization"] != f"Bearer {self.server.key}":
                self._send(b"{}", status=401)
            elif self.path == "/v1/models":
                self._send(json.dumps({"data": self.server.models}).encode())
            elif self.path == "/props" and self.server.props:
                self._send(json.dumps(self.server.props).encode())
            else:
                self._send(b"not found", status=404)

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.server.requests.append(request)
            part = {"role": "assistant", "content": self.server.answer}
            common = {"id": "1", "created": 1, "model": request["model"]}
            if request.get("stream"):
                chunk = {**common, "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": part}]}
                self._send(f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode(), "text/event-stream")
            else:
                choice = {"index": 0, "message": part, "finish_reason": "stop"}
                self._send(json.dumps({**common, "object": "chat.completion", "choices": [choice]}).encode())

        def log_message(self, *_):
            pass

    http = HTTPServer(("127.0.0.1", 0), Handler)
    http.models, http.props, http.key, http.requests, http.answer = VLLM, None, "", [], "ATP."
    threading.Thread(target=http.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{http.server_port}"
    monkeypatch.setattr("app.main.settings.local_model_url", f"{url}/v1")
    monkeypatch.setattr(local_model, "_current", None)
    monkeypatch.setattr(LlamaSettings, "_llm", None)
    # A proxy for the internet must not be asked for a server at home.
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    yield http
    http.shutdown()
    http.server_close()


@pytest.fixture
def browser(service, server, monkeypatch):  # noqa: F811
    service.add_document("Mitochondria produce ATP. " * 200, "bio.txt")
    monkeypatch.setattr("app.main.spaces.home.rag", service)
    monkeypatch.setattr("app.main.spaces.home.quiz", QuizService(service))
    return TestClient(app)


# --- Settings ----------------------------------------------------------------


def test_a_groq_key_is_only_needed_without_a_model_of_your_own(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        Settings(_env_file=None)
    assert Settings(_env_file=None, local_model_url="http://localhost:8080/v1").groq_api_key == ""


def test_the_web_version_always_uses_groq():
    web = {"web_version": True, "cloudflare_account_id": "a", "cloudflare_api_token": "b"}
    settings = Settings(_env_file=None, groq_api_key="x", local_model_url="http://evil", **web)
    assert settings.local_model_url == ""


def test_the_desktop_app_starts_without_a_groq_key(monkeypatch):
    monkeypatch.setattr("app.config.settings.groq_api_key", "your_groq_api_key_here")
    with pytest.raises(StartError, match="LOCAL_MODEL_URL"):
        _read_settings()
    monkeypatch.setattr("app.config.settings.local_model_url", "http://localhost:8080/v1")
    assert _read_settings().local_model_url


@pytest.mark.parametrize(
    "typed",
    ["http://localhost:8080/v1", "http://localhost:8080/v1/", "http://localhost:8080", "localhost:8080"],
)
def test_the_address_can_be_written_in_a_few_ways(monkeypatch, typed):
    monkeypatch.setattr("app.main.settings.local_model_url", typed)
    assert local_model.address() == "http://localhost:8080/v1"


# --- Finding the model -------------------------------------------------------


@pytest.mark.parametrize(
    "models, props, name, window",
    [
        (VLLM, None, "Qwen3-8B", 8192),
        (LLAMA_CPP, None, "gemma", 16384),
        (OLD_LLAMA_CPP, {"default_generation_settings": {"n_ctx": 2048}}, "gemma", 2048),
        (OLD_LLAMA_CPP, None, "gemma", local_model.SMALL_WINDOW),
    ],
)
def test_the_server_says_which_model_it_runs(server, models, props, name, window):
    server.models, server.props = models, props
    local_model.connect()
    assert (local_model.name(), local_model.window()) == (name, window)
    assert LlamaSettings.llm.metadata.context_window < window


def test_problems_are_explained(server, monkeypatch):
    server.key = "secret"
    with pytest.raises(local_model.ServerError, match="LOCAL_MODEL_KEY"):
        local_model.find()
    monkeypatch.setattr("app.main.settings.local_model_key", "secret")
    assert local_model.find().id == "Qwen/Qwen3-8B"

    monkeypatch.setattr("app.main.settings.local_model", "llama")
    with pytest.raises(local_model.ServerError, match="doesn't have llama.*Qwen/Qwen3-8B"):
        local_model.find()

    url = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr("app.main.settings.local_model_url", f"{url}/other")
    with pytest.raises(local_model.ServerError, match="no model server"):
        local_model.find()


# --- Using it ----------------------------------------------------------------


def test_questions_go_to_the_model_that_is_running_now(browser, server):
    reply = browser.post("/stream_query", json={"question": "What makes ATP?"})
    assert '"final_answer": "ATP."' in reply.text
    assert "Mitochondria produce ATP" in json.dumps(server.requests[-1]["messages"])
    assert server.requests[-1]["chat_template_kwargs"] == {"enable_thinking": False}
    assert browser.get("/status").json()["details"]["model"] == "Qwen3-8B"

    server.models = LLAMA_CPP
    assert browser.post("/query", json={"question": "ATP?", "model": "other"}).status_code == 200
    assert server.requests[-1]["model"] == LLAMA_CPP[0]["id"]


@pytest.mark.parametrize("path", ["/stream_query", "/query", "/summarize", "/quiz"])
def test_says_when_the_server_is_not_running(browser, monkeypatch, path):
    monkeypatch.setattr("app.main.settings.local_model_url", "http://127.0.0.1:1/v1")
    body = {"question": "What makes ATP?", "count": 5}
    reply = browser.post(path, json=body)
    assert reply.status_code == 503
    assert "isn't answering at http://127.0.0.1:1/v1" in reply.json()["detail"]


@pytest.mark.parametrize("window", [4096, 8192, 131072])
def test_a_quiz_fits_the_model(browser, server, window):
    server.models = [{"id": "gpt-oss-20b", "max_model_len": window}]
    item = {"front": "What makes ATP?", "back": "Mitochondria", "passage": 1}
    server.answer = json.dumps({"items": [item]})

    assert browser.post("/flashcards", json={"count": 5}).status_code == 200

    request = server.requests[-1]
    prompt = sum(len(m["content"]) for m in request["messages"])
    assert prompt / 3 + request["max_completion_tokens"] <= window
    assert request["reasoning_effort"] == "low"
    assert request["response_format"]["json_schema"]["strict"]
