"""Search models that run on Cloudflare Workers AI, for the web version.

They replace the two models that otherwise run inside the app, because those need more memory
than a free server has. The embedding model is the same one. The reranker is a different one.
"""

import asyncio
import logging
import math
import time
from typing import Any, List, Sequence

import httpx
from llama_index.core.base.embeddings.base import BaseEmbedding
from llama_index.core.bridge.pydantic import PrivateAttr
from llama_index.core.schema import NodeWithScore

from app.config import settings
from app.services.limits import LimitReached

EMBED_MODEL = "@cf/baai/bge-small-en-v1.5"
RERANK_MODEL = "@cf/baai/bge-reranker-base"

# What the model's authors say to put before a question, but not before a passage.
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

ATTEMPTS = 3

logger = logging.getLogger("inkling")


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


class CloudflareReranker:
    """Works like CrossEncoderReranker."""

    def __init__(self, cloudflare: Cloudflare) -> None:
        self._cloudflare = cloudflare

    def rerank(
        self, query: str, candidates: Sequence[NodeWithScore], top_k: int
    ) -> List[NodeWithScore]:
        if not candidates:
            return []
        contexts = [{"text": c.node.get_content()} for c in candidates]
        try:
            reply = self._cloudflare.run(
                RERANK_MODEL, {"query": query, "contexts": contexts, "top_k": len(contexts)}
            )
            scores = {int(item["id"]): float(item["score"]) for item in reply["response"]}
        except Exception:
            # The passages are already in a good order, so an answer is still worth giving.
            logger.exception("Reranking failed")
            return list(candidates[:top_k])
        if any(not 0 <= score <= 1 for score in scores.values()):
            scores = {i: 1 / (1 + math.exp(-score)) for i, score in scores.items()}
        best = sorted(scores, key=lambda i: scores[i], reverse=True)[:top_k]
        return [NodeWithScore(node=candidates[i].node, score=scores[i]) for i in best]
