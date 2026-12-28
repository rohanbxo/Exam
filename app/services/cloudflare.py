"""The embedding model on Cloudflare Workers AI, for the web version.

It is the same model that otherwise runs inside the app, where it needs more memory than a free
server has. Cloudflare's reranker isn't used, as it made the results worse. See
docs/measurements.md.
"""

import asyncio
import time
from typing import Any, List

import httpx
from llama_index.core.base.embeddings.base import BaseEmbedding
from llama_index.core.bridge.pydantic import PrivateAttr

from app.config import settings
from app.services.limits import LimitReached

EMBED_MODEL = "@cf/baai/bge-small-en-v1.5"

# What the model's authors say to put before a question, but not before a passage.
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

ATTEMPTS = 3


class Cloudflare:
    def __init__(self) -> None:
        self._client = httpx.Client(
            base_url="https://api.cloudflare.com/client/v4/accounts/"
            f"{settings.cloudflare_account_id}/ai/run/",
            headers={"Authorization": f"Bearer {settings.cloudflare_api_token}"},
            timeout=30,
        )

    def run(self, model: str, body: dict) -> dict:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                response = self._client.post(model, json=body)
            except httpx.TransportError:
                if attempt == ATTEMPTS:
                    raise
            else:
                if response.is_success:
                    return response.json()["result"]
                if "daily free allocation" in response.text:
                    raise LimitReached("Inkling has read as much as it can today. Try again tomorrow.")
                if attempt == ATTEMPTS or response.status_code not in (408, 429, 500, 502, 503, 504):
                    raise RuntimeError(
                        f"Cloudflare answered {response.status_code}: {response.text[:300]}"
                    )
            time.sleep(attempt)
        raise AssertionError("unreachable")


class CloudflareEmbedding(BaseEmbedding):
    _cloudflare: Cloudflare = PrivateAttr()

    def __init__(self, cloudflare: Cloudflare, **kwargs: Any) -> None:
        super().__init__(model_name=EMBED_MODEL, embed_batch_size=50, **kwargs)
        self._cloudflare = cloudflare

    def _embed(self, texts: List[str]) -> List[List[float]]:
        # "cls" is how this model was trained. Cloudflare's default is less accurate.
        return self._cloudflare.run(EMBED_MODEL, {"text": texts, "pooling": "cls"})["data"]

    def _get_query_embedding(self, query: str) -> List[float]:
        return self._embed([QUERY_PREFIX + query])[0]

    async def _aget_query_embedding(self, query: str) -> List[float]:
        return await asyncio.to_thread(self._get_query_embedding, query)

    def _get_text_embedding(self, text: str) -> List[float]:
        return self._embed([text])[0]

    def _get_text_embeddings(self, texts: List[str]) -> List[List[float]]:
        return self._embed(texts)
