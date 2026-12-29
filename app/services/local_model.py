"""Your own model server, such as llama.cpp or vLLM, used instead of Groq.

Both speak OpenAI's API and say which model they run. Inkling asks before each use, so the
server can be started later than Inkling, or restarted with another model.
"""

import re
from dataclasses import dataclass
from threading import Lock
from typing import Optional
from urllib.parse import urlsplit

import httpx
from llama_index.core import Settings

from app.config import settings

# Used when the server doesn't say how much text its model can take at once.
SMALL_WINDOW = 4096  # tokens

# A computer without a strong graphics card can take minutes to read a long prompt.
REPLY_SECONDS = 600

_lock = Lock()
_current: Optional["Model"] = None


class ServerError(Exception):
    """The model server can't be used, in words for the person running it."""


@dataclass(frozen=True)
class Model:
    id: str
    window: int  # tokens, for the prompt and the reply together


def address() -> str:
    url = settings.local_model_url.strip().rstrip("/")
    if "://" not in url:
        url = f"http://{url}"
    return url if urlsplit(url).path else f"{url}/v1"


def name() -> str:
    """The model's name for the page. llama.cpp can use the path of its file."""
    if _current is None:
        return "your own model"
    return re.split(r"[/\\]", _current.id)[-1].removesuffix(".gguf")


def find() -> Model:
    """Ask the server which model it runs."""
    # The proxy set up on a computer, if any, is for the internet and not for this server.
    headers = {"Authorization": f"Bearer {settings.local_model_key or 'none'}"}
    try:
        with httpx.Client(trust_env=False, headers=headers, timeout=10) as client:
            reply = client.get(f"{address()}/models")
            if reply.status_code in (401, 403):
                raise ServerError(
                    "Your model server needs its key. Put it after LOCAL_MODEL_KEY= in the file "
                    "called .env, and open Inkling again."
                )
            reply.raise_for_status()
            models = {model["id"]: model for model in reply.json()["data"]}
            wanted = settings.local_model or next(iter(models))
            if wanted not in models:
                raise ServerError(
                    f"Your model server doesn't have {wanted}. It has: {', '.join(models)}. "
                    "Change LOCAL_MODEL in the file called .env, and open Inkling again."
                )
            return Model(wanted, _window(client, models[wanted]))
    except httpx.TransportError as e:
        raise ServerError(
            f"Your model server isn't answering at {address()}. Start it, then try again."
        ) from e
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError, StopIteration) as e:
        raise ServerError(
            f"There is no model server at {address()}. Check LOCAL_MODEL_URL in the file "
            "called .env."
        ) from e


def _window(client: httpx.Client, model: dict) -> int:
    # vLLM, then llama.cpp, then older versions of llama.cpp.
    window = model.get("max_model_len") or (model.get("meta") or {}).get("n_ctx")
    if not window:
        try:
            props = client.get(f"{address().removesuffix('/v1')}/props").json()
            window = props["default_generation_settings"]["n_ctx"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            pass
    return window or SMALL_WINDOW


def connect() -> None:
    """Point Inkling at the model the server runs now, or raise ServerError."""
    global _current
    from llama_index.llms.openai_like import OpenAILike

    found = find()
    with _lock:
        if found == _current:
            return
        Settings.llm = OpenAILike(
            model=found.id,
            api_base=address(),
            api_key=settings.local_model_key or "none",
            is_chat_model=True,
            # LlamaIndex fills this with passages, so room for the reply is taken off first.
            context_window=found.window - min(2000, found.window // 4),
            timeout=REPLY_SECONDS,
            max_retries=0,
            http_client=httpx.Client(trust_env=False, timeout=REPLY_SECONDS),
            async_http_client=httpx.AsyncClient(trust_env=False, timeout=REPLY_SECONDS),
            # Models such as Qwen think at length before they answer, which is slow at home and
            # isn't shown. Models without this option ignore it.
            additional_kwargs={
                "extra_body": {"chat_template_kwargs": {"enable_thinking": False}}
            },
        )
        _current = found


def window() -> Optional[int]:
    return _current.window if _current else None
