"""Spaces: one person's documents, chats, notes and flashcards, kept apart from everyone else's.

At home there is a single space, and it uses the same files as before spaces existed. With
SEPARATE_SPACES on, every browser gets its own, which it opens with a random key in a cookie.
"""

import asyncio
import hashlib
import logging
import re
import secrets
import shutil
import sqlite3
import time
from collections import OrderedDict
from contextlib import closing
from functools import cached_property
from pathlib import Path
from threading import Lock
from typing import Optional
from weakref import WeakValueDictionary

from chromadb.errors import NotFoundError

from app.config import settings
from app.services.deck_service import DeckService
from app.services.history_service import HistoryService
from app.services.limits import Limits
from app.services.notes_service import NotesService
from app.services.quiz_service import QuizService
from app.services.rag_service import COLLECTION, RAGService

# Spaces kept ready in memory. The others are opened again from disk when needed.
KEPT_OPEN = 50

# How often to note that a space is still in use.
NOTE_USE_EVERY = 60 * 60  # seconds

logger = logging.getLogger("inkling")

KEY = re.compile(r"[A-Za-z0-9_-]{43}")


class Space:
    def __init__(self, rag: RAGService, database: Path, uploads: Path, name: str = "") -> None:
        self.name = name  # empty for the home space
        self.last_noted = 0.0
        # One new document at a time, so two can't both take the last free place.
        self.adding = asyncio.Lock()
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

    @cached_property
    def limits(self) -> Limits:
        return Limits(settings.chroma_dir / "spaces" / "limits.db")

    def for_key(self, key: str, address: str = "") -> Space:
        # Only a hash is stored, so the names on disk can't be used to open a space.
        name = hashlib.sha256(key.encode()).hexdigest()[:32]
        with self._lock:
            space = self._open.get(name)
            now = time.time()
            noted = space.last_noted if space else 0
            if now - noted > NOTE_USE_EVERY:
                self.limits.open_space(name, address)
                noted = now
            if space is None:
                space = Space(
                    RAGService(f"space-{name}", self.home.rag.chroma),
                    self._folders(name)[0] / settings.history_db_name,
                    self._folders(name)[1],
                    name,
                )
                self._open[name] = space
            space.last_noted = noted
            self._recent[name] = space
            self._recent.move_to_end(name)
            if len(self._recent) > KEPT_OPEN:
                self._recent.popitem(last=False)
            return space

    @staticmethod
    def _folders(name: str) -> tuple[Path, Path]:
        """Where a visitor's database and uploads are kept."""
        return settings.chroma_dir / "spaces" / name, settings.upload_dir / "spaces" / name

    @staticmethod
    def _vector_folders(name: str) -> list[Path]:
        """Folders with a space's search vectors, which Chroma leaves behind."""
        database = settings.chroma_dir / "chroma.sqlite3"
        with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as conn:
            rows = conn.execute(
                "SELECT segments.id FROM segments JOIN collections "
                "ON collections.id = segments.collection "
                "WHERE collections.name = ? AND segments.scope = 'VECTOR'",
                (f"space-{name}",),
            ).fetchall()
        return [settings.chroma_dir / segment for (segment,) in rows]

    def remove_unused(self) -> int:
        """Delete spaces nobody has opened for a while. Returns how many."""
        removed = 0
        for name in self.limits.unused_spaces():
            # Held for each space on its own, so visitors don't wait for all of them.
            with self._lock:
                self._recent.pop(name, None)
                # It may have been opened again since the list was made, or still be busy.
                if name in self._open or name not in self.limits.unused_spaces():
                    continue
                folders = [*self._folders(name), *self._vector_folders(name)]
                try:
                    self.home.rag.chroma.delete_collection(f"space-{name}")
                except NotFoundError:
                    pass  # An earlier attempt got this far.
                for folder in folders:
                    shutil.rmtree(folder, ignore_errors=True)
                self.limits.forget_space(name)
                removed += 1
        if removed:
            logger.info("Removed %d unused spaces", removed)
        return removed
