# How well Inkling works, measured

The [README](../README.md) has the short version.

## Finding the right passages

Measured by running the app's own retrieval code on two public question sets. Hit@4 is the
share of questions with a correct chunk among the 4 the LLM sees.

| Setup | SQuAD Hit@1 | SQuAD Hit@4 | SQuAD MRR@10 | SciFact Hit@1 | SciFact Hit@4 | SciFact MRR@10 |
|---|---|---|---|---|---|---|
| Before: dense, 1024-token chunks | 40.4% | 70.8% | 0.550 | 60.3% | 76.0% | 0.680 |
| Dense, 384-token chunks | 50.8% | 79.6% | 0.636 | 59.7% | 75.7% | 0.673 |
| + BM25 hybrid | 65.4% | 91.4% | 0.773 | 59.7% | 78.3% | 0.686 |
| **+ reranking (now)** | **74.4%** | **93.4%** | **0.832** | **58.0%** | **76.3%** | **0.664** |
| Reranking without BM25 | 71.0% | 88.4% | 0.791 | 60.0% | 76.3% | 0.675 |
| Hybrid + reranking, 1024-token chunks | 62.2% | 84.0% | 0.726 | 58.0% | 76.0% | 0.664 |

- **SQuAD:** 500 random questions (fixed seed) from the v1.1 dev set, over 48 long Wikipedia
  articles. Hit@4 rose by 22.6 points (95% interval 18 to 27).
- **SciFact:** 300 scientific claims over 5,183 paper abstracts. There was no measurable
  gain: the Hit@4 change was +0.3 points (95% interval -4 to +5).

**What this does and doesn't show**

- The gain appears on long documents, which is what the app is built for. Most SciFact
  abstracts fit in one chunk, so chunk size barely matters there, and the general-purpose
  reranker did not help with scientific claims.
- SQuAD questions were written by people looking at the passage, so they share more words
  with it than real questions would. That favours BM25.
- These figures cover retrieval only. Answer quality from the LLM was not measured.

To reproduce (no API key needed; the full run is slow on a CPU):

```bash
python -m evals.retrieval_eval squad
python -m evals.retrieval_eval scifact
python -m evals.retrieval_eval squad --latency
```

### The web version

The [web version](web-version.md) searches by meaning and by keyword but doesn't rerank, which is
the "+ BM25 hybrid" row above. It finds a correct chunk for 91.4% of the SQuAD questions,
against 93.4% for the full version. The best chunk is first less often: 65.4% against 74.4%.

The reranker that Cloudflare offers, `bge-reranker-base`, was tried and left out because it made
results worse. On 313 of the SQuAD questions, reordering the same 20 chunks:

| Reranker | Hit@1 | Hit@4 | MRR@10 |
|---|---|---|---|
| None (web version) | 66.5% | 92.0% | 0.783 |
| MiniLM (full version) | 72.5% | 93.0% | 0.820 |
| `bge-reranker-base` | 56.2% | 84.0% | 0.697 |

These were measured with the same open models running locally, not on Cloudflare.

### Speed

Reranking is the slow step. On a 4-core CPU, finding the passages took a median of about
0.86s per question with it and 0.02s without. Lower `RETRIEVAL_CANDIDATES` or set
`RERANK_ENABLED=false` to trade some accuracy for speed.

## Reading scans

| Pages | Words read correctly |
|---|---|
| Typed pages, made to look like slightly crooked scans (8 pages) | 98% |
| Photos of handwriting (40 random pages from the [GNHK](https://github.com/GoodNotes/GNHK-dataset) test set) | 65% |

Handwriting varies a lot: neat notes read far better than that average, and a quarter of the
photos fell below 55%. Passages from a scan are marked, so you know to check the original.
Reading a page took 2 to 3 seconds on a 4-core CPU. It can't read Hindi.
