import asyncio
import json
import logging
import re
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
from app.services.quiz_service import QuizError
from app.services.spaces import Space, Spaces, is_key, new_key
from app.utils.document_processor import (
    ALLOWED_EXTENSIONS,
    IMAGE_EXTENSIONS,
    DocumentProcessor,
    ScanLimitError,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("inkling")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.chroma_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Inkling starting | model=%s | chroma=%s", settings.groq_model, settings.chroma_dir)

    # Warm the embedding and reranking models at startup so the first user
    # request doesn't pay the model-load cost (several seconds on a cold container).
    await asyncio.to_thread(spaces.home.rag.warm_up)
    logger.info(
        "Models warm | embed_model=%s | rerank_model=%s",
        settings.embed_model,
        settings.rerank_model if settings.rerank_enabled else "off",
    )

    yield


app = FastAPI(
    title="Inkling RAG API",
    description="Document QA and summarization using RAG (Groq + LlamaIndex + Chroma)",
    version="2.0.0",
    lifespan=lifespan,
)

spaces = Spaces()
doc_processor = DocumentProcessor()

app.mount("/assets", StaticFiles(directory="static/assets"), name="assets")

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


@app.middleware("http")
async def refuse_other_websites(request: Request, call_next):
    # A website can't read Inkling's replies, but without this it could still have the
    # visitor's browser send a command, such as removing every document.
    if request.method not in ("GET", "HEAD", "OPTIONS") and not _from_this_page(request):
        return JSONResponse({"detail": "This request came from another website."}, 403)
    return await call_next(request)


def _space_or_none(request: Request) -> Space | None:
    if not settings.separate_spaces:
        return spaces.home
    key = request.cookies.get(SPACE_COOKIE)
    return spaces.for_key(key) if is_key(key) else None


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
async def upload_document(space: CurrentSpace, file: UploadFile = File(...)):
    if not file.filename or not doc_processor.validate_file_type(file.filename):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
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

    try:
        content = await file.read()
        if len(content) > settings.max_file_size:
            raise HTTPException(status_code=400, detail="File exceeds size limit")
        file_path.write_bytes(content)

        pages = await doc_processor.extract_pages(file_path)
        if not pages:
            raise HTTPException(status_code=400, detail="No readable text in this file")

        await asyncio.to_thread(space.rag.add_pages, pages, safe_name)

        return StatusResponse(
            status="success",
            message=f"Document '{safe_name}' indexed successfully",
            details={
                "filename": safe_name,
                "text_length": sum(len(page.text) for page in pages),
                "indexed_documents": space.rag.get_indexed_documents(),
            },
        )
    except HTTPException:
        raise
    except ScanLimitError as e:
        file_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("Upload failed for %s", file.filename)
        if file_path.exists():
            file_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Error processing document: {e}")


@app.post("/scrape_and_index", response_model=StatusResponse)
async def scrape_and_index(space: CurrentSpace, request: ScrapeRequest):
    try:
        title, text = await doc_processor.scrape_url(str(request.url))
        cleaned_text = doc_processor.clean_text(text)
        if not cleaned_text.strip():
            raise HTTPException(status_code=400, detail="No extractable text on page")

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
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("Scrape failed for %s", request.url)
        raise HTTPException(status_code=500, detail=f"Error scraping URL: {e}")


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
async def explain(space: CurrentSpace, request: ExplainRequest):
    _require_document(space, request.document)

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            async for token in space.rag.explain(request.text, request.document, request.page):
                yield f"data: {json.dumps({'token': token})}\n\n"
        except Exception as e:
            logger.exception("Explaining a selection failed")
            yield f"data: {json.dumps({'error': _rate_limit_detail(e) or str(e)})}\n\n"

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
        raise HTTPException(status_code=500, detail=f"Error deleting document: {e}")


def _resolve_session(session_id: str | None) -> str:
    return session_id or str(uuid.uuid4())


def _require_documents(space: Space, chosen: list[str] | None) -> None:
    if not space.rag.has_documents():
        raise HTTPException(status_code=400, detail="No documents indexed. Please upload a document first.")
    if chosen and not set(chosen) & set(space.rag.get_indexed_documents()):
        raise HTTPException(status_code=400, detail="The chosen documents have been removed. Choose others.")


def _rate_limit_detail(exc: Exception) -> str | None:
    """Return a readable message if this is a provider rate-limit error."""
    text = str(exc)
    if "rate_limit_exceeded" not in text and "429" not in text:
        return None
    wait = re.search(r"try again in ([\d.]+)s", text)
    when = f" Try again in about {float(wait.group(1)):.0f}s." if wait else ""
    return (
        "Groq rate limit reached (free tier allows 8,000 tokens/minute)."
        f"{when} Shorten the request, index fewer documents, or upgrade your Groq plan."
    )


@app.post("/stream_query")
async def stream_query(space: CurrentSpace, request: QueryRequest):
    _require_documents(space, request.documents)

    session_id = _resolve_session(request.session_id)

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
            message = _rate_limit_detail(e) or str(e)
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
async def query(space: CurrentSpace, request: QueryRequest):
    _require_documents(space, request.documents)
    try:
        answer, sources = await space.rag.query(request.question, request.documents)
        return FinalResponse(final_answer=answer, sources=sources)
    except Exception as e:
        logger.exception("Query failed")
        raise HTTPException(status_code=500, detail=f"Error processing query: {e}")


@app.post("/summarize", response_model=SummaryResponse)
async def summarize(space: CurrentSpace, request: SummarizeRequest):
    _require_documents(space, request.documents)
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
        raise HTTPException(status_code=500, detail=f"Error generating summary: {e}")


async def _write_study_items(space: Space, write, request: QuizRequest) -> list:
    _require_documents(space, request.documents)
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
        raise HTTPException(status_code=500, detail=f"Error writing questions: {e}")


@app.post("/quiz", response_model=QuizResponse)
async def write_quiz(space: CurrentSpace, request: QuizRequest):
    return QuizResponse(questions=await _write_study_items(space, space.quiz.write_quiz, request))


@app.post("/flashcards", response_model=FlashcardResponse)
async def write_flashcards(space: CurrentSpace, request: QuizRequest):
    cards = await _write_study_items(space, space.quiz.write_flashcards, request)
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
        raise HTTPException(status_code=500, detail=f"Error resetting index: {e}")


@app.get("/status", response_model=StatusResponse)
async def get_status(space: SpaceOrNone, request: Request, response: Response):
    _give_key(request, response)
    docs = space.rag.get_indexed_documents() if space else []
    return StatusResponse(
        status="online",
        message="Inkling RAG API is running",
        details={
            "model": settings.groq_model,
            "has_documents": space is not None and space.rag.has_documents(),
            "separate_spaces": settings.separate_spaces,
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
