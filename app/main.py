import asyncio
import contextlib
import json
import logging
import mimetypes
import os
import re
import shutil
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, AsyncGenerator
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.models.schemas import (
    ChatMessage,
    DeleteDocumentResponse,
    DocumentPage,
    DocumentText,
    DueRequest,
    DueResponse,
    ExplainRequest,
    FinalResponse,
    FlashcardResponse,
    NotesRequest,
    QueryRequest,
    QuizRequest,
    QuizResponse,
    RenameSessionRequest,
    ReviewRequest,
    ReviewResponse,
    ScrapeRequest,
    SessionMessagesResponse,
    SessionSummary,
    StatusResponse,
    SummarizeRequest,
    SummaryResponse,
)
from app.services import cloudflare, groq_budget, local_model
from app.services.limits import LimitReached, network
from app.services.quiz_service import QuizError
from app.services.spaces import Space, Spaces, is_key, new_key
from app.utils.document_processor import (
    IMAGE_EXTENSIONS,
    DocumentProcessor,
    TooMuchError,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("inkling")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.chroma_dir.mkdir(parents=True, exist_ok=True)
    logger.info(
        "Inkling starting | model=%s | chroma=%s",
        settings.local_model_url or settings.groq_model,
        settings.chroma_dir,
    )

    # Warm the embedding and reranking models at startup so the first user
    # request doesn't pay the model-load cost (several seconds on a cold container).
    await asyncio.to_thread(spaces.home.rag.warm_up)
    logger.info(
        "Models warm | embed_model=%s | rerank_model=%s",
        cloudflare.EMBED_MODEL if settings.web_version else settings.embed_model,
        settings.rerank_model if settings.rerank_enabled else "off",
    )

    cleaning = asyncio.create_task(_remove_unused_spaces()) if settings.separate_spaces else None
    yield
    if cleaning:
        cleaning.cancel()


async def _remove_unused_spaces() -> None:
    while True:
        try:
            await asyncio.to_thread(spaces.remove_unused)
        except Exception:
            logger.exception("Removing unused spaces failed")
        await asyncio.sleep(CLEAN_EVERY)


# Windows lets other programs change these, and browsers refuse to run scripts of another type.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("application/wasm", ".wasm")

app = FastAPI(
    title="Inkling RAG API",
    description="Document QA and summarization using RAG (Groq + LlamaIndex + Chroma)",
    version="2.0.0",
    lifespan=lifespan,
)

spaces = Spaces()
doc_processor = DocumentProcessor()

app.mount("/assets", StaticFiles(directory="static/assets"), name="assets")

CLEAN_EVERY = 6 * 60 * 60  # seconds

# The largest request without a file in it. A page of notes is the longest.
MAX_REQUEST = 1024 * 1024
# What a browser adds around a file when it sends one.
UPLOAD_WRAPPING = 100 * 1024

# Visitors can't add anything once the disk has less than this left.
MIN_FREE_DISK = (0.2 if settings.web_version else 2) * 1024**3

# Visitors' documents being read at the same time. The rest wait, so the server stays usable.
reading = asyncio.Semaphore(1 if settings.web_version else 2)

SPACE_COOKIE = "inkling_space"
SPACE_COOKIE_AGE = 365 * 24 * 60 * 60  # seconds


def _from_this_page(request: Request) -> bool:
    """Whether a request comes from Inkling's own page, or from no website at all."""
    # Browsers set these headers themselves. The first is missing on plain http, other than
    # on localhost, and in older browsers.
    site = request.headers.get("sec-fetch-site")
    if site is not None:
        return site in ("same-origin", "none")
    origin = request.headers.get("origin")
    return origin is None or urlsplit(origin).netloc == request.headers.get("host")


def _too_large(request: Request) -> bool:
    # Checked before the request is read, because reading it already takes up the disk.
    if "transfer-encoding" in request.headers:
        return True  # Doesn't say how large it is. Browsers always do.
    most = MAX_REQUEST
    if request.url.path == "/upload":
        most = settings.max_file_size + UPLOAD_WRAPPING
    return int(request.headers.get("content-length", 0)) > most


@app.middleware("http")
async def check_request(request: Request, call_next):
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return await call_next(request)
    # A website can't read Inkling's replies, but without this it could still have the
    # visitor's browser send a command, such as removing every document.
    if not _from_this_page(request):
        return JSONResponse({"detail": "This request came from another website."}, 403)
    if _too_large(request):
        size = f"{settings.max_file_size // (1024 * 1024)} MB"
        return JSONResponse({"detail": f"This is too large. Files can be up to {size}."}, 413)
    if settings.separate_spaces and request.method != "DELETE":
        if shutil.disk_usage(settings.chroma_dir).free < MIN_FREE_DISK:
            return JSONResponse({"detail": "Inkling is full right now. Try again later."}, 507)
    return await call_next(request)


@app.exception_handler(LimitReached)
async def limit_reached(_: Request, reached: LimitReached):
    return JSONResponse({"detail": str(reached)}, 429)


def _address(request: Request) -> str:
    address = request.client.host if request.client else ""
    if settings.web_version:
        # Render is behind Cloudflare, which sets this itself. Visitors can add their own
        # addresses to the usual header, X-Forwarded-For.
        address = request.headers.get("cf-connecting-ip", address)
    return network(address)


async def _use_model(space: Space, http: Request, requests: int = 1) -> None:
    """Check that the model can be used, and count the requests towards a visitor's limit."""
    if settings.local_model_url:
        try:
            await asyncio.to_thread(local_model.connect)
        except local_model.ServerError as e:
            logger.warning("%s", e)
            detail = "The model isn't running right now." if settings.separate_spaces else str(e)
            raise HTTPException(status_code=503, detail=detail)
    if space.name:
        groq_budget.check(requests)
        await asyncio.to_thread(
            spaces.limits.use_model, space.name, _address(http), requests
        )


@contextlib.asynccontextmanager
async def _room_for(space: Space, document_name: str):
    """Wait for a turn to add a document, and check that there is room for it."""
    if not space.name:
        yield
        return
    async with space.adding, reading:
        documents = space.rag.get_indexed_documents()
        most = settings.visitor_max_documents
        if document_name not in documents and len(documents) >= most:
            raise HTTPException(
                status_code=400, detail=f"You can keep {most} documents. Remove one first."
            )
        yield


def _check_length(space: Space, length: int) -> None:
    most = settings.visitor_max_characters
    if space.name and length > most:
        raise TooMuchError(
            f"This has {length:,} characters of text. The limit is {most:,}, "
            "so split it into smaller files."
        )


def _error_text(action: str, error: Exception) -> str:
    # The full error can name the Groq account or a folder on the server.
    if settings.separate_spaces:
        return f"{action} didn't work. Try again in a moment."
    return f"{action} didn't work: {error}"


def _space_or_none(request: Request) -> Space | None:
    if not settings.separate_spaces:
        return spaces.home
    key = request.cookies.get(SPACE_COOKIE)
    return spaces.for_key(key, _address(request)) if is_key(key) else None


def _current_space(request: Request) -> Space:
    space = _space_or_none(request)
    if space is None:
        raise HTTPException(
            status_code=401,
            detail="Reload the page to open your space. Inkling needs cookies for this.",
        )
    return space


# FastAPI runs these in a worker thread, because opening a space reads from disk.
CurrentSpace = Annotated[Space, Depends(_current_space)]
SpaceOrNone = Annotated[Space | None, Depends(_space_or_none)]


def _give_key(request: Request, response: Response) -> None:
    """Give a new browser the key to its own space, and keep a current one from expiring."""
    if not settings.separate_spaces:
        return
    key = request.cookies.get(SPACE_COOKIE)
    https = "https" in (request.url.scheme, request.headers.get("x-forwarded-proto"))
    response.set_cookie(
        SPACE_COOKIE,
        key if is_key(key) else new_key(),
        max_age=SPACE_COOKIE_AGE,
        httponly=True,
        # Not "strict": a visitor following a link here would lose their space.
        samesite="lax",
        secure=https,
    )


@app.post("/upload", response_model=StatusResponse)
async def upload_document(space: CurrentSpace, http: Request, file: UploadFile = File(...)):
    if not file.filename or not doc_processor.validate_file_type(file.filename):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type. Allowed: {', '.join(sorted(doc_processor.allowed_extensions()))}",
        )

    if file.size and file.size > settings.max_file_size:
        raise HTTPException(
            status_code=400,
            detail=f"File exceeds {settings.max_file_size // (1024 * 1024)} MB limit",
        )

    space.uploads.mkdir(parents=True, exist_ok=True)
    # On Windows, a colon can point to another drive.
    safe_name = re.sub(r"[/\\:]", "_", file.filename)
    file_path = space.uploads / safe_name
    # Takes the document's name once it has been read, so a file that can't be read
    # leaves nothing behind and doesn't replace an earlier version.
    unread = space.uploads / f"{uuid.uuid4().hex}{file_path.suffix}"

    try:
        if space.name:
            await asyncio.to_thread(spaces.limits.add_document, space.name, _address(http))
        async with _room_for(space, safe_name):
            content = await file.read()
            if len(content) > settings.max_file_size:
                raise HTTPException(status_code=400, detail="File exceeds size limit")
            unread.write_bytes(content)

            found = await doc_processor.extract_pages(unread)
            pages = [page for page in found if page.text]
            skipped = sum(page.unread for page in found)
            if not pages and skipped:
                raise HTTPException(
                    status_code=400,
                    detail="This looks like a scan. The web version can only read typed text.",
                )
            if not pages:
                raise HTTPException(status_code=400, detail="No readable text in this file")
            _check_length(space, sum(len(page.text) for page in pages))

            await asyncio.to_thread(space.rag.add_pages, pages, safe_name)
            os.replace(unread, file_path)

        return StatusResponse(
            status="success",
            message=f"Document '{safe_name}' indexed successfully",
            details={
                "filename": safe_name,
                "skipped_pages": skipped,
                "text_length": sum(len(page.text) for page in pages),
                "indexed_documents": space.rag.get_indexed_documents(),
            },
        )
    except (HTTPException, LimitReached):
        raise
    except TooMuchError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("Upload failed for %s", file.filename)
        raise HTTPException(status_code=500, detail=_error_text("Reading this file", e))
    finally:
        unread.unlink(missing_ok=True)


@app.post("/scrape_and_index", response_model=StatusResponse)
async def scrape_and_index(space: CurrentSpace, http: Request, request: ScrapeRequest):
    try:
        if space.name:
            await asyncio.to_thread(spaces.limits.add_document, space.name, _address(http))
        title, text = await doc_processor.scrape_url(str(request.url))
        cleaned_text = doc_processor.clean_text(text)
        if not cleaned_text.strip():
            raise HTTPException(status_code=400, detail="No extractable text on page")

        _check_length(space, len(cleaned_text))
        async with _room_for(space, title):
            await asyncio.to_thread(space.rag.add_document, cleaned_text, title)

        return StatusResponse(
            status="success",
            message="URL content indexed successfully",
            details={
                "url": str(request.url),
                "title": title,
                "text_length": len(cleaned_text),
                "indexed_documents": space.rag.get_indexed_documents(),
            },
        )
    except (HTTPException, LimitReached):
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("Scrape failed for %s", request.url)
        raise HTTPException(status_code=500, detail=_error_text("Adding this page", e))


# Files a browser can show as they are. The rest are shown as text.
VIEWABLE_EXTENSIONS = {".pdf"} | IMAGE_EXTENSIONS


def _uploaded_file(space: Space, document_name: str) -> Path | None:
    """The original upload, if there is one."""
    # A web page's title is its document name, so it could be "../.env".
    if Path(document_name).name != document_name:
        return None
    path = space.uploads / document_name
    return path if path.is_file() else None


def _viewable_file(space: Space, document_name: str) -> Path | None:
    path = _uploaded_file(space, document_name)
    return path if path and path.suffix.lower() in VIEWABLE_EXTENSIONS else None


def _require_document(space: Space, document_name: str) -> None:
    if document_name not in space.rag.get_indexed_documents():
        raise HTTPException(status_code=404, detail="This document has been removed.")


# The name is a query parameter because a web page's title may contain a slash.
@app.get("/documents/text", response_model=DocumentText)
async def get_document_text(space: CurrentSpace, name: str):
    _require_document(space, name)
    pages = await asyncio.to_thread(space.rag.get_pages, name)
    return DocumentText(
        pages=[DocumentPage(number=p.number, text=p.text, scanned=p.scanned) for p in pages],
        has_file=_viewable_file(space, name) is not None,
        notes=await asyncio.to_thread(space.notes.get, name),
    )


@app.put("/documents/notes", response_model=StatusResponse)
async def save_notes(space: CurrentSpace, request: NotesRequest):
    _require_document(space, request.document)
    await asyncio.to_thread(space.notes.save, request.document, request.text)
    return StatusResponse(status="success", message="Notes saved")


@app.get("/documents/file")
async def get_document_file(space: CurrentSpace, name: str):
    _require_document(space, name)
    path = _viewable_file(space, name)
    if path is None:
        raise HTTPException(status_code=404, detail="The original file isn't available.")
    # A file uploaded again under the same name replaces this one, so check every time.
    return FileResponse(
        path, headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"}
    )


@app.post("/documents/explain")
async def explain(space: CurrentSpace, http: Request, request: ExplainRequest):
    _require_document(space, request.document)
    await _use_model(space, http)

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            async for token in space.rag.explain(request.text, request.document, request.page):
                yield f"data: {json.dumps({'token': token})}\n\n"
        except Exception as e:
            logger.exception("Explaining a selection failed")
            yield f"data: {json.dumps({'error': _rate_limit_detail(e) or _error_text('Explaining this', e)})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.delete("/documents/{document_name}", response_model=DeleteDocumentResponse)
async def delete_document(space: CurrentSpace, document_name: str):
    try:
        space.rag.delete_document(document_name)
        file_path = _uploaded_file(space, document_name)
        if file_path:
            file_path.unlink(missing_ok=True)
        return DeleteDocumentResponse(
            status="success",
            message=f"Document '{document_name}' removed",
            deleted=document_name,
            indexed_documents=space.rag.get_indexed_documents(),
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.exception("Delete failed for %s", document_name)
        raise HTTPException(status_code=500, detail=_error_text("Removing this document", e))


def _resolve_session(session_id: str | None) -> str:
    return session_id or str(uuid.uuid4())


def _require_documents(space: Space, chosen: list[str] | None) -> None:
    if not space.rag.has_documents():
        raise HTTPException(status_code=400, detail="No documents indexed. Please upload a document first.")
    if chosen and not set(chosen) & set(space.rag.get_indexed_documents()):
        raise HTTPException(status_code=400, detail="The chosen documents have been removed. Choose others.")


def _rate_limit_detail(exc: Exception) -> str | None:
    """Return a readable message if this is a provider rate-limit error."""
    if isinstance(exc, LimitReached):
        return str(exc)
    if settings.local_model_url:
        return None
    text = str(exc)
    if "rate_limit_exceeded" not in text and "429" not in text:
        return None
    if "per day" in text:
        if settings.separate_spaces:
            return "Inkling has answered as much as it can today. Try again tomorrow."
        return "Groq's daily limit is used up. It comes back bit by bit over the next 24 hours."
    wait = re.search(r"try again in ([\d.]+)s", text)
    when = f" Try again in about {float(wait.group(1)):.0f}s." if wait else ""
    if settings.separate_spaces:
        return "Inkling is busy." + (when or " Try again in a minute.")
    return (
        "Groq rate limit reached (free tier allows 8,000 tokens/minute)."
        f"{when} Shorten the request, index fewer documents, or upgrade your Groq plan."
    )


@app.post("/stream_query")
async def stream_query(space: CurrentSpace, http: Request, request: QueryRequest):
    _require_documents(space, request.documents)

    session_id = _resolve_session(request.session_id)
    # A follow-up is first rewritten to make sense on its own, which is a request too.
    follow_up = space.name and await asyncio.to_thread(space.history.get_messages, session_id)
    await _use_model(space, http, 2 if follow_up else 1)

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            yield f"data: {json.dumps({'session_id': session_id})}\n\n"

            history: list[dict] = []
            try:
                history = await asyncio.to_thread(space.history.get_messages, session_id)
                await asyncio.to_thread(space.history.add_message, session_id, "user", request.question)
            except Exception:
                logger.exception("Failed to persist user message for session %s", session_id)

            answer_parts: list[str] = []
            tokens, sources = await space.rag.stream_query(
                request.question, history, request.documents
            )
            async for token in tokens:
                answer_parts.append(token)
                yield f"data: {json.dumps({'token': token})}\n\n"

            full_answer = "".join(answer_parts)

            final = FinalResponse(
                final_answer=full_answer,
                sources=[s.model_dump() for s in sources],
            )
            yield "data: [DONE]\n\n"
            yield f"data: {json.dumps(final.model_dump())}\n\n"

            try:
                await asyncio.to_thread(
                    space.history.add_message,
                    session_id,
                    "assistant",
                    full_answer,
                    [s.model_dump() for s in sources],
                )
                await asyncio.to_thread(space.history.touch_session, session_id)
            except Exception:
                logger.exception("Failed to persist assistant message for session %s", session_id)
        except Exception as e:
            logger.exception("Stream query failed")
            message = _rate_limit_detail(e) or _error_text("Answering", e)
            yield f"data: {json.dumps({'error': message})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/query", response_model=FinalResponse)
async def query(space: CurrentSpace, http: Request, request: QueryRequest):
    _require_documents(space, request.documents)
    await _use_model(space, http)
    try:
        answer, sources = await space.rag.query(request.question, request.documents)
        return FinalResponse(final_answer=answer, sources=sources)
    except Exception as e:
        logger.exception("Query failed")
        raise HTTPException(status_code=500, detail=_rate_limit_detail(e) or _error_text("Answering", e))


@app.post("/summarize", response_model=SummaryResponse)
async def summarize(space: CurrentSpace, http: Request, request: SummarizeRequest):
    _require_documents(space, request.documents)
    await _use_model(space, http)
    try:
        summary = await space.rag.summarize(request.max_length, request.documents)
        return SummaryResponse(
            summary=summary,
            word_count=len(summary.split()),
            source_documents=[
                name
                for name in space.rag.get_indexed_documents()
                if request.documents is None or name in request.documents
            ],
        )
    except Exception as e:
        logger.exception("Summarize failed")
        detail = _rate_limit_detail(e)
        if detail:
            raise HTTPException(status_code=429, detail=detail)
        raise HTTPException(status_code=500, detail=_error_text("Summarizing", e))


async def _write_study_items(space: Space, http: Request, write, request: QuizRequest) -> list:
    _require_documents(space, request.documents)
    await _use_model(space, http)
    try:
        return await write(request.count, request.topic.strip(), request.documents)
    except Exception as e:
        logger.exception("Writing questions failed")
        limit = _rate_limit_detail(e)
        if limit:
            raise HTTPException(status_code=429, detail=limit)
        # Groq answers 400 with this code when the model's reply doesn't fit the format.
        if isinstance(e, QuizError) or "json_validate_failed" in str(e):
            raise HTTPException(
                status_code=502,
                detail="The model couldn't write good questions this time. Try again, or choose "
                "documents with more text.",
            )
        raise HTTPException(status_code=500, detail=_error_text("Writing questions", e))


@app.post("/quiz", response_model=QuizResponse)
async def write_quiz(space: CurrentSpace, http: Request, request: QuizRequest):
    return QuizResponse(questions=await _write_study_items(space, http, space.quiz.write_quiz, request))


@app.post("/flashcards", response_model=FlashcardResponse)
async def write_flashcards(space: CurrentSpace, http: Request, request: QuizRequest):
    cards = await _write_study_items(space, http, space.quiz.write_flashcards, request)
    return FlashcardResponse(cards=await asyncio.to_thread(space.deck.add, cards))


@app.post("/flashcards/due", response_model=DueResponse)
async def due_flashcards(space: CurrentSpace, request: DueRequest):
    # Cards of a removed document stay saved, and return if it is added again.
    indexed = space.rag.get_indexed_documents()
    chosen = [d for d in indexed if request.documents is None or d in request.documents]
    cards, next_due = await asyncio.to_thread(space.deck.due, chosen)
    return DueResponse(cards=cards, next_due=next_due)


@app.post("/flashcards/{card_id}/review", response_model=ReviewResponse)
async def review_flashcard(space: CurrentSpace, card_id: int, request: ReviewRequest):
    due_on = await asyncio.to_thread(space.deck.review, card_id, request.knew)
    if due_on is None:
        raise HTTPException(status_code=404, detail="This card has been deleted.")
    return ReviewResponse(due_on=due_on)


@app.delete("/flashcards/{card_id}", response_model=StatusResponse)
async def delete_flashcard(space: CurrentSpace, card_id: int):
    await asyncio.to_thread(space.deck.delete, card_id)
    return StatusResponse(status="success", message="Card deleted")


@app.post("/reset", response_model=StatusResponse)
async def reset_index(space: CurrentSpace):
    try:
        space.rag.reset_all()
        if space.uploads.exists():
            for path in space.uploads.glob("*"):
                if path.is_file():
                    path.unlink(missing_ok=True)
        return StatusResponse(status="success", message="Index reset. All documents removed.")
    except Exception as e:
        logger.exception("Reset failed")
        raise HTTPException(status_code=500, detail=_error_text("Removing the documents", e))


@app.get("/status", response_model=StatusResponse)
async def get_status(space: SpaceOrNone, request: Request, response: Response):
    _give_key(request, response)
    docs = space.rag.get_indexed_documents() if space else []
    return StatusResponse(
        status="online",
        message="Inkling RAG API is running",
        details={
            "model": local_model.name() if settings.local_model_url else settings.groq_model,
            "has_documents": space is not None and space.rag.has_documents(),
            "web_version": settings.web_version,
            "max_file_mb": settings.max_file_size // (1024 * 1024),
            "visitor_limits": {
                "documents": settings.visitor_max_documents,
                "unused_days": settings.visitor_unused_days,
            }
            if settings.separate_spaces
            else None,
            "indexed_documents": docs,
            "document_count": len(docs),
        },
    )


@app.get("/sessions", response_model=list[SessionSummary])
async def list_sessions(space: CurrentSpace):
    return await asyncio.to_thread(space.history.list_sessions)


@app.get("/sessions/{session_id}/messages", response_model=SessionMessagesResponse)
async def get_session_messages(space: CurrentSpace, session_id: str):
    messages = await asyncio.to_thread(space.history.get_messages, session_id)
    return SessionMessagesResponse(
        session_id=session_id,
        messages=[ChatMessage(**m) for m in messages],
    )


@app.patch("/sessions/{session_id}", response_model=StatusResponse)
async def rename_session(space: CurrentSpace, session_id: str, request: RenameSessionRequest):
    await asyncio.to_thread(space.history.rename_session, session_id, request.title)
    return StatusResponse(status="success", message="Session renamed")


@app.delete("/sessions/{session_id}", response_model=StatusResponse)
async def delete_session(space: CurrentSpace, session_id: str):
    await asyncio.to_thread(space.history.delete_session, session_id)
    return StatusResponse(status="success", message="Session deleted")


STATIC_DIR = Path("static")


@app.get("/{full_path:path}")
async def spa_fallback(full_path: str, request: Request):
    candidate = STATIC_DIR / full_path
    # The path comes from the address, so it could lead out of the folder.
    if candidate.is_file() and candidate.resolve().is_relative_to(STATIC_DIR.resolve()):
        return FileResponse(candidate)
    # Without this, browsers can keep showing the old page after an update.
    page = FileResponse("static/index.html", headers={"Cache-Control": "no-cache"})
    _give_key(request, page)
    return page


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host=settings.host, port=settings.port)
