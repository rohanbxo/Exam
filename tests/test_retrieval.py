"""Retrieval tests. They use a fake embedder and reranker, so no downloads."""

import asyncio
import hashlib

import pytest
from fastapi.testclient import TestClient
from llama_index.core import MockEmbedding, Settings
from llama_index.core.llms import MockLLM
from llama_index.core.schema import NodeWithScore, TextNode

from app.main import app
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
        tokens, sources = await service.stream_query("What makes ATP?")
        return "".join([t async for t in tokens]), sources

    answer, sources = asyncio.run(run())

    assert "Mitochondria produce ATP." in answer  # MockLLM echoes its prompt
    assert [s.file_name for s in sources] == ["bio.txt"]


def test_the_model_is_given_the_chats_recent_messages(service):
    service.add_document("Mitochondria produce ATP.", "bio.txt")
    transcript = [{"role": "user", "content": f"question {i}."} for i in range(12)]

    async def run():
        tokens, _ = await service.stream_query("What makes ATP?", transcript)
        return "".join([t async for t in tokens])

    answer = asyncio.run(run())  # MockLLM echoes its prompt

    assert [i for i in range(12) if f"question {i}." in answer] == list(range(2, 12))


def test_query_returns_the_chunks_used(service):
    service.add_document("Mitochondria produce ATP.", "bio.txt")

    _, sources = asyncio.run(service.query("What makes ATP?"))

    assert [s.file_name for s in sources] == ["bio.txt"]


# --- Choosing documents ------------------------------------------------------


@pytest.fixture
def two_courses(service):
    service.add_document("Mitochondria produce ATP.", "bio.txt")
    service.add_document("Mitochondria appear in this exam question.", "exam.txt")
    return service


@pytest.mark.parametrize("hybrid", [True, False])
def test_only_the_chosen_documents_are_searched(two_courses, monkeypatch, hybrid):
    monkeypatch.setattr(rag_module.settings, "hybrid_enabled", hybrid)

    def search(documents):
        found = two_courses.build_retriever(documents=documents).retrieve("mitochondria")
        return sorted(n.metadata["source"] for n in found)

    assert search(["bio.txt"]) == ["bio.txt"]
    assert search(["bio.txt", "exam.txt"]) == ["bio.txt", "exam.txt"]
    assert search(None) == ["bio.txt", "exam.txt"]


def test_the_choice_can_change_in_the_middle_of_a_chat(two_courses):
    history = [
        {"role": "user", "content": "What is in my exam notes?"},
        {"role": "assistant", "content": "A question on mitochondria."},
    ]

    async def ask(documents):
        tokens, sources = await two_courses.stream_query("Mitochondria?", history, documents)
        return "".join([t async for t in tokens]), [s.file_name for s in sources]

    for name in ("exam.txt", "bio.txt"):
        answer, sources = asyncio.run(ask([name]))
        assert sources == [name]
        assert "A question on mitochondria." in answer  # MockLLM echoes its prompt


def test_summary_covers_only_the_chosen_documents(two_courses):
    summary = asyncio.run(two_courses.summarize(100, ["bio.txt"]))

    assert "produce ATP" in summary
    assert "exam question" not in summary


def test_asking_only_removed_documents_is_refused(two_courses, monkeypatch):
    monkeypatch.setattr("app.main.spaces.home.rag", two_courses)

    response = TestClient(app).post(
        "/stream_query", json={"question": "Mitochondria?", "documents": ["gone.txt"]}
    )

    assert response.status_code == 400
    assert "removed" in response.json()["detail"]
