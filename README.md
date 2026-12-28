# Inkling

Ask questions about your own notes, and see the exact passages each answer came from.

You add PDFs, Word and PowerPoint files, photos of your notes, text or web pages. Inkling
searches them, answers with a language model on [Groq](https://groq.com/), and shows the
passages it used beside the answer, so you can check it.

![A question with its answer, and the passages it used in the margin](docs/images/ask.png)

| Your documents | Past chats | Dark mode |
|---|---|---|
| ![Uploaded notes shown as book covers](docs/images/documents.png) | ![A list of earlier chats with their times](docs/images/past-chats.png) | ![The same answer in dark mode](docs/images/ask-dark.png) |

<sub>The notes and answers in these pictures are examples.</sub>

## What it does

- **Answers with its sources.** Each answer lists the passages the model was given, with its
  page or slide number, a relevance score and your question's words highlighted.
- **Opens at the source.** Click a passage and the document opens at that page with the passage
  highlighted. PDFs and photos show the original. Other files show their text.
- **Highlight to explain.** Select something confusing in a document, and Inkling explains it
  in the margin, using the notes around it. On a scanned page, show it as text first.
- **Scanned and photographed notes.** Pages without text are read with
  [RapidOCR](https://github.com/RapidAI/RapidOCR), on your own computer. See
  [how well it reads them](#how-well-it-reads-scans).
- **Follow-up questions.** A chat remembers what you asked before, and answers appear as they
  are written. You can stop one halfway.
- **Past chats.** Start a new chat, reopen an old one, or clear or delete it. Chats are saved
  and survive a restart.
- **Your documents.** Add several files at once, add a web page by its address, and remove
  documents one at a time or all together.
- **Quizzes and flashcards.** Inkling writes questions from your notes, marks your answers,
  and shows what you got wrong with the page it came from. You can retry only those.
- **Flashcards that come back.** Every flashcard is saved. One you know waits longer each time:
  1, 3, 7, 14, 30, then 60 days. One you miss is back the same day.
- **Choose what to use.** Tick the documents a question, quiz or summary should cover, such as only
  your database notes. You can change it in the middle of a chat.
- **Summaries.** Get a summary of 100 to 2,000 words across what you added.

## Run it on your computer

You need Python 3.12, Node.js 22 and a free [Groq API key](https://console.groq.com/keys).
These commands are for Windows PowerShell.

Get the code and install it:

```powershell
git clone https://github.com/rohanbxo/exam.git
cd exam
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Open `.env` and put your key after `GROQ_API_KEY=`. Then build the page, which the server
needs before it can start:

```powershell
cd frontend
npm ci
npm run build
cd ..
New-Item static -ItemType Directory -Force
Copy-Item frontend\dist\* static -Recurse -Force
```

Start it, then open <http://localhost:7860>:

```powershell
python -m uvicorn app.main:app --port 7860
```

The first start downloads the search models, so it takes longer.

<details>
<summary>macOS and Linux commands</summary>

```bash
git clone https://github.com/rohanbxo/exam.git
cd exam
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env   # then add your key

cd frontend
npm ci
npm run build
cd ..
mkdir -p static
cp -r frontend/dist/* static/

python -m uvicorn app.main:app --port 7860
```

</details>

### With Docker

Create `.env` as above, then:

```
docker compose up --build
```

This builds the page for you and serves the app on <http://localhost:7860>. Your uploads,
search index and chats are kept in `uploads/` and `chroma_store/`.

### Working on the code

Run the server with `--reload`, and in a second terminal run `npm run dev` inside
`frontend/`. That page is on <http://localhost:5173>, updates as you edit, and passes API
calls to the server. `static/` is a build output: change `frontend/` instead.

Run the tests with `python -m pytest tests`. They use stand-ins for the language and search
models, so they need no network. `GROQ_API_KEY` must be set, but any value works.

## Built with

| Part | Uses |
|---|---|
| Server | FastAPI, LlamaIndex |
| Answers | Groq, `openai/gpt-oss-120b` |
| Search | `BAAI/bge-small-en-v1.5` embeddings in Chroma, plus BM25 keyword search |
| Reranking | `cross-encoder/ms-marco-MiniLM-L-6-v2` |
| Chats | SQLite |
| Reading files | PyMuPDF, python-docx, python-pptx, RapidOCR |
| Page | React 19, TypeScript, Vite, [PDF.js](https://mozilla.github.io/pdf.js/) |

## How it finds the passages

1. **Dense search** (bge-small in Chroma) and **BM25** each return their 20 best chunks.
   Dense search handles paraphrase; BM25 handles exact names, codes and terms.
2. **Reciprocal rank fusion** merges the two lists by rank.
3. A **cross-encoder** scores the top 20 against the question, and the best 4 go to the LLM.

The BM25 index lives in memory and is rebuilt from Chroma on the first question after
documents change. Summaries use dense search only, because "summarize everything" has no
keywords to match, and they read the 10 best chunks rather than every page.

## How well it finds them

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

### Speed

Reranking is the slow step. On a 4-core CPU, finding the passages took a median of about
0.86s per question with it and 0.02s without. Lower `RETRIEVAL_CANDIDATES` or set
`RERANK_ENABLED=false` to trade some accuracy for speed.

## How well it reads scans

| Pages | Words read correctly |
|---|---|
| Typed pages, made to look like slightly crooked scans (8 pages) | 98% |
| Photos of handwriting (40 random pages from the [GNHK](https://github.com/GoodNotes/GNHK-dataset) test set) | 65% |

Handwriting varies a lot: neat notes read far better than that average, and a quarter of the
photos fell below 55%. Passages from a scan are marked, so you know to check the original.
Reading a page took 2 to 3 seconds on a 4-core CPU. It can't read Hindi.

## Good to know

- **No accounts.** Anyone who can open the app sees every document and chat in it, so run it
  for yourself or behind your own login.
- **Groq's free tier** allows 8,000 tokens a minute. The app tells you when you reach it and
  how long to wait. Making a quiz uses most of one minute's allowance.
- **Check the quiz.** A language model writes the questions, so an answer can be wrong. Each
  one shows the passage it came from.
- **Other Groq models.** Quizzes need one that supports
  [strict structured outputs](https://console.groq.com/docs/structured-outputs).
- **Older uploads.** Documents added before page numbers were introduced don't show any until
  you upload them again, so their passages open at the first page. A file with the same name replaces the earlier one.

## Settings

Set these in `.env`. Only the key is required.

| Variable | Default | Purpose |
|----------|---------|---------|
| `GROQ_API_KEY` | *(required)* | Groq API key |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq chat model |
| `EMBED_MODEL` | `BAAI/bge-small-en-v1.5` | Embedding model |
| `MAX_FILE_SIZE` | `20971520` (20 MB) | Upload size limit |
| `MAX_SCRAPE_BYTES` | `5242880` (5 MB) | Scrape body cap |
| `MAX_SCANNED_PAGES` | `100` | Most scanned pages read from one file |
| `SIMILARITY_TOP_K` | `4` | Chunks given to the LLM |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `384` / `48` | Chunk length and overlap, in tokens |
| `HYBRID_ENABLED` | `true` | Add BM25 keyword search to dense search |
| `RERANK_ENABLED` | `true` | Rerank candidates with the cross-encoder |
| `RERANK_MODEL` | `cross-encoder/ms-marco-MiniLM-L-6-v2` | Reranking model |
| `RETRIEVAL_CANDIDATES` | `20` | Chunks taken from each search, and the number reranked |
| `HISTORY_DB_NAME` | `history.db` | SQLite file for chats and flashcards, inside `chroma_store/` |

## API

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET`  | `/` | Web UI (React SPA) |
| `POST` | `/upload` | Upload a PDF, DOCX, PPTX, TXT, MD, PNG, JPG or WebP file |
| `POST` | `/scrape_and_index` | Scrape and index a URL |
| `DELETE` | `/documents/{name}` | Remove one indexed document |
| `GET` | `/documents/text?name=` | A document's text, page by page |
| `GET` | `/documents/file?name=` | The original PDF or image |
| `POST` | `/documents/explain` | SSE streaming explanation of a selection |
| `POST` | `/stream_query` | SSE streaming Q&A (per-session chat memory) |
| `POST` | `/query` | One-shot Q&A with source citations |
| `POST` | `/summarize` | Summarize all indexed content |
| `POST` | `/quiz` | Write multiple-choice questions from the documents |
| `POST` | `/flashcards` | Write flashcards from the documents |
| `POST` | `/flashcards/due` | Saved flashcards to go over today |
| `POST` | `/flashcards/{id}/review` | Record whether a card was known, and get its next date |
| `DELETE` | `/flashcards/{id}` | Delete a saved flashcard |
| `POST` | `/reset` | Drop the document index (chat history is kept) |
| `GET`  | `/status` | System status, indexed docs, active model |
| `GET`  | `/sessions` | List chat sessions, most recent first |
| `GET`  | `/sessions/{id}/messages` | Full transcript for one session |
| `PATCH` | `/sessions/{id}` | Rename a session |
| `DELETE` | `/sessions/{id}` | Delete a session and its messages |

## Put it online

The Dockerfile serves everything on port 7860, so it runs on any host that takes a container.
For a [Hugging Face Space](https://huggingface.co/docs/hub/spaces-sdks-docker), create a
Docker Space, add `GROQ_API_KEY` under **Settings → Variables and secrets**, and push this
code to it with these lines at the very top of the Space's `README.md`:

```yaml
---
title: Inkling
sdk: docker
app_port: 7860
---
```

A Space's own disk is cleared when it restarts, so documents and chats there don't last
unless you add storage. There are no accounts, so keep the Space private.

## Licence

[MIT](LICENSE)
