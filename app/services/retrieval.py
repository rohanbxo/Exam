"""Hybrid retrieval: dense + BM25 candidates, fused with RRF, then reranked.

Dense search is good at paraphrase and weak on exact terms such as names, codes
and formulas; BM25 is the reverse. Reciprocal rank fusion merges the two lists
by rank, so their incomparable scores never need calibrating. A cross-encoder
then reads each question/chunk pair together and picks the final few.
"""

from __future__ import annotations

import asyncio
import logging
from threading import Lock
from typing import Callable, List, Optional, Sequence

import bm25s
import numpy as np
import Stemmer
from llama_index.core.retrievers import BaseRetriever
from llama_index.core.schema import BaseNode, NodeWithScore, QueryBundle

# bm25s logs at DEBUG by default, one line per index build.
logging.getLogger("bm25s").setLevel(logging.WARNING)

# Standard constant from Cormack et al. (2009). Larger values flatten the
# advantage of the very top ranks.
RRF_K = 60


class BM25Index:
    """In-memory keyword index over a fixed list of chunks."""

    def __init__(self, nodes: Sequence[BaseNode]) -> None:
        self._nodes = list(nodes)
        self._stemmer = Stemmer.Stemmer("english")
        self._stem_lock = Lock()
        self._bm25: Optional[bm25s.BM25] = None
        tokens = self._tokenize([n.get_content() for n in self._nodes])
        # bm25s cannot index a corpus with no usable words (e.g. only stopwords).
        if any(tokens):
            self._bm25 = bm25s.BM25()
            self._bm25.index(tokens, show_progress=False)

    def _tokenize(self, texts: List[str]) -> List[List[str]]:
        # PyStemmer objects are not thread-safe, and queries run in worker threads.
        with self._stem_lock:
            return bm25s.tokenize(
                texts,
                stopwords="en",
                stemmer=self._stemmer,
                return_ids=False,
                show_progress=False,
            )

    def search(
        self, query: str, top_k: int, documents: Optional[Sequence[str]] = None
    ) -> List[NodeWithScore]:
        """Best chunks for the query, from the named documents only if any are given."""
        if self._bm25 is None:
            return []
        tokens = self._tokenize([query])
        if not tokens[0]:
            return []
        chosen = None
        if documents is not None:
            chosen = np.array([node.metadata.get("source") in documents for node in self._nodes])
        ids, scores = self._bm25.retrieve(
            tokens, k=min(top_k, len(self._nodes)), show_progress=False, weight_mask=chosen
        )
        # A zero score means no word in common, or a document that was not chosen.
        return [
            NodeWithScore(node=self._nodes[int(i)], score=float(s))
            for i, s in zip(ids[0], scores[0])
            if s > 0
        ]


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[NodeWithScore]], k: int = RRF_K
) -> List[NodeWithScore]:
    """Merge ranked lists. Each list adds 1 / (k + rank) to a chunk's score."""
    scores: dict[str, float] = {}
    nodes: dict[str, BaseNode] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            node_id = item.node.node_id
            nodes.setdefault(node_id, item.node)
            scores[node_id] = scores.get(node_id, 0.0) + 1.0 / (k + rank)
    ordered = sorted(scores, key=lambda node_id: scores[node_id], reverse=True)
    return [NodeWithScore(node=nodes[i], score=scores[i]) for i in ordered]


class CrossEncoderReranker:
    """Scores question/chunk pairs jointly. Scores are relevance in 0..1."""

    def __init__(self, model_name: str) -> None:
        import torch
        from sentence_transformers import CrossEncoder

        self._model = CrossEncoder(model_name, max_length=512)
        self._activation = torch.nn.Sigmoid()

    def rerank(
        self, query: str, candidates: Sequence[NodeWithScore], top_k: int
    ) -> List[NodeWithScore]:
        if not candidates:
            return []
        scores = self._model.predict(
            [(query, c.node.get_content()) for c in candidates],
            activation_fn=self._activation,
            show_progress_bar=False,
        )
        ranked = sorted(zip(candidates, scores), key=lambda p: float(p[1]), reverse=True)
        return [NodeWithScore(node=c.node, score=float(s)) for c, s in ranked[:top_k]]


class HybridRetriever(BaseRetriever):
    """LlamaIndex retriever, so chat and query engines can use it directly."""

    def __init__(
        self,
        dense: BaseRetriever,
        get_bm25: Optional[Callable[[], BM25Index]],
        reranker: Optional[CrossEncoderReranker],
        candidates: int,
        top_k: int,
        documents: Optional[Sequence[str]] = None,
    ) -> None:
        self._documents = documents
        self._dense = dense
        self._get_bm25 = get_bm25
        self._reranker = reranker
        self._candidates = candidates
        self._top_k = top_k
        super().__init__()

    def _retrieve(self, query_bundle: QueryBundle) -> List[NodeWithScore]:
        query = query_bundle.query_str
        results = self._dense.retrieve(query_bundle)
        if self._get_bm25 is not None:
            keyword = self._get_bm25().search(query, self._candidates, self._documents)
            results = reciprocal_rank_fusion([results, keyword])
        if self._reranker is not None:
            return self._reranker.rerank(query, results[: self._candidates], self._top_k)
        return results[: self._top_k]

    async def _aretrieve(self, query_bundle: QueryBundle) -> List[NodeWithScore]:
        # Embedding and reranking are CPU-bound; keep them off the event loop.
        return await asyncio.to_thread(self._retrieve, query_bundle)
