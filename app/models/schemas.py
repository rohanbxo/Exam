from datetime import date
from typing import List, Optional

from pydantic import BaseModel, Field, HttpUrl


class ScrapeRequest(BaseModel):
    url: HttpUrl
    session_id: Optional[str] = None


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    session_id: Optional[str] = None
    # Names of the documents to use. Leave out for all of them.
    documents: Optional[List[str]] = Field(default=None, min_length=1)


class SourceInfo(BaseModel):
    file_name: str
    text: str
    score: Optional[float] = None
    page: Optional[int] = None  # page or slide number, counted from 1
    scanned: bool = False  # read from a picture, so it may contain mistakes


class FinalResponse(BaseModel):
    final_answer: str
    sources: List[SourceInfo]


class DocumentPage(BaseModel):
    number: Optional[int] = None  # None where a document has no pages
    text: str
    scanned: bool = False


class DocumentText(BaseModel):
    pages: List[DocumentPage]
    has_file: bool  # whether the original can be shown as well
    notes: str  # what the user has written about it


class NotesRequest(BaseModel):
    document: str
    text: str = Field(..., max_length=100_000)


class ExplainRequest(BaseModel):
    document: str
    page: Optional[int] = None
    text: str = Field(..., min_length=1, max_length=2000)


class SummarizeRequest(BaseModel):
    max_length: int = Field(default=500, ge=50, le=2000)
    style: str = "concise"
    # Names of the documents to use. Leave out for all of them.
    documents: Optional[List[str]] = Field(default=None, min_length=1)


class SummaryResponse(BaseModel):
    summary: str
    word_count: int
    source_documents: List[str]


class QuizRequest(BaseModel):
    count: int = Field(default=5, ge=1, le=10)
    topic: str = Field(default="", max_length=200)
    # Names of the documents to use. Leave out for all of them.
    documents: Optional[List[str]] = Field(default=None, min_length=1)


class QuizQuestion(BaseModel):
    question: str
    options: List[str]
    answer: int  # position of the correct option, counted from 0
    explanation: str
    source: SourceInfo


class QuizResponse(BaseModel):
    questions: List[QuizQuestion]


class Flashcard(BaseModel):
    front: str
    back: str
    source: SourceInfo


class SavedFlashcard(Flashcard):
    id: int
    gap_days: int  # how long until it comes back if you know it


class FlashcardResponse(BaseModel):
    cards: List[SavedFlashcard]


class DueRequest(BaseModel):
    # Names of the documents to use. Leave out for all of them.
    documents: Optional[List[str]] = None


class DueResponse(BaseModel):
    cards: List[SavedFlashcard]
    next_due: Optional[date] = None  # when more cards are due after today


class ReviewRequest(BaseModel):
    knew: bool


class ReviewResponse(BaseModel):
    due_on: date


class StatusResponse(BaseModel):
    status: str
    message: str
    details: Optional[dict] = None


class DeleteDocumentResponse(BaseModel):
    status: str
    message: str
    deleted: str
    indexed_documents: List[str]


class ChatMessage(BaseModel):
    role: str  # "user" | "assistant"
    content: str
    sources: Optional[List[SourceInfo]] = None
    created_at: str


class SessionSummary(BaseModel):
    session_id: str
    title: Optional[str] = None
    created_at: str
    updated_at: str
    message_count: int


class SessionMessagesResponse(BaseModel):
    session_id: str
    messages: List[ChatMessage]


class RenameSessionRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
