"""Spaces: one person's documents, chats, notes and flashcards, kept apart from everyone else's.

At home there is a single space, and it uses the same files as before spaces existed. With
SEPARATE_SPACES on, every browser gets its own, which it opens with a random key in a cookie.
"""

import hashlib
import re
import secrets
from collections import OrderedDict
from pathlib import Path
from threading import Lock
from typing import Optional
from weakref import WeakValueDictionary

from app.config import settings
from app.services.deck_service import DeckService
from app.services.history_service import HistoryService
from app.services.notes_service import NotesService
from app.services.quiz_service import QuizService
from app.services.rag_service import COLLECTION, RAGService

# Spaces kept ready in memory. The others are opened again from disk when needed.
KEPT_OPEN = 50

KEY = re.compile(r"[A-Za-z0-9_-]{43}")


class Space:
    def __init__(self, rag: RAGService, database: Path, uploads: Path) -> None:
        self.rag = rag
        self.quiz = QuizService(rag)
        self.history = HistoryService(database)
        self.deck = DeckService(database)
        self.notes = NotesService(database)
        self.uploads = uploads


def new_key() -> str:
    return secrets.token_urlsafe(32)


def is_key(text: Optional[str]) -> bool:
    return bool(text and KEY.fullmatch(text))


class Spaces:
    def __init__(self) -> None:
        self.home = Space(
            RAGService(COLLECTION),
            settings.chroma_dir / settings.history_db_name,
            settings.upload_dir,
        )
        self._lock = Lock()
        self._recent: OrderedDict[str, Space] = OrderedDict()
        # A space that is no longer recent but still busy, such as reading a long upload,
        # must be found here. A second copy of it wouldn't know about the new document.
        self._open: WeakValueDictionary[str, Space] = WeakValueDictionary()

    def for_key(self, key: str) -> Space:
        # Only a hash is stored, so the names on disk can't be used to open a space.
        name = hashlib.sha256(key.encode()).hexdigest()[:32]
        with self._lock:
            space = self._open.get(name)
            if space is None:
                space = Space(
                    RAGService(f"space-{name}", self.home.rag.chroma),
                    settings.chroma_dir / "spaces" / name / settings.history_db_name,
                    settings.upload_dir / "spaces" / name,
                )
                self._open[name] = space
            self._recent[name] = space
            self._recent.move_to_end(name)
            if len(self._recent) > KEPT_OPEN:
                self._recent.popitem(last=False)
            return space
