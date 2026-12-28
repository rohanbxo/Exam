---
title: Studyrag
emoji: 🏃   
colorFrom: blue
colorTo: green
sdk: docker
pinned: false
---

# Studyson — RAG Document QA & Summarization

A full-stack Retrieval-Augmented Generation (RAG) app for document Q&A, conversational chat, and summarization. Built with FastAPI, LlamaIndex, Groq, and a persistent Chroma vector store, with a React + Vite frontend.

## Features

- **Multi-format ingestion** — PDF, DOCX, TXT, and Markdown files
- **Multi-file upload** — Drop several files at once; each tracks its own progress
- **Web scraping** — Index any HTML page (with timeout, size cap, and content-type guard)
- **Conversational chat** — Multi-turn Q&A with per-session memory
- **Past chats** — Start a new chat, reopen an old one, or clear or delete it; transcripts are stored in SQLite and survive restarts
- **Document management** — List indexed documents and delete them individually
- **Persistent vector store** — Chroma on disk; index survives restarts
- **Smart summarization** — Length-controlled summaries across all indexed documents
- **Hybrid retrieval with reranking** — Dense and BM25 search, fused and then reranked by a cross-encoder ([measured below](#retrieval-quality))
- **Source citations** — The exact chunks each answer was given, with relevance scores
- **Real-time streaming** — Token-by-token Server-Sent Events, cancellable mid-answer
- **Dark mode** — Follows system preference, with a manual toggle
- **Markdown rendering** — Chat answers render with code blocks, lists, and headings

## Tech Stack

| Layer | Library |
|-------|---------|
| Web framework | FastAPI `>=0.118` |
| RAG orchestration | LlamaIndex `>=0.14` |
| LLM | Groq `openai/gpt-oss-120b` |
| Embeddings | HuggingFace `BAAI/bge-small-en-v1.5` |
| Keyword search | BM25 via `bm25s`, with stemming |
| Reranker | `cross-encoder/ms-marco-MiniLM-L-6-v2` |
| Vector store | Chroma `>=0.6` (persistent) |
| Chat history | SQLite (stdlib `sqlite3`) |
| Document parsing | PyMuPDF · pypdf · python-docx |
| HTTP client | httpx (async, with timeouts) |
| Frontend | React 19 + Vite + TypeScript |

## How Retrieval Works

1. **Dense search** (bge-small in Chroma) and **BM25** each return their 20 best chunks.
   Dense search handles paraphrase; BM25 handles exact names, codes and terms.
2. **Reciprocal rank fusion** merges the two lists by rank.
3. A **cross-encoder** scores the top 20 against the question, and the best 4 go to the LLM.

The BM25 index lives in memory and is rebuilt from Chroma on the first question after
documents change. Summaries use dense search only, since "summarize everything" has no
keywords to match.

## Retrieval Quality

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

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET`  | `/` | Web UI (React SPA) |
| `POST` | `/upload` | Upload PDF, DOCX, TXT, or MD |
| `POST` | `/scrape_and_index` | Scrape and index a URL |
| `DELETE` | `/documents/{name}` | Remove one indexed document |
| `POST` | `/stream_query` | SSE streaming Q&A (per-session chat memory) |
| `POST` | `/query` | One-shot Q&A with source citations |
| `POST` | `/summarize` | Summarize all indexed content |
| `POST` | `/reset` | Drop the document index (chat history is kept) |
| `GET`  | `/status` | System status, indexed docs, active model |
| `GET`  | `/sessions` | List chat sessions, most recent first |
| `GET`  | `/sessions/{id}/messages` | Full transcript for one session |
| `PATCH` | `/sessions/{id}` | Rename a session |
| `DELETE` | `/sessions/{id}` | Delete a session and its messages |

## Configuration

Set via HF Space secrets or a `.env` file locally:

| Variable | Default | Purpose |
|----------|---------|---------|
| `GROQ_API_KEY` | *(required)* | Groq API key |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq chat model |
| `EMBED_MODEL` | `BAAI/bge-small-en-v1.5` | Embedding model |
| `MAX_FILE_SIZE` | `20971520` (20 MB) | Upload size limit |
| `MAX_SCRAPE_BYTES` | `5242880` (5 MB) | Scrape body cap |
| `SIMILARITY_TOP_K` | `4` | Chunks given to the LLM |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `384` / `48` | Chunk length and overlap, in tokens |
| `HYBRID_ENABLED` | `true` | Add BM25 keyword search to dense search |
| `RERANK_ENABLED` | `true` | Rerank candidates with the cross-encoder |
| `RERANK_MODEL` | `cross-encoder/ms-marco-MiniLM-L-6-v2` | Reranking model |
| `RETRIEVAL_CANDIDATES` | `20` | Chunks taken from each search, and the number reranked |
| `HISTORY_DB_NAME` | `history.db` | SQLite file inside `chroma_store/` |

## Local Development

The frontend and backend run as two processes in development. Vite proxies API
calls to FastAPI, so the app uses same-origin relative paths in both dev and prod.

```bash
git clone <repo-url>
cd Exam
python -m venv .venv && source .venv/Scripts/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env  # add your GROQ_API_KEY

# terminal 1 — backend
uvicorn app.main:app --reload --port 7860

# terminal 2 — frontend (http://localhost:5173)
cd frontend && npm install && npm run dev
```

To serve the built frontend directly from FastAPI (no Vite process), build it
into `static/` first:

```bash
cd frontend && npm run build && cp -r dist/* ../static/
```

> `static/` is a build artifact and is gitignored — it is always regenerated
> from `frontend/`, never edited by hand.

### Tests

```bash
pytest tests/ -v
```

Covers retrieval, document deletion and chat history. The tests use fakes in place of
the LLM and models, so they need no network access. `GROQ_API_KEY` must be set, but any
value works.

## Docker

```bash
docker compose up --build
```

The Dockerfile is a multi-stage build: a Node stage compiles the React app, and
the Python stage copies the output into `static/`. Volumes persist `uploads/`,
`chroma_store/` (which also holds `history.db`), and the HuggingFace model cache.

## Deploying on Hugging Face Spaces

1. Push this repo to GitHub
2. Go to [huggingface.co](https://huggingface.co) → your profile → **New Space**
3. Select **Docker** SDK, link your GitHub repo
4. Add `GROQ_API_KEY` under **Settings → Variables and secrets**
5. The Space auto-builds and serves on port 7860

> **Note:** The Chroma store, chat history, and uploads persist within the Space
> filesystem but are wiped on a factory reset.

## Performance Notes

- `/stream_query` searches once and cites the chunks the answer was given, with no
  second search or LLM call for sources.
- The embedding and reranking models are warmed at application startup, so the first
  user request doesn't pay the model-load cost.
- Reranking is the slow step. On a 4-core CPU, retrieval took a median of about 0.86s per
  question with it and 0.02s without. Lower `RETRIEVAL_CANDIDATES` or set
  `RERANK_ENABLED=false` to trade some accuracy for speed.
- Documents indexed before the change to 384-token chunks keep their old chunks until
  they are uploaded again.

## Acknowledgments

- [LlamaIndex](https://www.llamaindex.ai/)
- [Groq](https://groq.com/)
- [Chroma](https://www.trychroma.com/)
- [FastAPI](https://fastapi.tiangolo.com/)
- [Vite](https://vite.dev/)
