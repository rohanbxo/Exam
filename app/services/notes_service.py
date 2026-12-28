"""The user's own notes, one page of plain text for each document."""

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    document TEXT PRIMARY KEY,
    text TEXT NOT NULL
);
"""


class NotesService:
    """Shares the chat history's SQLite file.

    Removing a document leaves its notes, so they are there if it is added again.
    """

    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db_path = db_path
        with sqlite3.connect(self._db_path) as conn:
            conn.executescript(SCHEMA)

    def get(self, document: str) -> str:
        with sqlite3.connect(self._db_path) as conn:
            row = conn.execute("SELECT text FROM notes WHERE document = ?", (document,)).fetchone()
        return row[0] if row else ""

    def save(self, document: str, text: str) -> None:
        with sqlite3.connect(self._db_path) as conn:
            conn.execute(
                "INSERT INTO notes (document, text) VALUES (?, ?) "
                "ON CONFLICT (document) DO UPDATE SET text = excluded.text",
                (document, text),
            )
