"""Retrieval tests. They use a fake embedder and reranker, so no downloads."""

import asyncio
import hashlib

import pytest
from llama_index.core import MockEmbedding, Settings
from llama_index.core.llms import MockLLM
from llama_index.core.schema import NodeWithScore, TextNode

from app.services import rag_service as rag_module
from app.services.rag_service import RAGService
from app.services.retrieval import (
    BM25Index,
    HybridRetriever,
    reciprocal_rank_fusion,
)


def _node(node_id: str, text: str = "text") -> TextNode:
    return TextNode(id_=node_id, text=text)


def _ranked(*ids: str) -> list[NodeWithScore]:
    return [NodeWithScore(node=_node(i), score=1.0) for i in ids]


class HashEmbedding(MockEmbedding):
    """Deterministic but meaningless vectors, so only BM25 can find the match."""

    def _vector(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode()).digest()
        return [b / 255 for b in digest[: self.embed_dim]]

    def _get_query_embedding(self, query: str) -> list[float]:
        return self._vector(query)

    def _get_text_embedding(self, text: str) -> list[float]:
        return self._vector(text)


class KeywordReranker:
    """Puts chunks containing a given word first."""

    def __init__(self, word: str) -> None:
        self.word = word
        self.seen: list[str] = []

    def rerank(self, query, candidates, top_k):
        self.seen = [c.node.node_id for c in candidates]
        scored = [
            NodeWithScore(node=c.node, score=1.0 if self.word in c.node.get_content() else 0.0)
            for c in candidates
        ]
        return sorted(scored, key=lambda c: c.score, reverse=True)[:top_k]


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr(rag_module.settings, "chroma_dir", tmp_path)
    monkeypatch.setattr(rag_module.settings, "rerank_enabled", False)
    monkeypatch.setattr(rag_module, "_ensure_llm", lambda: None)
    monkeypatch.setattr(Settings, "_embed_model", HashEmbedding(embed_dim=8))
    monkeypatch.setattr(Settings, "_llm", MockLLM())
    return RAGService()


# --- Building blocks ---------------------------------------------------------


def test_rrf_rewards_agreement_between_lists():
    fused = reciprocal_rank_fusion([_ranked("a", "b", "c"), _ranked("b", "d")])

    assert [n.node.node_id for n in fused] == ["b", "a", "d", "c"]
    assert fused[0].score == pytest.approx(1 / 62 + 1 / 61)


def test_bm25_matches_exact_terms_and_word_forms():
    index = BM25Index(
        [
            _node("enzyme", "The enzyme EC 3.2.1.17 breaks down cell walls."),
            _node("cells", "Dividing cells copy their chromosomes."),
        ]
    )

    assert [n.node.node_id for n in index.search("What is 3.2.1.17?", 5)] == ["enzyme"]
    assert [n.node.node_id for n in index.search("chromosome copying", 5)] == ["cells"]


@pytest.mark.parametrize("query", ["", "the of and", "zebra"])
def test_bm25_returns_nothing_without_a_word_in_common(query):
    assert BM25Index([_node("a", "Photosynthesis makes sugar.")]).search(query, 5) == []


@pytest.mark.parametrize("nodes", [[], [_node("a", "the of and")]])
def test_bm25_handles_a_corpus_without_usable_words(nodes):
    assert BM25Index(nodes).search("anything", 5) == []


def test_reranker_sees_the_candidate_pool_and_sets_the_final_order(service):
    for i in range(6):
        service.add_document(f"Lecture {i} mentions osmosis.", f"{i}.txt")
    service.add_document("Lecture 6 mentions osmosis and turgor.", "6.txt")
    reranker = KeywordReranker("turgor")
    retriever = HybridRetriever(
        dense=service._ensure_index().as_retriever(similarity_top_k=7),
        get_bm25=service._get_bm25,
        reranker=reranker,
        candidates=7,
        top_k=2,
    )

    results = retriever.retrieve("osmosis")

    assert len(reranker.seen) == 7
    assert len(results) == 2
    assert results[0].metadata["source"] == "6.txt"


# --- RAGService --------------------------------------------------------------


def _sources(service, query):
    return [n.metadata["source"] for n in service._get_bm25().search(query, 10)]


def test_keyword_index_follows_adds_deletes_and_resets(service):
    service.add_document("Mitochondria produce ATP.", "bio.txt")
    assert _sources(service, "mitochondria") == ["bio.txt"]

    service.add_document("Mitochondria have their own DNA.", "genetics.txt")
    assert sorted(_sources(service, "mitochondria")) == ["bio.txt", "genetics.txt"]

    service.delete_document("bio.txt")
    assert _sources(service, "mitochondria") == ["genetics.txt"]

    service.reset_all()
    assert _sources(service, "mitochondria") == []


def test_hybrid_can_be_switched_off(service, monkeypatch):
    service.add_document("Mitochondria produce ATP.", "bio.txt")
    monkeypatch.setattr(rag_module.settings, "hybrid_enabled", False)

    assert service.build_retriever()._get_bm25 is None
    assert len(service.build_retriever().retrieve("mitochondria")) == 1


def test_stream_query_returns_tokens_and_the_chunks_used(service):
    service.add_document("Mitochondria produce ATP.", "bio.txt")

    async def run():
        tokens, sources = await service.stream_query("What makes ATP?", "s1")
        return "".join([t async for t in tokens]), sources

    answer, sources = asyncio.run(run())

    assert "Mitochondria produce ATP." in answer  # MockLLM echoes its prompt
    assert [s.file_name for s in sources] == ["bio.txt"]


def test_a_reopened_chat_remembers_its_recent_messages(service):
    service.add_document("Mitochondria produce ATP.", "bio.txt")
    transcript = [{"role": "user", "content": f"question {i}"} for i in range(12)]

    engine = service._get_chat_engine("saved", transcript)

    assert [m.content for m in engine.chat_history] == [f"question {i}" for i in range(2, 12)]


def test_query_returns_the_chunks_used(service):
    service.add_document("Mitochondria produce ATP.", "bio.txt")

    _, sources = asyncio.run(service.query("What makes ATP?"))

    assert [s.file_name for s in sources] == ["bio.txt"]
