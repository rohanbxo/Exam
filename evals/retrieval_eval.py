"""Measure retrieval quality: the old dense search against each upgrade step.

    python -m evals.retrieval_eval squad
    python -m evals.retrieval_eval scifact
    python -m evals.retrieval_eval squad --latency

Runs the app's own RAGService on public question sets. No LLM or API key is
used; the first run downloads the data and the models. Results are written to
evals/results/<dataset>.json.

What counts as a correct result:
  squad    a chunk containing the annotated answer, at its annotated position
  scifact  a chunk of a paper that the claim's annotators cited
"""

from __future__ import annotations

import argparse
import io
import json
import os
import random
import statistics
import tarfile
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

os.environ.setdefault("GROQ_API_KEY", "unused")  # required by app.config

import httpx  # noqa: E402
from llama_index.core import Document, Settings  # noqa: E402
from llama_index.core.node_parser import SentenceSplitter  # noqa: E402
from llama_index.core.schema import NodeWithScore  # noqa: E402

from app.config import settings  # noqa: E402

SQUAD_URL = "https://raw.githubusercontent.com/rajpurkar/SQuAD-explorer/master/dataset/dev-v1.1.json"
SCIFACT_URL = "https://scifact.s3-us-west-2.amazonaws.com/release/latest/data.tar.gz"
CACHE = Path(".cache/evals")
RESULTS = Path(__file__).parent / "results"
SEED = 0
DEPTH = 10  # how far down the ranking MRR looks


@dataclass
class Question:
    text: str
    is_relevant: Callable[[NodeWithScore], bool]


@dataclass
class Config:
    name: str
    chunk_size: int
    chunk_overlap: int
    hybrid: bool
    rerank: bool


# 1024/200 is LlamaIndex's default, which the app used before this change.
CONFIGS = [
    Config("Before: dense, 1024-token chunks", 1024, 200, False, False),
    Config("Dense, 384-token chunks", 384, 48, False, False),
    Config("+ BM25 hybrid", 384, 48, True, False),
    Config("+ reranking (now)", 384, 48, True, True),
    Config("Reranking without BM25", 384, 48, False, True),
    Config("Hybrid + reranking, 1024-token chunks", 1024, 200, True, True),
]


def _download(url: str) -> bytes:
    path = CACHE / url.rsplit("/", 1)[-1]
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        response = httpx.get(url, follow_redirects=True, timeout=120)
        response.raise_for_status()
        path.write_bytes(response.content)
    return path.read_bytes()


def load_squad(limit: int) -> tuple[dict[str, str], list[Question]]:
    """Each Wikipedia article becomes one long document, as if uploaded."""
    documents: dict[str, str] = {}
    questions: list[Question] = []
    for article in json.loads(_download(SQUAD_URL))["data"]:
        source, body = article["title"], ""
        for paragraph in article["paragraphs"]:
            offset = len(body)
            body += paragraph["context"] + "\n"
            for qa in paragraph["qas"]:
                spans = {
                    (offset + a["answer_start"], offset + a["answer_start"] + len(a["text"]))
                    for a in qa["answers"]
                }

                def is_relevant(node, source=source, spans=spans) -> bool:
                    start, end = node.node.start_char_idx, node.node.end_char_idx
                    return node.metadata["source"] == source and any(
                        start <= s and e <= end for s, e in spans
                    )

                questions.append(Question(qa["question"].strip(), is_relevant))
        documents[source] = body
    return documents, random.Random(SEED).sample(questions, min(limit, len(questions)))


def load_scifact(limit: int) -> tuple[dict[str, str], list[Question]]:
    """Scientific claims (public dev split) against 5,183 paper abstracts."""
    with tarfile.open(fileobj=io.BytesIO(_download(SCIFACT_URL))) as tar:
        def rows(name: str) -> list[dict]:
            return [json.loads(line) for line in tar.extractfile(f"data/{name}.jsonl")]

        corpus, claims = rows("corpus"), rows("claims_dev")
    documents = {str(d["doc_id"]): f"{d['title']}\n{' '.join(d['abstract'])}" for d in corpus}
    questions = []
    for claim in claims:
        cited = {str(i) for i in claim["cited_doc_ids"]}
        questions.append(Question(claim["claim"], lambda n, c=cited: n.metadata["source"] in c))
    return documents, random.Random(SEED).sample(questions, min(limit, len(questions)))


LOADERS = {"squad": load_squad, "scifact": load_scifact}


def build_service(documents: dict[str, str], config: Config, store: Path):
    from app.services import rag_service as module

    settings.chroma_dir = store
    settings.rerank_enabled = True  # load the reranker once, up front
    service = module.RAGService()
    service._ensure_index()
    splitter = SentenceSplitter(chunk_size=config.chunk_size, chunk_overlap=config.chunk_overlap)
    nodes = splitter.get_nodes_from_documents(
        [Document(text=text, metadata={"source": name}) for name, text in documents.items()]
    )
    Settings.embed_model.embed_batch_size = 32
    service._ensure_index().insert_nodes(nodes)
    return service, len(nodes)


def evaluate(service, questions: list[Question], config: Config) -> list[int]:
    """Rank of the first correct chunk per question; 0 if not in the top DEPTH."""
    settings.hybrid_enabled, settings.rerank_enabled = config.hybrid, config.rerank
    retriever = service.build_retriever(top_k=DEPTH)
    ranks = []
    for question in questions:
        results = retriever.retrieve(question.text)
        ranks.append(
            next((i for i, n in enumerate(results, 1) if question.is_relevant(n)), 0)
        )
    return ranks


def measure_latency(service, questions: list[Question], config: Config, n: int = 30) -> float:
    """Median milliseconds per question, at the top-k the app uses."""
    settings.hybrid_enabled, settings.rerank_enabled = config.hybrid, config.rerank
    retriever = service.build_retriever()
    retriever.retrieve(questions[0].text)  # builds the keyword index
    times = []
    for question in questions[:n]:
        start = time.perf_counter()
        retriever.retrieve(question.text)
        times.append((time.perf_counter() - start) * 1000)
    return statistics.median(times)


def hit(ranks: list[int], k: int) -> float:
    return sum(0 < r <= k for r in ranks) / len(ranks)


def mrr(ranks: list[int]) -> float:
    return sum(1 / r for r in ranks if r) / len(ranks)


def paired_interval(before: list[int], after: list[int], k: int, rounds: int = 5000):
    """95% bootstrap interval for the change in hit@k on the same questions."""
    diffs = [(0 < a <= k) - (0 < b <= k) for b, a in zip(before, after)]
    rng = random.Random(SEED)
    means = sorted(statistics.fmean(rng.choices(diffs, k=len(diffs))) for _ in range(rounds))
    return means[int(rounds * 0.025)], means[int(rounds * 0.975)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("dataset", choices=LOADERS)
    parser.add_argument("--limit", type=int, default=500, help="most questions to use")
    parser.add_argument(
        "--latency", action="store_true", help="time each setup instead; run on an idle machine"
    )
    args = parser.parse_args()

    documents, questions = LOADERS[args.dataset](args.limit)
    print(f"{args.dataset}: {len(documents)} documents, {len(questions)} questions")

    rows, baseline = [], None
    services: dict[int, tuple] = {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for config in CONFIGS:
            if config.chunk_size not in services:
                store = Path(tmp) / str(config.chunk_size)
                services[config.chunk_size] = build_service(documents, config, store)
            service, chunks = services[config.chunk_size]
            if args.latency:
                print(f"{measure_latency(service, questions, config):7.1f} ms  {config.name}", flush=True)
                continue
            ranks = evaluate(service, questions, config)
            baseline = baseline or ranks
            row = {
                "config": config.name,
                "chunks": chunks,
                "hit@1": round(hit(ranks, 1), 4),
                "hit@4": round(hit(ranks, 4), 4),
                "mrr@10": round(mrr(ranks), 4),
                "hit@4_change_95ci": [round(x, 4) for x in paired_interval(baseline, ranks, 4)],
            }
            rows.append(row)
            print(json.dumps(row), flush=True)

    if args.latency:
        return

    RESULTS.mkdir(exist_ok=True)
    report = {
        "dataset": args.dataset,
        "documents": len(documents),
        "questions": len(questions),
        "embed_model": settings.embed_model,
        "rerank_model": settings.rerank_model,
        "candidates": settings.retrieval_candidates,
        "results": rows,
    }
    (RESULTS / f"{args.dataset}.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
