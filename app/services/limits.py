"""Daily limits for visitors, so nobody can use up the Groq key or fill the server.

They only apply with SEPARATE_SPACES on. Uses are counted over the last 24 hours, the way
Groq counts its own daily limit, so there is no moment when everything starts again at once.
"""

import ipaddress
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from app.config import settings

DAY = 24 * 60 * 60  # seconds

# Clearing cookies gives a visitor a new space with a new allowance, so each internet address
# has one too. It is larger because a household or a campus can share one address.
PER_ADDRESS = 3

NEW_SPACES_PER_ADDRESS = 30
DAILY_UPLOADS = 20

SCHEMA = """
CREATE TABLE IF NOT EXISTS uses (
    kind TEXT NOT NULL,
    who TEXT NOT NULL,
    at REAL NOT NULL,
    amount INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_uses ON uses(kind, who, at);
CREATE TABLE IF NOT EXISTS spaces (
    name TEXT PRIMARY KEY,
    last_used REAL NOT NULL
);
"""


class LimitReached(Exception):
    """Its text is shown to the visitor."""


def network(address: str) -> str:
    """The address to count by. One IPv6 connection has a whole block of them."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.version == 6:
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


class Limits:
    def __init__(self, database: Path) -> None:
        database.parent.mkdir(parents=True, exist_ok=True)
        self._database = database
        with closing(self._connect()) as conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        # Transactions are started by hand, so that counting and adding happen as one step.
        return sqlite3.connect(self._database, timeout=30, isolation_level=None)

    def use_model(self, space: str, address: str, requests: int) -> None:
        """Count requests that are about to go to Groq."""
        each = settings.visitor_daily_requests
        yours = (
            "You've reached today's limit for questions, quizzes and summaries. "
            "Try again tomorrow."
        )
        everyone = "Inkling has answered as much as it can today. Try again tomorrow."
        self._take(
            "model",
            requests,
            [
                (f"space:{space}", each, yours),
                (f"address:{address}", each * PER_ADDRESS, yours),
                ("everyone", settings.all_visitors_daily_requests, everyone),
            ],
        )

    def add_document(self, space: str, address: str) -> None:
        message = "You've added as many documents as you can today. Try again tomorrow."
        self._take(
            "document",
            1,
            [
                (f"space:{space}", DAILY_UPLOADS, message),
                (f"address:{address}", DAILY_UPLOADS * PER_ADDRESS, message),
            ],
        )

    def open_space(self, space: str, address: str) -> None:
        """Note that a space is in use. A new one counts towards its address's limit."""
        with closing(self._connect()) as conn:
            known = conn.execute("SELECT 1 FROM spaces WHERE name = ?", (space,)).fetchone()
            if not known:
                message = "Too many new visitors from your network today. Try again tomorrow."
                self._take("space", 1, [(f"address:{address}", NEW_SPACES_PER_ADDRESS, message)])
            conn.execute("INSERT OR REPLACE INTO spaces VALUES (?, ?)", (space, time.time()))

    def unused_spaces(self) -> list[str]:
        before = time.time() - settings.visitor_unused_days * DAY
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT name FROM spaces WHERE last_used < ?", (before,))
            return [name for (name,) in rows]

    def forget_space(self, space: str) -> None:
        with closing(self._connect()) as conn:
            conn.execute("DELETE FROM spaces WHERE name = ?", (space,))

    def _take(self, kind: str, amount: int, allowances: list[tuple[str, int, str]]) -> None:
        now = time.time()
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM uses WHERE at <= ?", (now - DAY,))
            for who, most, message in allowances:
                (used,) = conn.execute(
                    "SELECT COALESCE(SUM(amount), 0) FROM uses WHERE kind = ? AND who = ?",
                    (kind, who),
                ).fetchone()
                if used + amount > most:
                    raise LimitReached(message)
            conn.executemany(
                "INSERT INTO uses VALUES (?, ?, ?, ?)",
                [(kind, who, now, amount) for who, _, _ in allowances],
            )
            conn.execute("COMMIT")
