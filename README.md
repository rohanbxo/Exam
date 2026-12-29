# Inkling

Study from your own notes. Ask a question and get an answer with the exact page it came from,
then test yourself with quizzes and flashcards made from the same notes.

Add PDFs, Word and PowerPoint files, photos of handwritten notes, text files or web pages.
Answers come from a language model on [Groq](https://groq.com/), which has a free tier, or from
[your own model](#use-your-own-model).

**[Try it in your browser](https://inkling-0uro.onrender.com)**, or
[install the desktop app](#install-the-desktop-app) for the full version.

![A question answered with a diagram, and the passages it used in the margin](docs/images/ask.png)

| Open the source, and have a passage explained | Take a quiz | Go over flashcards |
|---|---|---|
| ![A PDF open at the cited page, with an explanation of the selected sentence and the reader's own notes in the margin](docs/images/viewer.png) | ![A marked quiz showing the right answer and the page it came from](docs/images/quiz.png) | ![A flashcard turned over, with buttons that say when it comes back](docs/images/flashcards.png) |

<sub>The notes, answers and questions in these pictures are examples.</sub>

## What it does

- **Answers you can check.** Each answer shows the passages it used, with page or slide
  numbers. Click one to open the document there, with the passage highlighted.
- **Diagrams in answers.** When a picture explains it better, such as the steps of a handshake,
  the answer includes one.
- **Highlight to explain.** Select something confusing in a document, and Inkling explains it
  in the margin.
- **Notes beside the document.** Write your own points while you read, or copy a line in with
  its page number. They save as you type and stay with that document.
- **Read aloud.** Your computer's own voice reads an answer, or a document from the page you're
  on.
- **Dyslexia-friendly font.** Switch everything to [OpenDyslexic](https://opendyslexic.org/)
  from the top bar.
- **Quizzes.** Multiple-choice questions from your notes, marked with the page each answer came
  from. You can retry only the ones you got wrong.
- **Flashcards that come back.** A card you know returns after 1, 3, 7, 14, 30, then 60 days.
  One you miss is back the same day.
- **Summaries** of 100 to 2,000 words.
- **Scans and photos.** Pages without text are read on your own computer with
  [RapidOCR](https://github.com/RapidAI/RapidOCR).
- **Only the documents you choose.** Tick which ones a question, quiz or summary should use.
- **Past chats.** Chats are saved, so you can reopen, clear or delete them.

## Two versions

| | Desktop app | [Web version](https://inkling-0uro.onrender.com) |
|---|---|---|
| To start | Install it, with your own Groq key or model | Open the link |
| Scans and photos | Yes | No, typed text only |
| Documents and chats | Kept on your computer | Forgotten after about 15 minutes without visitors |
| Largest file | 20 MB | 10 MB |
| Limit | Groq's 100 requests a day, or none with your own model | 10 requests a day for each visitor, 70 for everyone |

The web version runs on a free server, so the first visit after a quiet spell takes about a minute
to load. Cloudflare and Groq process what you add there, so don't use it for anything private.
You can also [put your own copy online](docs/web-version.md).

## Install the desktop app

This is the full version, in a window of its own. You need Windows, Python 3.12, Node.js 22 and
a free [Groq API key](https://console.groq.com/keys) or [your own model](#use-your-own-model).

1. Get the code:

   ```powershell
   git clone https://github.com/rohanbxo/inkling.git
   ```

2. Open the new `inkling` folder and double-click `install.cmd`. This takes a few minutes.
3. Open the file called `.env` in that folder with Notepad, put your key after `GROQ_API_KEY=`
   and save it.
4. Open **Inkling** from your desktop or the Start menu.

The first start downloads the search models, so it takes longer. Keep the folder, because the
app and your documents are in it. To update, close Inkling, run `git pull` in the folder, and
double-click `install.cmd` again. Your documents, notes and flashcards stay.

If Inkling can't start, its window says why. The log is in
`%LOCALAPPDATA%\Inkling\inkling.log`.

## Use your own model

Inkling can use a model that you run yourself instead of Groq. It works with
[llama.cpp](https://github.com/ggml-org/llama.cpp)'s `llama-server` and with
[vLLM](https://docs.vllm.ai/). You don't need a Groq key for this.

1. Start your model server with room for at least 8,192 tokens: `-c 8192` for llama.cpp, or
   `--max-model-len 8192` for vLLM. With less, quizzes use fewer passages.
2. Open `.env` and add its address. llama.cpp uses port 8080, and vLLM uses 8000:

   ```
   LOCAL_MODEL_URL=http://localhost:8080/v1
   ```

3. Close Inkling and open it again. Below the question box it says which model answers.

To go back to Groq, leave `LOCAL_MODEL_URL=` empty. If the model server runs on another computer,
use that computer's address instead of `localhost`. If Inkling runs in Docker, use
`host.docker.internal`.

Very small models can write poor quizzes and flashcards, or get stuck on them.

## Run it in a browser instead

This is the same version, started from a terminal. It also works on macOS and Linux.
The commands are for Windows PowerShell.

Get the code and install it:

```powershell
git clone https://github.com/rohanbxo/inkling.git
cd inkling
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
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
git clone https://github.com/rohanbxo/inkling.git
cd inkling
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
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

Create `.env` as above. This builds the page for you and serves the app on
<http://localhost:7860>:

```
docker compose up --build
```

## Good to know

These are about the full version, on your own computer.

- **Who can open it.** Only your computer can open the desktop app. With Docker, other devices
  on your network can too, and there are no accounts, so they see every document and chat. To
  share it, set `SEPARATE_SPACES=true`: each browser then gets its own documents, chats, notes
  and flashcards. Visitors share your Groq key, so they have daily limits, which you can change
  in the settings below.
- **What leaves your computer.** Your documents stay in `uploads/` and `chroma_store/`. Your
  questions, and the passages needed to answer them, go to Groq. With your own model, they go
  only to your model server.
- **Check the answers.** A language model writes them, and the quizzes too, so they can be
  wrong. The page is always one click away.
- **Groq's free tier** allows 100 requests a day, and 8,000 tokens a minute, of which one quiz
  uses most. The app tells you when you reach a limit.
- **Handwriting is hard.** Typed scans read well, but untidy handwriting often doesn't.
  Passages from a scan are marked so you can check the original. Hindi isn't supported.
- **Summaries of long notes** cover the 10 best-matching passages, not every page.

## How it works

1. Each page is split into chunks of up to 384 tokens, so every chunk keeps its page number.
2. A question is searched two ways: by meaning, with `bge-small` embeddings in Chroma, and by
   keyword, with BM25. Each returns 20 chunks, and rank fusion merges the two lists.
3. A cross-encoder reranks the best 20, and the top 4 go to `gpt-oss-120b` on Groq.

| Measured | Result |
|---|---|
| Right passage among the 4 the model sees, on 500 [SQuAD](https://rajpurkar.github.io/SQuAD-explorer/) questions | 93.4%, up from 70.8% with plain vector search |
| The same on 300 [SciFact](https://github.com/allenai/scifact) claims | 76.3%, no real change from 76.0% |
| Words read correctly on typed scans | 98% |
| Words read correctly in photos of handwriting | 65% |

These cover search and reading scans. The quality of the written answers hasn't been
measured. [How these were measured, and what they don't show](docs/measurements.md).

**Built with** FastAPI, LlamaIndex, Chroma, SQLite, PyMuPDF, RapidOCR, React, TypeScript, Vite
and [PDF.js](https://mozilla.github.io/pdf.js/).

## Settings

Set these in `.env`. Only the key is required, unless you use your own model.
[`.env.example`](.env.example) lists the rest.

| Setting | Default | What it changes |
|---|---|---|
| `GROQ_API_KEY` | *(required)* | Your Groq key. Not needed with your own model |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | The model that writes answers. Quizzes need one with [strict structured outputs](https://console.groq.com/docs/structured-outputs) |
| `LOCAL_MODEL_URL` | *(empty)* | The address of [your own model](#use-your-own-model), used instead of Groq. The web version ignores it |
| `LOCAL_MODEL` | *(empty)* | Which model to use, if your server has several. Empty takes the first |
| `LOCAL_MODEL_KEY` | *(empty)* | Your model server's key, if it has one |
| `SEPARATE_SPACES` | `false` | `true` gives each browser its own space. Documents you already added come back when you turn it off |
| `VISITOR_DAILY_REQUESTS` | `10` | Requests to Groq for each visitor in 24 hours, when spaces are separate. A follow-up question takes two |
| `ALL_VISITORS_DAILY_REQUESTS` | `70` | The same for all visitors together. The rest of Groq's 100 are left for you |
| `VISITOR_MAX_DOCUMENTS` | `10` | How many documents each visitor can keep |
| `VISITOR_UNUSED_DAYS` | `30` | A space is deleted after this many days without a visit |
| `WEB_VERSION` | `false` | `true` runs the simple [web version](docs/web-version.md), which needs the two `CLOUDFLARE_` settings |
| `MAX_FILE_SIZE` | `20971520` (20 MB) | The largest file you can add |
| `MAX_SCANNED_PAGES` | `100` | The most scanned pages in one file |
| `RERANK_ENABLED` | `true` | `false` makes search faster and less accurate |

## Working on the code

Run the server with `--reload`, and in a second terminal run `npm run dev` inside `frontend/`.
That page is on <http://localhost:5173> and updates as you edit. The server lists its API at
<http://localhost:7860/docs>.

| Folder | What's in it |
|---|---|
| `app/` | The server: reading documents, search, answers, quizzes and flashcards |
| `frontend/` | The page, in React and TypeScript. It has [its own README](frontend/README.md) |
| `desktop/` | The Windows app's window and installer, which `install.cmd` starts |
| `web/` | What the web version is built from. `render.yaml` puts it online |
| `evals/` | The search measurements |
| `tests/` | The tests |

To run the tests, which need no network and accept any value as the key:

```
pip install -r requirements-dev.txt
python -m pytest tests
```

## Licence

[MIT](LICENSE)
