"""Saved flashcards, brought back at growing gaps (the Leitner system).

A card you know moves up a step and waits longer. A card you miss goes back to the
first step and is due again the same day.
"""

import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import List, Optional, Sequence

from app.models.schemas import Flashcard, SavedFlashcard, SourceInfo

# Days until a card comes back, by step.
GAPS = (0, 1, 3, 7, 14, 30, 60)

SCHEMA = """
CREATE TABLE IF NOT EXISTS flashcards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document TEXT NOT NULL,
    front TEXT NOT NULL,
    back TEXT NOT NULL,
    source_json TEXT NOT NULL,
    step INTEGER NOT NULL DEFAULT 0,
    due_on TEXT NOT NULL,
    UNIQUE (document, front)
);
CREATE INDEX IF NOT EXISTS idx_flashcards_due ON flashcards(due_on);
"""


class DeckService:
    """Shares the chat history's SQLite file."""

    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db_path = db_path
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def add(self, cards: Sequence[Flashcard]) -> List[SavedFlashcard]:
        """Save new cards, due today. A question already in the deck keeps its progress."""
        saved = {}
        with self._connect() as conn:
            for card in cards:
                key = (card.source.file_name, card.front)
                conn.execute(
                    "INSERT OR IGNORE INTO flashcards (document, front, back, source_json, due_on) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (*key, card.back, card.source.model_dump_json(), _today().isoformat()),
                )
                row = conn.execute(
                    "SELECT * FROM flashcards WHERE document = ? AND front = ?", key
                ).fetchone()
                saved[row["id"]] = _card(row)
        return list(saved.values())

    def due(self, documents: Sequence[str]) -> tuple[List[SavedFlashcard], Optional[date]]:
        """Cards from these documents to go over today, and when the next ones are due."""
        today = _today().isoformat()
        with self._connect() as conn:
            # Filtered here rather than in SQL, which limits how many names fit in a query.
            rows = [
                row
                for row in conn.execute("SELECT * FROM flashcards ORDER BY due_on, id")
                if row["document"] in documents
            ]
        cards = [_card(row) for row in rows if row["due_on"] <= today]
        later = [row["due_on"] for row in rows if row["due_on"] > today]
        return cards, date.fromisoformat(later[0]) if later else None

    def review(self, card_id: int, knew: bool) -> Optional[date]:
        """Record an answer. Returns the day the card is next due, or None if it is gone."""
        today = _today()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT step, due_on FROM flashcards WHERE id = ?", (card_id,)
            ).fetchone()
            if row is None:
                return None
            due_on = date.fromisoformat(row["due_on"])
            if knew and due_on > today:
                return due_on  # Extra practice doesn't make the gap longer.
            step = min(row["step"] + 1, len(GAPS) - 1) if knew else 0
            due_on = today + timedelta(days=GAPS[step])
            conn.execute(
                "UPDATE flashcards SET step = ?, due_on = ? WHERE id = ?",
                (step, due_on.isoformat(), card_id),
            )
        return due_on

    def delete(self, card_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM flashcards WHERE id = ?", (card_id,))


def _today() -> date:
    return date.today()


def _card(row: sqlite3.Row) -> SavedFlashcard:
    return SavedFlashcard(
        id=row["id"],
        front=row["front"],
        back=row["back"],
        source=SourceInfo(**json.loads(row["source_json"])),
        gap_days=GAPS[min(row["step"] + 1, len(GAPS) - 1)],
    )
